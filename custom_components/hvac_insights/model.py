"""Local one-minute observations. All temperatures normalized to Fahrenheit."""
from statistics import median


def mid(values):
    valid = [x for x in values if x is not None]
    return round(median(valid), 3) if valid else None


def learn(d, x, cfg):
    t, mode, inside, out = [x[k] for k in ("t", "mode", "inside", "outside")]
    active = mode in ("heating", "cooling")
    sign = -1 if mode == "cooling" else 1
    delta = None if None in (x.get("supply"), x.get("return")) else round(x["supply"]-x["return"], 2)
    days = d.setdefault("days", {})
    day = days.setdefault(x["day"], {})
    if len(days) > 730:
        del days[min(days)]
    cycles = d.setdefault("cycles", [])
    models = d.setdefault("models", {})
    last = d.get("last")
    if last and t <= last["t"]:
        return d["view"]
    gap = not last or t-last["t"] > 100
    if not gap:
        previous = days.get(last["day"], day)
        minutes = (t-last["t"])/60
        for key in set([last["mode"], last["detail"], "observed"]):
            previous[key] = round(previous.get(key, 0)+minutes, 3)
        if last.get("kw") is not None:
            previous["kWh"] = round(previous.get("kWh", 0)+minutes*last["kw"]/60, 5)
    run = d.get("run")
    if gap or not run or run["mode"] != mode:
        if run and not gap and run["mode"] != "unknown":
            length = (t-run["start"])/60
            rate = None
            if length >= 10 and run["first"] is not None and last["inside"] is not None:
                rate = round((last["inside"]-run["first"])*60/max(1,length-1), 3)
            row = dict(mode=run["mode"], start=run["start"], minutes=round(length,1),
                       rate=rate, split=mid(run["splits"]), outdoor=mid(run["weather"]),
                       partial=run["partial"], special=run["special"])
            if row["mode"] in ("heating","cooling"):
                cycles.append(row)
                del cycles[:-500]
            if rate is not None and not row["partial"] and not row["special"] and abs(rate)<15:
                bucket = "any" if row["outdoor"] is None else str(5*round(row["outdoor"]/5))
                group = models.setdefault(row["mode"]+" "+bucket, [])
                group.append([rate,row["split"]])
                del group[:-60]
        run = d["run"] = dict(mode=mode,start=t,first=inside,splits=[],weather=[],
                               partial=gap or last["mode"]=="unknown",special=False,high=0,low=0)
        if active and not run["partial"]:
            day["starts"] = day.get("starts",0)+1
    age = (t-run["start"])/60
    if out is not None:
        run["weather"].append(out)
        del run["weather"][:-720]
    if delta is not None and age>=5:
        run["splits"].append(delta*sign)
        del run["splits"][:-720]
    table = {}
    for key, group in models.items():
        rates = [v[0] for v in group]
        r = mid(rates)
        splits = [v[1] for v in group if v[1] is not None]
        table[key] = dict(n=len(group), rate=r, spread=mid([abs(v-r) for v in rates]),
                          split=mid(splits), pairs=len(splits))
    band = "any" if out is None else str(5*round(out/5))
    def model(m, b=band):
        return table.get(m+" "+b,{})
    base = model(mode)
    expected = base.get("split")
    stable = active and age>=7 and base.get("pairs",0)>=6 and expected and expected>3
    recent = mid(run["splits"][-3:]) if delta is not None else None
    index = round(100*recent/expected) if stable and recent is not None else None
    detail = mode
    if mode=="heating":
        if x.get("aux"):
            detail="confirmed auxiliary"
        elif cfg["equipment"] in ("Heat pump","Dual fuel","Geothermal") and x.get("aux") is None:
            run["high"] = run["high"]+1 if index and index>145 and recent>expected+8 else 0
            if run["high"]>=3:
                detail="possible auxiliary"
            elif cfg["equipment"]=="Heat pump" and age>=8 and out is not None and out<45 and delta is not None and delta<0 and max(run["splits"],default=0)>7:
                detail="possible defrost"
    if x.get("stage"):
        detail=x["stage"]
    if detail!=mode:
        run["special"]=True
    x["detail"]=detail
    d["last"]=x
    run["low"]=run["low"]+1 if index is not None and index<cfg.get("threshold",70) and detail==mode else 0
    issues=[]
    if run["low"]>=5:
        issues.append("Low air temperature split for current conditions")
    if active and age>=cfg.get("limit",120):
        issues.append("Extended continuous operation")
    if sum(1 for c in cycles if not c["partial"] and t-c["start"]<=3600 and c["minutes"]<5)>=3:
        issues.append("Repeated short cycles")
    d["missing"]=d.get("missing",0)+1 if mode=="unknown" or inside is None or x.get("missing") else 0
    if d["missing"]>=5:
        issues.append("Missing or stale input")
    predictions={}
    target=x.get("target")
    if active and inside is not None and target is not None and base.get("n",0)>=6 and sign*base["rate"]>0 and detail==mode:
        predictions["Minutes to target"]=round(max(0,(target-inside)/base["rate"]*60))
        predictions["Minutes per additional degree"]=round(60/abs(base["rate"]))
    idle=model("idle")
    if idle.get("n",0)>=6 and inside is not None:
        predictions["Indoor after 1 h off (F)"]=round(inside+idle["rate"],1)
    for label,temp in [("Current",out),("Tomorrow",x.get("tomorrow")),("Tonight",x.get("tonight"))]:
        if temp is None or inside is None:
            continue
        b=str(5*round(temp/5))
        off=model("idle",b)
        heat=temp<inside
        on=model("heating" if heat else "cooling",b)
        if min(on.get("n",0),off.get("n",0))>=6 and off["rate"]*on["rate"]<0:
            hours=round(24*off["rate"]/(off["rate"]-on["rate"]),1)
            predictions[label+" steady load (h/day)"]=hours
            if cfg.get("watts") and cfg.get("price"):
                predictions[label+" daily cost"]=round(hours*cfg["watts"]*cfg["price"]/1000,2)
        if label=="Tonight" and heat and on.get("n",0)>=6 and cfg["equipment"]=="Heat pump":
            predictions["Aux risk at low"]="Elevated" if on["rate"]<=0.3 else "Lower"
    trace=d.setdefault("trace",[])
    trace.append([t,inside,out,delta,detail])
    del trace[:-1440]
    d["view"]=dict(**x,delta=delta,index=index,expected=expected,minutes=int(age),
                   samples=base.get("n",0),issues=issues,predictions=predictions,
                   table=table,band=band,equipment=cfg["equipment"])
    return d["view"]
