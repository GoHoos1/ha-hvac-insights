"""Minute coverage and independent, dated cycle evidence. Fahrenheit internally."""
if __package__:
    from .environment import observe,context
else:
    from environment import observe,context
from statistics import median
from datetime import datetime, timezone
import math

MODES=("heating","cooling","idle")
ENV=("humidity","wind","solar","rain","crawl")
DAY=86400


def band(temp):
    return "any" if temp is None else str(5*round(temp/5))


def collect(a,x):
    t,m=x["t"],x["mode"]
    p=a.get("prev")
    if p and t<=p["t"]:
        return
    observe(a,x)
    if m not in MODES:
        a.pop("prev",None)
        a.pop("run",None)
        return
    gap=not p or t-p["t"]>100
    if not gap:
        cell=a.setdefault("minutes",{}).setdefault(band(p["outside"]),[0,0,0])
        cell[MODES.index(p["mode"])]+=t-p["t"]
    if x["inside"] is None:
        a.pop("run",None)
        a["prev"]={k:x[k] for k in ("t","mode","inside","outside")}
        return
    run=a.get("run")
    if gap or not run or p["mode"]!=m:
        if run and not gap and not run["partial"]:
            rows=run["rows"]
            duration=(t-run["start"])/60
            stable=[r for r in rows if r[0]>=run["start"]+300]
            def med(i):
                values=[r[i] for r in stable if r[i] is not None]
                return round(median(values),3) if values and len(values)>=len(stable)*.8 else None
            if duration>=10 and len(stable)>=4 and not run["special"]:
                rate=round((p["inside"]-run["first"])*3600/(p["t"]-run["start"]),3)
                outside=med(1)
                if abs(rate)<15 and not (outside is not None and any(abs(r[1]-outside)>5 for r in stable if r[1]!=None)):
                    b=band(outside)
                    count=a.setdefault("counts",{}).setdefault(b,[0,0,0])
                    count[MODES.index(p["mode"])]+=1
                    record=[run["start"],p["mode"],b,med(2),rate,round(duration,1),run["hour"]]+[med(i+3) for i in range(len(ENV))]
                    record.extend(run.get("extra",[]))
                    a.setdefault("records",[]).append(record)
                    del a["records"][:-25000]
        run=a["run"]=dict(extra=context(a,x),start=t,first=x["inside"],hour=x["hour"],partial=gap or p["inside"] is None,rows=[],special=False)
    split=None
    if m!="idle" and None not in (x.get("supply"),x.get("return")):
        split=(x["supply"]-x["return"])*(-1 if m=="cooling" else 1)
    run["rows"].append([t,x["outside"],split]+[x.get(k) for k in ENV])
    if len(run["rows"])>1440:
        run["partial"]=True
        del run["rows"][:-1440]
    run["special"] |= bool(x.get("aux") or x.get("stage") or x.get("detail",m)!=m)
    a["prev"]={k:x[k] for k in ("t","mode","inside","outside")}


def matching(u,v):
    # Compare like weather only when context exists on both sides.
    if min(abs(u[6]-v[6]),24-abs(u[6]-v[6]))>5:
        return False
    return all(x is None or y is None or abs(x-y)<=lim
               for x,y,lim in zip(u[7:],v[7:],(20,6,250,.01,6)))


def report(a,now,anchor=0):
    coverage={b:[*[round(s/60,1) for s in seconds],*a.get("counts",{}).get(b,[0]*3)]
              for b,seconds in a.get("minutes",{}).items()}
    groups={}
    for r in a.get("records",[]):
        if r[0]>=anchor and r[2]!="any":
            groups.setdefault(r[1]+" "+r[2],[]).append(r)
    curves={}
    comparisons=[]
    for day,note in a.get("events",[])[-5:]:
        when=a.get("event_times",{}).get(day)
        if not when:
            continue
        shifts=[]
        for r in a.get("records",[])[-3000:]:
            if not (when+DAY<=r[0]<when+15*DAY and r[3] and r[3]>0 and r[2]!="any"):
                continue
            peers=[j[3] for j in a["records"][-3000:] if when-14*DAY<=j[0]<when and j[1:3]==r[1:3] and j[3] and j[3]>0 and matching(j,r)]
            if len(peers)>=3:
                shifts.append(100*(r[3]/median(peers)-1))
        comparisons.append([day,len(shifts),round(median(shifts),1) if len(shifts)>=6 else None])
    flags=[]
    for key,rows in groups.items():
        if rows[0][1]=="idle":
            continue
        pairs=[r for r in rows if r[3] is not None and r[3]>0]
        if len(pairs)<6:
            continue
        # Preserve the first six qualifying pairs even as rolling data ages out.
        ref=a.setdefault("fixed",{}).setdefault(str(anchor)+" "+key,pairs[:6])
        tail=[r for r in pairs if r[0]>ref[-1][0] and now-r[0]<=14*DAY][-12:]
        baseline=median(r[3] for r in ref)
        long=median(r[3] for r in pairs[-60:])
        matched=[]
        for r in tail:
            peers=[f for f in ref if matching(f,r)]
            if len(peers)>=2:
                matched.append([r[0],100*(r[3]/median(f[3] for f in peers)-1)])
        change=round(median(v for _,v in matched),1) if matched else None
        days=len({t//DAY for t,_ in matched})
        spread=median(abs(r[3]-baseline) for r in ref)
        limit=max(10,300*spread/baseline)
        alert=(len(matched)>=6 and days>=3 and now-matched[-1][0]<3*DAY
               and change<=-limit and sum(v<=-limit for _,v in matched)>=.75*len(matched))
        if alert:
            flags.append(key+"°F: sustained split decline "+str(change)+"% vs reference. Check airflow, sensors and equipment.")
        def avg(rs,i):
            return round(median(r[i] for r in rs),2) if rs else None
        idle=groups.get("idle "+rows[0][2],[])
        off=[avg([r for r in idle if ref[0][0]<=r[0]<=ref[-1][0]],4),
             avg([r for r in idle if r[0]>ref[-1][0] and now-r[0]<=14*DAY],4)]
        rate=[avg(ref,4),avg(tail,4)]
        duty=[round(100*y/(y-z),1) if y and z and y*z<0 else None for y,z in zip(off,rate)]
        curves[key]=dict(off=off,duty=duty,reference=round(baseline,2),long=round(long,2),recent=avg(tail,3),
                         change=change,n=len(matched),days=days,start=ref[0][0],end=ref[-1][0],
                         rate=[avg(ref,4),avg(tail,4)],duration=[avg(ref,5),avg(tail,5)],
                         history=[[r[0],r[3]] for r in pairs[-24:]],alert=alert)
    balance=[]
    for window in range(2):
        points=sorted((int(k.split()[1]),v["rate"][window]) for k,v in curves.items()
                      if k.startswith("heating ") and v["rate"][window] is not None and (not window or v["n"]>=6))
        balance.append(next((round(x-y*(u-x)/(z-y),1) for (x,y),(u,z) in zip(points,points[1:]) if y<=0<z and u-x<=10),None))
    return dict(balance=balance,comparisons=comparisons,coverage=coverage,curves=curves,flags=flags,anchor=anchor,
                imported=a.get("imported","Off"),events=a.get("events",[])[-20:])

KEYS=("thermostat","inside","return","supply","outside","crawl","solar","wind","rain","humidity","aux","stage","crawl_rh")


def replay(a,events,start,end,tz=timezone.utc):
    events=iter(sorted(events,key=lambda e:e[0]))
    event=next(events,None)
    values={}
    for t in range(start,end,60):
        while event and event[0]<=t:
            when,i,v=event
            values[KEYS[i]]=(when,v)
            event=next(events,None)
        x={"t":t,"hour":datetime.fromtimestamp(t,tz).hour}
        for k in KEYS:
            when,v=values.get(k,(0,None))
            if k=="thermostat":
                x["mode"]="idle" if v=="off" else v
            elif k=="aux":
                x[k]=v=="on"
            elif k=="stage":
                x[k]=v in ("stage 1","stage 2","emergency heat")
            else:
                try:
                    val=float(v)
                    x[k]=val if math.isfinite(val) and (t-when<7200 or (a.get("weather_only") and k in ("rain","solar") and val==0 and t-values.get("wind",(0,None))[0]<900 and values.get("wind",(0,None))[1] not in (None,"unknown","unavailable"))) else None
                except (ValueError,TypeError):
                    x[k]=None
        collect(a,x)
    return a
