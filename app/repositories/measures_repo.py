"""Accès aux mesures : filtres, agrégats SQL, chargement en DataFrame, lecture pour le rejeu."""
import pandas as pd
from ..core.config import KPIS
from ..core.db import q

COLS = "id,ts,day,lon,lat,zone,operator,tech,rsrp,snr,dl,ul,cell_id,cell_changed,pollution,band,speed"
def where(operator, start, end):
    w, a = ["1=1"], []
    for cond, v in (("operator=?", operator), ("day>=?", start), ("day<=?", end)):
        if v: w.append(cond); a.append(v)
    return " and ".join(w), a
def load_df(operator=None, start=None, end=None):
    w, a = where(operator, start, end)
    df = pd.DataFrame(q(f"select {COLS} from measures where {w}", a))
    if len(df): df["ts"] = pd.to_datetime(df["ts"])
    return df
def filters():
    return {"operateurs": [r["operator"] for r in q("select distinct operator from measures order by 1")], **q("select min(day) debut,max(day) fin from measures")[0],
            "jours": [r["day"] for r in q("select distinct day from measures order by 1")]}
def stats(operator, start, end, rsrp_faible):
    w, a = where(operator, start, end)
    agg = "count(*) n,min(day) debut,max(day) fin,count(distinct day) jours,avg(rsrp) rsrp,avg(snr) snr,avg(dl) dl,avg(ul) ul,count(dl) n_dl,count(ul) n_ul,min(lat) lat_min,max(lat) lat_max,min(lon) lon_min,max(lon) lon_max"
    t = q(f"select {agg},count(distinct zone) zones,count(distinct operator) operateurs,avg(dl=0) dl_zero,avg(ul=0) ul_zero from measures where {w}", a)[0]
    return {"total": t, "par_operateur": q(f"select operator,{agg},avg(dl=0) dl_zero from measures where {w} group by operator order by n desc", a),
            "serie": q(f"select day,operator,count(*) n,avg(rsrp) rsrp,avg(snr) snr,avg(dl) dl,avg(ul) ul from measures where {w} group by day,operator order by day", a),
            "zones_degradees": q(f"select zone,count(*) n,avg(rsrp) rsrp,avg(snr) snr,avg(rsrp<?) part_faible from measures where {w} and rsrp is not null group by zone having n>=20 order by part_faible desc,n desc limit 10", [rsrp_faible] + a),
            "note_zones": "Zones = mailles de 0,01° (~1 km). Seules les mailles mesurées apparaissent : l'absence d'une maille ne signifie ni couverture ni absence de couverture. Seuil « faible » RSRP indicatif."}
def points(kpi, operator, start, end, limit):
    assert kpi in KPIS
    w, a = where(operator, start, end); w += f" and {kpi} is not null"
    n = q(f"select count(*) n from measures where {w}", a)[0]["n"]
    pts = q(f"select ts,lat,lon,operator,tech,{kpi} v from measures where {w} order by random() limit ?", a + [min(max(limit, 1), 10000)])
    return {"points": pts, "total": n, "affiches": len(pts), "note": "Échantillon aléatoire si le total dépasse la limite. Seuls les points mesurés sont affichés."}
def day_rows(operator, day):
    return q("select ts,lat,lon,zone,cell_id,cell_changed,pollution,speed,rsrp,snr,tech,band from measures where operator=? and day=? order by ts", (operator, day))
def operator_days():
    return q("select operator,day,count(*) n,sum(rsrp is not null) n_rsrp from measures group by operator,day order by day,operator")
def persistence(col, h=3):
    df = pd.DataFrame(q(f"select ts,operator,{col} v from measures where {col} is not null"))
    if df.empty: return None
    df["t"] = pd.to_datetime(df.ts); df = df.drop_duplicates(["operator", "t"])
    f = df[["operator", "t", "v"]].copy(); f["t"] = f.t - pd.Timedelta(seconds=h)
    m = df.merge(f, on=["operator", "t"], suffixes=("", "_f"))
    if len(m) < 30: return None
    err = m.v_f - m.v; return {"paires": len(m), "R²": round(1 - (err**2).sum() / ((m.v_f - m.v_f.mean())**2).sum(), 3), "RMSE": round((err**2).mean()**.5, 3), "MAE": round(err.abs().mean(), 3)}
