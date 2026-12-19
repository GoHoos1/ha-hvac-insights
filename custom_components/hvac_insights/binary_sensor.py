from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.core import callback


async def async_setup_entry(hass,entry,async_add_entities):
    async_add_entities([Problem(entry)])


class Problem(BinarySensorEntity):
    _attr_should_poll=False
    _attr_device_class="problem"

    def __init__(self,entry):
        self.entry=entry
        self._attr_name=entry.title+" Problem"
        self._attr_unique_id=entry.entry_id+"_problem"

    @property
    def is_on(self):
        return bool(self.entry.runtime_data[0]["view"]["issues"])

    async def async_added_to_hass(self):
        @callback
        def update():
            self.async_write_ha_state()
        self.async_on_remove(async_dispatcher_connect(self.hass,self.entry.entry_id,update))
