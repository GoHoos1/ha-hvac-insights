import logging
import math
from datetime import timedelta
from homeassistant.helpers.storage import Store
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt
from .model import learn
from .environment import summarize
from .analytics import collect,report

DOMAIN="hvac_insights"
_LOGGER=logging.getLogger(__name__)


async def reload_entry(hass,entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_setup_entry(hass,entry):
    cfg=entry.options or entry.data
    uid=entry.entry_id
    store=Store(hass,1,DOMAIN+"."+uid)
    data=await store.async_load() or {}
    entry.runtime_data=(data,store)
    signature=[cfg.get(k) for k in ("equipment","inside","return","supply","outside")]
    if data.get("signature")!=signature:
        data.pop("models",None)
        data.pop("run",None)
        data.pop("evidence",None)
        data.pop("shadow",None)
        data["signature"]=signature
    evidence=data.setdefault("evidence",{})
    if cfg.get("history_days") and cfg.get("inside") and not evidence.get("imported"):
        from homeassistant.components.recorder import get_instance
        from .history import backfill
        try:
            imported=await get_instance(hass).async_add_executor_job(backfill,hass,cfg,dt.utcnow())
            if imported.get("minutes"):
                imported["events"]=evidence.get("events",[])
                data["evidence"]=evidence=imported
                await store.async_save(data)
        except Exception:
            _LOGGER.exception("History import failed, continuing live monitoring")
    if cfg.get("service_date") and cfg.get("service_note"):
        event=[cfg["service_date"],cfg["service_note"][:100]]
        evidence.setdefault("event_times",{})[event[0]]=int(dt.start_of_local_day(dt.parse_date(event[0])).timestamp())
        if event not in evidence.setdefault("events",[]):
            evidence["events"].append(event)
    anchor=int(dt.start_of_local_day(dt.parse_date(cfg["reference_date"])).timestamp()) if cfg.get("reference_date") else 0

    if "shadow" not in data and cfg.get("history_days") and cfg.get("inside"):
        from homeassistant.components.recorder import get_instance
        from .history import backfill
        try:
            replayed=await get_instance(hass).async_add_executor_job(backfill,hass,cfg,dt.utcnow(),True)
            if replayed.get("records"):
                data["shadow"]=replayed
                await store.async_save(data)
        except Exception:
            _LOGGER.exception("Weather replay unavailable")
    shadow=data.setdefault("shadow",{})
    cache={}
    async def tick(now):
        missing=[]
        def state(key):
            return hass.states.get(cfg[key]) if cfg.get(key) else None
        def read(entity,temp=True):
            s=hass.states.get(entity) if entity else None
            if not s:
                return None
            try:
                v=float(s.state)
                if not math.isfinite(v):
                    return None
                u=s.attributes.get("unit_of_measurement")
                if not temp:
                    return v
                if (now-s.last_reported).total_seconds()>7200:
                    return None
                return round(v*1.8+32,2) if u=="°C" else v if u=="°F" else None
            except ValueError:
                return None
        c=state("thermostat")
        a=c.attributes if c and c.state not in ("unknown","unavailable") else {}
        mode=a.get("hvac_action") or ("off" if c and c.state=="off" else "unknown")
        if mode=="off":
            mode="idle"
        def degrees(v):
            if v is None:
                return None
            return round(v*1.8+32,2) if a.get("temperature_unit",hass.config.units.temperature_unit)=="°C" else v
        x={k:read(cfg.get(k)) for k in ("inside","outside","return","supply","tonight","tomorrow")}
        for k in ("inside","outside","return","supply"):
            if cfg.get(k) and x[k] is None:
                missing.append(k)
        if not cfg.get("inside"):
            x["inside"]=degrees(a.get("current_temperature"))
        aux=state("aux")
        power=state("power")
        kw=read(cfg.get("power"),False)
        if power and kw is not None:
            unit=power.attributes.get("unit_of_measurement")
            kw=kw/1000 if unit=="W" else kw if unit=="kW" else None
        stage=state("stage")
        x.update(t=int(now.timestamp()),day=dt.as_local(now).date().isoformat(),mode=mode,
                 target=degrees(a.get("temperature") or a.get("target_temp_low" if mode=="heating" else "target_temp_high")),
                 aux=aux.state=="on" if aux and aux.state in ("on","off") else None,
                 stage=stage.state if stage and stage.state in ("stage 1","stage 2","emergency heat") and mode in ("heating","cooling") else None,
                 kw=kw,missing=missing,rooms={s:read(s) for s in cfg.get("rooms",[])},
                 **{k:read(cfg.get(k),False) for k in ("wind","solar","humidity","rain")})
        x.update(hour=dt.as_local(now).hour,crawl=read(cfg.get("crawl")))
        sun=hass.states.get("sun.sun")
        if sun and sun.state in ("above_horizon","below_horizon"):
            x.update(elevation=sun.attributes.get("elevation"),azimuth=sun.attributes.get("azimuth"))
        x["crawl_rh"]=read(cfg.get("crawl_rh"),False)
        view=learn(data,x,cfg)
        collect(evidence,x)
        collect(shadow,x)
        records=shadow.get("records",[])
        stamp=records[-1][0] if records else 0
        if cache.get("stamp")!=stamp:
            cache["result"]=await hass.async_add_executor_job(summarize,{"records":records[-1200:]},dt.DEFAULT_TIME_ZONE)
            cache["stamp"]=stamp
        view["environment"]=cache["result"]
        args=(evidence,x["t"],anchor)
        view["health"]=await hass.async_add_executor_job(report,*args)
        view["issues"].extend(view["health"]["flags"])
        store.async_delay_save(lambda:data,55) if now.minute%5==0 else None
        async_dispatcher_send(hass,uid)
        if view["issues"]!=data.get("issues",[]):
            data["issues"]=view["issues"]
            msg=", ".join(view["issues"]) or "Monitoring returned to normal"
            data["alerts"]=([dict(t=x["t"],message=msg)]+data.get("alerts",[]))[:50]
            hass.bus.async_fire("hvac_insights_alert",{"entry_id":uid,"message":msg,"issues":view["issues"]})
            if cfg.get("persistent",True):
                from homeassistant.components import persistent_notification as pn
                if view["issues"]:
                    pn.async_create(hass,msg,title=entry.title,notification_id=uid)
                else:
                    pn.async_dismiss(hass,uid)
            service=cfg.get("mobile","").removeprefix("notify.")
            if service.startswith("mobile_app_") and hass.services.has_service("notify",service):
                await hass.services.async_call("notify",service,{"title":entry.title,"message":msg})

    await tick(dt.utcnow())
    await hass.config_entries.async_forward_entry_setups(entry,["sensor","binary_sensor"])
    entry.async_on_unload(async_track_time_interval(hass,tick,timedelta(minutes=1)))
    entry.async_on_unload(entry.add_update_listener(reload_entry))
    return True


async def async_unload_entry(hass,entry):
    ok=await hass.config_entries.async_unload_platforms(entry,["sensor","binary_sensor"])
    if ok:
        data,store=entry.runtime_data
        await store.async_save(data)
    return ok


async def async_remove_entry(hass,entry):
    await Store(hass,1,DOMAIN+"."+entry.entry_id).async_remove()
