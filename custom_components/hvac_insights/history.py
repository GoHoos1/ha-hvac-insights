"""Bounded local Recorder replay. Runs on the recorder executor."""
from datetime import timedelta
from homeassistant.components.recorder.history import get_significant_states
from homeassistant.util import dt
from .analytics import KEYS,replay


def backfill(hass,cfg,end,weather_only=False):
    ids={i:cfg[k] for i,k in enumerate(KEYS) if cfg.get(k)}
    result={"weather_only":weather_only}
    start=end-timedelta(days=cfg["history_days"])
    while start<end:
        stop=min(end,start+timedelta(days=1))
        data=get_significant_states(hass,start,stop,list(set(ids.values())),significant_changes_only=False)
        events=[]
        for i,entity in ids.items():
            for state in data.get(entity,[]):
                v=state.state
                if i==0:
                    v=state.attributes.get("hvac_action","off" if v=="off" else "unknown") if v not in ("unavailable","unknown") else None
                if i in (1,2,3,4,5):
                    unit=state.attributes.get("unit_of_measurement")
                    if unit=="°C":
                        try:
                            v=float(v)*1.8+32
                        except ValueError:
                            v=None
                    elif unit!="°F":
                        v=None
                events.append((int(state.last_updated.timestamp()),i,v))
        replay(result,events,int(start.timestamp()),int(stop.timestamp()),dt.DEFAULT_TIME_ZONE)
        start=stop
    result["imported"]=str(cfg["history_days"])+" days requested · reconstructed"
    return result
