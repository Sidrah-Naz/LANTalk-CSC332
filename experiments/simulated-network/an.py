import csv,json,math,glob,os
from statistics import mean
O="/tmp/w/emu/out/"
def p95(v): v=sorted(v); return v[math.ceil(.95*len(v))-1]
def load(c,r):
    p=f"{O}{c}-{r}.csv"
    if not os.path.exists(p+".json"): return None
    j=json.load(open(p+".json")); R=[{k:float(v) if v else None for k,v in x.items()} for x in csv.DictReader(open(p))]
    return R,j
def res():
    out=[]
    for c in("chat","file","filedefault"):
        for r in(1,2,3):
            x=load(c,r)
            if not x: continue
            R,j=x; d=[q["delivered_ms"]-q["sent_ms"] for q in R if q["delivered_ms"]]
            s,e=(j["start_ms"],j["end_ms"]) if j["bytes"] else (5000,28500)
            w=[q["delivered_ms"]-q["sent_ms"] for q in R if q["delivered_ms"] and s<=q["sent_ms"]<=e]
            out.append(dict(cond=c,run=r,sent=len(R),delivered=len(d),mean=mean(d),p95=p95(d),max=max(d),wmean=mean(w),wp95=p95(w),wn=len(w),secs=(e-s)/1000 if j["bytes"] else None,mib=j["bytes"]/2**20/((e-s)/1000) if j["bytes"] else None,state=j["state"],late=max(q["sent_ms"]-q["due_ms"] for q in R)))
    return out
def due(c):
    v=[]
    for r in(1,2,3):
        R,j=load(c,r); s,e=(j['start_ms'],j['end_ms']) if j['bytes'] else (5000,28500)
        v.append(mean(q['delivered_ms']-q['due_ms'] for q in R if s<=q['sent_ms']<=e))
    return mean(v)
if __name__=="__main__":
    for r in res(): print({k:round(v,2) if isinstance(v,float) else v for k,v in r.items()})
