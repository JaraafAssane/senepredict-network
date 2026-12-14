"""Rejeu temps réel : rejoue des mesures RÉELLES seconde par seconde et prédit en continu.
Aucune valeur n'est simulée : seul le rythme d'arrivée est reproduit (accélérable)."""
from datetime import datetime, timedelta
from . import ml as M, risk

def _r(x, n=2): return None if x is None or x != x else round(float(x), n)

class Replay:
    def __init__(self, arts, th, params):
        self.arts, self.th, self.p = arts, th, params
        self.buf, self.pending, self.i = {}, {}, 0
        self.acc = {t: dict(n=0, sm=0.0, sb=0.0) for t in ("RSRP", "SNR")}
    def live(self):
        out = {}
        for t, a in self.acc.items():
            if a["n"]:
                rm, rb = (a["sm"] / a["n"]) ** .5, (a["sb"] / a["n"]) ** .5
                out[t.lower()] = {"n": a["n"], "rmse_modele": _r(rm, 3), "rmse_base": _r(rb, 3), "gain_pct": _r((1 - rm / rb) * 100, 1) if rb else None}
        return out
    def step(self, row):
        ts = datetime.strptime(row["ts"], "%Y-%m-%d %H:%M:%S"); self.i += 1
        feats = M.stream_features(self.buf, ts, row); cur = {"RSRP": row.get("rsrp"), "SNR": row.get("snr")}; matured = {}
        for t in ("RSRP", "SNR"):
            hit = self.pending.pop((t, ts), None)
            if hit is not None and cur[t] is not None:
                pred, base, tp = hit; a = self.acc[t]; a["n"] += 1; a["sm"] += (cur[t] - pred) ** 2; a["sb"] += (cur[t] - base) ** 2
                matured[t] = {"ts": tp.strftime("%Y-%m-%d %H:%M:%S"), "pred": _r(pred), "reel": _r(cur[t]), "base": _r(base)}
        preds = {}
        for t in ("RSRP", "SNR"):
            art = self.arts.get(t)
            if art and cur[t] is not None:
                pred = cur[t] + M.predict_delta(art, feats); h = art["horizon_s"]; self.pending[(t, ts + timedelta(seconds=h))] = (pred, cur[t], ts)
                preds[t] = {"h": h, "valeur": _r(pred), "bas": _r(pred + art["q10"]), "haut": _r(pred + art["q90"]), "algo": art["algo"], "statut": art.get("statut")}
        ra = self.arts.get("RISK"); ok_now = bool(ra) and row.get("rsrp") is not None and row["rsrp"] >= ra["thr"] and not (row.get("snr") is not None and row["snr"] < ra["thr_snr"])
        proba = M.predict_proba(ra, feats) if ok_now else None
        cls = risk.classify(row.get("rsrp"), row.get("snr"), (preds.get("RSRP") or {}).get("valeur"), (preds.get("SNR") or {}).get("valeur"), proba, self.th, self.p, bool(ra))
        self.buf[ts] = (M._f(row.get("rsrp")), M._f(row.get("snr")))
        for k in [k for k in self.buf if k < ts - timedelta(seconds=40)]: del self.buf[k]
        for k in [k for k in self.pending if k[1] < ts]: del self.pending[k]
        return {"i": self.i, "ts": row["ts"], "lat": row.get("lat"), "lon": row.get("lon"), "zone": row.get("zone"), "cell": row.get("cell_id"), "tech": row.get("tech"), "vitesse": _r(row.get("speed"), 1),
                "rsrp": _r(row.get("rsrp")), "snr": _r(row.get("snr")), "pred": preds, "proba": _r(proba, 3), "risque": cls, "mature": matured, "live": self.live()}
