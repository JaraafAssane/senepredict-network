"""Registre des modèles entraînés (table models + fichiers joblib)."""
import json
from ..core.db import ex, q, now

def trained():
    rows = [{**r, "metrics": json.loads(r["metrics"])} for r in q("select * from models order by id desc")]
    has_active = {r["target"] for r in rows if r.get("active")}; legacy = set()
    for r in rows:
        r["actif"] = bool(r.get("active"))
        if r["target"] not in has_active and r["target"] not in legacy and r["path"] is not None: r["actif"] = True; legacy.add(r["target"])   # anciennes bases : dernier modèle = actif
    return rows
def latest():
    out = {}
    for r in trained():
        t = r["target"]
        if t not in out or (r["actif"] and not out[t]["actif"]): out[t] = r
    return list(out.values())
def active_by_target(): return {r["target"]: r for r in trained() if r["actif"]}
def latest_batch():
    b = q("select max(batch) b from models")[0]["b"]
    return [r for r in trained() if r.get("batch") == b] if b else []
def next_version(target, horizon_s): return q("select coalesce(max(version),0) v from models where target=? and coalesce(horizon_s,-1)=?", (target, horizon_s if horizon_s is not None else -1))[0]["v"] + 1
def deactivate(target): ex("update models set active=0 where target=?", (target,))
def insert(r, version, path, active, batch, username):
    ex("insert into models(target,kind,algo,horizon,trained_at,version,status,n_rows,period,metrics,path,user,horizon_s,active,batch) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
       (r["target"], r["kind"], r["algo"], r["horizon"], now(), version, r["status"], r["n_rows"], r["period"], json.dumps(r["metrics"]), path, username, r.get("horizon_s"), 1 if active else 0, batch))
def set_active(target, horizon_s):
    b = q("select max(batch) b from models")[0]["b"]
    r = q("select id from models where target=? and horizon_s=? and path is not null and batch=? order by id desc limit 1", (target, horizon_s, b))
    if not r: return False
    deactivate(target); ex("update models set active=1 where id=?", (r[0]["id"],)); return True
