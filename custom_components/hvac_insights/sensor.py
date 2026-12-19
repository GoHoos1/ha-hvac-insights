from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.core import callback


async def async_setup_entry(hass,entry,async_add_entities):
    async_add_entities([Metric(entry,k,u) for k,u in {"detail":None,"delta":"°F","index":"%","minutes":"min","samples":None,"heating":"min","cooling":"min","possible auxiliary":"min","confirmed auxiliary":"min","kWh":"kWh"}.items()])


class Metric(SensorEntity):
    _attr_should_poll=False
    _unrecorded_attributes=frozenset({"environment","health","trace","days","cycles","table","alerts","rooms"})

    def __init__(self,entry,k,u):
        self.data=entry.runtime_data[0]
        self.uid=entry.entry_id
        self.k=k
        self._attr_unique_id=self.uid+"_"+k
        self._attr_name=entry.title+" "+dict(detail="Monitor",index="Relative split",minutes="Mode duration",samples="Comparable cycles",delta="Supply minus return").get(k,"Today "+k)
        self._attr_native_unit_of_measurement=u

    async def async_added_to_hass(self):
        @callback
        def update():
            self.async_write_ha_state()
        self.async_on_remove(async_dispatcher_connect(self.hass,self.uid,update))

    @property
    def native_value(self):
        v=self.data["view"]
        return v.get(self.k,self.data["days"][v["day"]].get(self.k,None if self.k=="kWh" else 0))

    @property
    def extra_state_attributes(self):
        if self.k!="detail":
            return None
        d=self.data
        return dict(d["view"],trace=d["trace"][-1:-181:-3][::-1],cycles=d["cycles"][-20:],days=dict(list(sorted(d["days"].items()))[-31:]),alerts=d.get("alerts",[])[:6])
