import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector

FIELDS = {"thermostat":"climate","equipment":["Heat pump","Dual fuel","Geothermal","Gas","Oil","Propane","Resistance","Mini split","AC","Other"],"inside":"sensor","outside":"sensor","return":"sensor","supply":"sensor","rooms":"multi","aux":"binary_sensor","stage":"sensor","power":"sensor","tonight":"sensor","tomorrow":"sensor","humidity":"sensor","wind":"sensor","solar":"sensor","threshold":70,"limit":120,"watts":0,"price":0,"mobile":"text","persistent":True}


FIELDS.update(crawl="sensor",rain="sensor",history_days=0,reference_date="text",service_date="text",service_note="text")


def valid_date(value):
    from datetime import date
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as err:
        raise vol.Invalid("Use YYYY-MM-DD") from err


def schema():
    fields={}
    for name, kind in FIELDS.items():
        if name=="history_days":
            fields[vol.Optional(name,default=0)]=vol.All(vol.Coerce(int),vol.Range(min=0,max=31))
        elif name in ("reference_date","service_date"):
            fields[vol.Optional(name)]=valid_date
        elif isinstance(kind,list):
            fields[vol.Required(name)] = vol.In(kind)
        elif isinstance(kind,str):
            key=vol.Required(name) if name=="thermostat" else vol.Optional(name)
            fields[key]=str if kind=="text" else selector.selector({"entity":{"domain":"sensor" if kind=="multi" else kind,"multiple":kind=="multi"}})
        else:
            fields[vol.Optional(name,default=kind)]=bool if kind is True else vol.All(vol.Coerce(float),vol.Range(min=0))
    return vol.Schema(fields)


class Flow(config_entries.ConfigFlow, domain="hvac_insights"):
    VERSION=1

    async def async_step_user(self,user_input=None):
        if user_input is not None:
            await self.async_set_unique_id(user_input["thermostat"])
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title="HVAC Insights "+user_input["thermostat"].split(".")[1],data=user_input)
        return self.async_show_form(step_id="user",data_schema=schema())

    @staticmethod
    def async_get_options_flow(config_entry):
        return Options()


class Options(config_entries.OptionsFlow):
    async def async_step_init(self,user_input=None):
        current=self.config_entry.options or self.config_entry.data
        form=vol.Schema({k:v for k,v in schema().schema.items() if str(k)!="thermostat"})
        if user_input is not None:
            return self.async_create_entry(title="",data=dict(user_input,thermostat=current["thermostat"]))
        return self.async_show_form(step_id="init",data_schema=self.add_suggested_values_to_schema(form,current))
