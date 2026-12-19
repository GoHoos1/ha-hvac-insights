"""Shadow models only. No alert or thermostat writes."""
from math import sin, cos, pi, log, sqrt
from statistics import mean, median
from datetime import datetime, timezone

LABELS=['Outside','Humidity','Wind','Sun','Rain rate','Crawlspace','Sun 30m','Sun 1h','Sun 3h','Sun 6h','Rain 1h','Rain 3h','Rain 6h','Rain 24h','Hour sin','Hour cos','Dew point','Elevation','Azimuth sin','Azimuth cos','Since sunset','Since rain','Crawl RH']


def observe(a,x):
    t=x['t']
    q=a.setdefault('weather',[])
    if q and t<=q[-1][0]:
        return
    if q and t-q[-1][0]>100:
        q.clear()
    q.append([t,x.get('solar'),x.get('rain')])
    del q[:-1440]
    if (x.get('rain') or 0)>0:
        a['wet']=t
    if x.get('elevation') is not None:
        if a.get('alt',-1)>=0>x['elevation']:
            a['sunset']=t
        a['alt']=x['elevation']


def context(a,x):
    q=a['weather']
    def window(n,i):
        z=[r[i] for r in q[-n:] if r[i]!=None]
        return round(mean(z)*(n/60 if i==2 else 1),4) if len(z)>=n*.9 else None
    def since(k):
        return round((x['t']-a[k])/3600,2) if k in a else None
    az=x.get('azimuth')
    return [window(n,1) for n in (30,60,180,360)]+[window(n,2) for n in (60,180,360,1440)]+[x.get('elevation'),az,since('sunset'),since('wet'),x.get('crawl_rh')]


def features(r):
    out=float(r[2])
    rh=r[7]
    dew=None
    if rh and 0<rh<=100:
        c=(out-32)/1.8
        g=log(rh/100)+17.62*c/(243.12+c)
        dew=243.12*g/(17.62-g)*1.8+32
    hour=r[6]*pi/12
    extra=r[12:] if len(r)>=25 else [None]*13
    az=extra[9]
    return [out]+r[7:12]+extra[:8]+[sin(hour),cos(hour),dew,extra[8]]+([sin(az*pi/180),cos(az*pi/180)] if az!=None else [None,None])+extra[10:]


def fit(rows,cols):
    # Standardized ridge regression, intercept unpenalized, missing values
    # imputed exclusively from the training set.
    avg=mean(y for x,y,d in rows)
    stats=[]
    for j in cols:
        v=[x[j] for x,y,d in rows if x[j]!=None]
        if len(v)<len(rows)*.7 or max(v)==min(v):
            continue
        m=mean(v)
        stats.append((j,m,sqrt(mean((u-m)**2 for u in v))))
    def norm(x):
        return [(x[j]-m)/s if x[j]!=None else 0 for j,m,s in stats]
    z=[norm(x) for x,y,d in rows]
    residual=[y-avg for x,y,d in rows]
    w=[0.]*len(stats)
    for _ in range(18):
        for j,col in enumerate(zip(*z)):
            ss=sum(u*u for u in col)
            new=(sum(u*v for u,v in zip(col,residual))+w[j]*ss)/(ss+6)
            residual=[v+(w[j]-new)*u for u,v in zip(col,residual)]
            w[j]=new
    return lambda x:avg+sum(u*v for u,v in zip(norm(x),w)),{LABELS[j]:round(v,3) for (j,m,s),v in zip(stats,w)}


def model(rows):
    days=sorted({d for x,y,d in rows})
    result=dict(n=len(rows),days=len(days))
    if len(days)<5 or len(rows)<24:
        return result
    testdays=days[-max(2,len(days)//4):]
    train=[r for r in rows if r[2]<testdays[0]]
    test=[r for r in rows if r[2]>=testdays[0]]
    if len(train)<16 or len(test)<5:
        return result
    base,_=fit(train,[0])
    full,weights=fit(train,range(len(LABELS)))
    def error(fn):
        return round(mean(abs(y-fn(x)) for x,y,d in test),3)
    result.update(base=error(base),weather=error(full),held=len(test),weights=weights,
                  points=[[d,round(y,2),round(full(x),2)] for x,y,d in test[-30:]])
    return result


def summarize(a,tz=timezone.utc):
    groups={}
    solar_grid={}
    lag=[]
    bins={}
    curves={}
    for r in a.get('records',[])[-1200:]:
        if r[2]=='any' or len(r)<12:
            continue
        x=features(r)
        day=datetime.fromtimestamp(r[0],tz).date().isoformat()
        mode=r[1]
        for name,y in [('rate',r[4]),('split',r[3]),('minutes',r[5])]:
            if y!=None:
                groups.setdefault(mode+' '+name,[]).append((x,y,day))
        sun,rain=x[3:5]
        tags=[]
        if sun is not None:
            idx=0 if sun==0 else 1 if sun<100 else 2 if sun<300 else 3 if sun<600 else 4
            solar_grid.setdefault(r[2],[0]*5)[idx]+=1
            lag.append([r[0],sun,x[6],x[7],x[8],x[9]])
        if sun!=None:
            tags.append('Bright' if sun>=300 else 'Dim' if sun>0 else 'Dark')
        if rain!=None:
            tags.append('Wet' if rain>0 or (x[10] or 0)>0 else 'Dry')
        if x[17]!=None:
            tags.append('Day' if x[17]>0 else 'Night')
        if x[0]<=40 and (x[1] or 0)>=80:
            tags.append('Frost risk')
        for tag in tags:
            key=tag+' '+r[2]
            cell=bins.setdefault(key,[0,0,0])
            cell[('heating','cooling','idle').index(mode)]+=1
            if r[3]!=None:
                curves.setdefault(mode+' '+tag,{}).setdefault(r[2],[]).append(r[3])
    return dict(grid=solar_grid,lag=lag[-36:],models={k:model(v) for k,v in groups.items()},bins=bins,
                curves={k:{b:round(median(v),2) for b,v in bands.items()} for k,bands in curves.items()})
