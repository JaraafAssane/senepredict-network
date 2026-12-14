"""Modèles : entraînement en tâche d'arrière-plan, état des prévisions, évaluation du niveau 2, zones susceptibles de se dégrader."""
import threading
import joblib
import numpy as np
import pandas as pd
from ..core.config import MODELS_DIR
from ..core.db import log, now
from ..core.errors import AppError
from ..domain import analytics as A, ml as M, risk
from ..repositories import models_repo as MR
from ..repositories.measures_repo import load_df
from ..repositories.settings_repo import risk_params, thresholds
from .analysis_service import need
from .cache import cached, clear as clear_cache

_state = {"etat": "inactif", "etape": 0, "total": 0, "message": "", "erreur": None, "resultats": None, "debut": None}
_lock = threading.Lock(); _artifacts = {}

def status(): return dict(_state)
def start_training(username):
    with _lock:
        if _state["etat"] == "en_cours": raise AppError(409, "Un entraînement est déjà en cours.")
        df = load_df(); need(df)
        _state.update(etat="en_cours", etape=0, total=0, message="Démarrage", erreur=None, resultats=None, debut=now())
    threading.Thread(target=_run, args=(df, username), daemon=True).start(); return status()
def _run(df, username):
    try:
        batch = now(); res = M.train(df, thresholds(), lambda i, n, msg: _state.update(etape=i, total=n, message=msg))
        for t in {r["target"] for r in res}: MR.deactivate(t)
        out = []
        for r in res:
            v = MR.next_version(r["target"], r.get("horizon_s")); path = None
            if r["artifact"] is not None:
                path = str(MODELS_DIR / f"{r['target'].lower().replace(' ', '_')}_h{r.get('horizon_s')}_v{v}.joblib"); joblib.dump(r["artifact"], path)
            MR.insert(r, v, path, r.get("selected", False), batch, username)
            out.append({"target": r["target"], "horizon_s": r.get("horizon_s"), "status": r["status"], "selected": r.get("selected", False)})
        _artifacts.clear(); clear_cache(); log(username, "entrainement_modeles", ", ".join(f"{o['target']}@{o['horizon_s']}:{o['status']}" for o in out if o["selected"]))
        _state.update(etat="termine", message="Entraînement terminé", resultats=out)
    except Exception as e:   # l'erreur est remontée à l'interface
        _state.update(etat="erreur", erreur=str(e) or e.__class__.__name__)

def active_artifacts():
    out = {}
    for t, row in MR.active_by_target().items():
        if not row["path"]: continue
        try:
            if row["path"] not in _artifacts: _artifacts[row["path"]] = M.load_artifact(row["path"])
        except FileNotFoundError: continue
        a = dict(_artifacts[row["path"]]); a["statut"], a["version"] = row["status"], row["version"]; out["RISK" if t == "Risque de chute" else t] = a
    return out
def test_start(arts):
    cuts = [pd.Timestamp(a["debut_test"]) for a in arts.values() if a.get("debut_test")]; return max(cuts) if cuts else None

def forecast_status():
    rows = MR.latest_batch(); cibles = []
    for target in ("RSRP", "SNR"):
        hs = sorted([r for r in rows if r["target"] == target], key=lambda r: r["horizon_s"] or 0); hz = []
        for r in hs:
            t = r["metrics"].get("test", {})
            hz.append({"horizon_s": r["horizon_s"], "status": r["status"], "algo": r["algo"], "actif": r["actif"], "gain_rmse_pct": t.get("gain_rmse_pct"), "rmse_modele": (t.get("modele") or {}).get("rmse"), "rmse_baseline": (t.get("baseline") or {}).get("rmse"),
                       "criteres_valides": r["metrics"].get("criteres_valides"), "comparaison_algos": r["metrics"].get("comparaison_algos"), "intervalle_80": r["metrics"].get("intervalle_80")})
        cibles.append({"cible": target, "actif": next((r for r in hs if r["actif"]), None), "horizons": hz})
    rk = next((r for r in rows if r["target"] == "Risque de chute"), None)
    return {"entraine_le": rows[0]["trained_at"] if rows else None, "cibles": cibles, "risque": rk, "classes": risk.CLASSES, "regles": risk.RULES, "parametres": risk_params(), "seuils": thresholds(),
            "evaluation": evaluation(), "note": "L'horizon actif par défaut est le plus long horizon validé jusqu'à 10 s. Les paramètres de risque sont indicatifs."}

def _scored(df, arts):
    th, p = thresholds(), risk_params(); cut = test_start(arts); b = M.build(df); t = b[b.ts >= cut].copy(); n = len(t); rt, st = th["rsrp"][2], th["snr"][2]
    pr, ps, pb = (np.full(n, np.nan) for _ in range(3))
    for label, col, arr in (("RSRP", "rsrp", pr), ("SNR", "snr", ps)):
        a = arts.get(label)
        if a and n: arr[:] = t[col].values + a["model"].predict(t[a["feats"]])
    ra = arts.get("RISK"); H = ra["horizon_s"] if ra else M.RISK_H; t["ok_now"] = (t.rsrp >= rt) & ~(t.snr < st)
    if ra and n and t.ok_now.any(): pb[t.ok_now.values] = ra["model"].predict_proba(t.loc[t.ok_now, ra["feats"]])[:, 1]
    fr = t[f"rsrp_t{H}"] if f"rsrp_t{H}" in t else pd.Series(np.nan, index=t.index); fs = t[f"snr_t{H}"] if f"snr_t{H}" in t else pd.Series(np.nan, index=t.index)
    t["ok"] = t.ok_now & (fr.notna() | fs.notna()); t["evt"] = ((fr < rt) | (fs < st)) & t.ok
    t["pred_rsrp"], t["pred_snr"], t["proba"] = pr, ps, pb; t["niveau"] = risk.levels(t.rsrp, t.snr, pr, ps, pb, th, p)
    return t
def _prf(alert, t):
    a = alert & t.ok; tp = int((a & t.evt).sum()); prec = tp / a.sum() if a.sum() else None; rec = tp / t.evt.sum() if t.evt.sum() else None
    f1 = 2 * prec * rec / (prec + rec) if prec and rec else None; r3 = lambda x: None if x is None else round(float(x), 3)
    return {"precision": r3(prec), "rappel": r3(rec), "f1": r3(f1), "alertes": int(a.sum())}
def evaluation():
    def f():
        arts = active_artifacts()
        if not arts.get("RISK"): return None
        df = load_df()
        if df.empty: return None
        t = _scored(df, arts); th = thresholds(); ok = t.ok
        if not len(t) or not ok.any(): return None
        base = float(t.evt[ok].mean()); classes = []
        for k in range(3):
            mk = (t.niveau == k) & ok; tr = float(t.evt[mk].mean()) if mk.any() else None
            classes.append({"classe": risk.CLASSES[k], "n": int(mk.sum()), "taux_reel": None if tr is None else round(tr, 4), "lift": None if tr is None or not base else round(tr / base, 2)})
        rates = [c["taux_reel"] for c in classes if c["taux_reel"] is not None]; margin = np.fmin(t.rsrp - th["rsrp"][2], t.snr - th["snr"][2])
        def compare(level):
            alert = (t.niveau >= level) & ok; k = int(alert.sum())
            if not k: return {"modele": _prf(alert, t), "baseline": None}
            ba = pd.Series(False, index=t.index); ba[margin[ok].nsmallest(k).index] = True
            return {"modele": _prf(alert, t), "baseline": _prf(ba, t)}
        return {"horizon_s": arts["RISK"]["horizon_s"], "debut_test": str(t.ts.min()), "fin_test": str(t.ts.max()), "n_evalues": int(ok.sum()), "taux_evenement": round(base, 4), "classes": classes,
                "ordre_croissant": all(a <= b for a, b in zip(rates, rates[1:])), "alertes": {"possible_ou_plus": compare(1), "importante": compare(2)},
                "definition": "Événement réel : RSRP ou SNR sous le seuil « faible » à l'horizon du classifieur, alors que les deux sont au-dessus aujourd'hui. Baseline : mêmes volumes d'alertes, choisis parmi les mesures les plus proches d'un seuil. Période de test hors apprentissage."}
    return cached("fevaluation", (), f)
def forecast_zones(operator):
    def f():
        arts = active_artifacts()
        if not arts.get("RISK"): raise AppError(409, "Aucun classifieur de risque actif : lancez l'entraînement dans « Prévisions et vigilance ».")
        df = load_df(operator)
        if df.empty: raise AppError(404, "Aucune donnée pour ce périmètre.")
        t = _scored(df, arts)
        if not len(t): return {"zones": [], "evaluation": evaluation(), "note": "Aucune mesure dans la période de test."}
        t = t.assign(ok_now_=t.ok_now, p1=(t.niveau == 1) & t.ok_now, p2=(t.niveau == 2) & t.ok_now, p3=t.niveau == 3, reel=t.evt.where(t.ok))
        g = t.groupby(["operator", "zone"]).agg(n=("rsrp", "size"), n_ok=("ok_now_", "sum"), c1=("p1", "sum"), c2=("p2", "sum"), part_insuffisante=("p3", "mean"), taux_reel=("reel", "mean"), lat=("lat", "mean"), lon=("lon", "mean")).reset_index()
        g = g[(g.n >= 20) & (g.n_ok >= 10)].copy(); g["part_possible"], g["part_importante"] = g.c1 / g.n_ok, g.c2 / g.n_ok; g["part_risque"] = g.part_possible + g.part_importante
        g = g.sort_values(["part_risque", "n"], ascending=False).head(60).drop(columns=["c1", "c2"])
        return {"zones": A.rows(g.round(3)), "periode_test": [str(t.ts.min()), str(t.ts.max())], "evaluation": evaluation(),
                "note": "Période de test, hors apprentissage. Les parts de vigilance portent sur les mesures encore au-dessus des seuils ; « insuffisante » est la part déjà sous un seuil. Une zone n'apparaît que si elle a été mesurée (au moins 20 mesures) : aucune conclusion sur les zones non mesurées."}
    return cached("fzones", (operator,), f)
