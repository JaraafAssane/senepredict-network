"""Moteur prédictif : RSRP et SNR à plusieurs horizons, comparaison d'algorithmes, classifieur de risque.
Chaque modèle est comparé à une baseline simple (valeur actuelle) et validé de trois façons : test chronologique final avec embargo,
validation par jours, validation par blocs géographiques. L'horizon actif par défaut est le plus long horizon validé, plafonné à MAX_ACTIVE_H."""
from datetime import timedelta
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier as HGC, HistGradientBoostingRegressor as HGR, RandomForestRegressor as RFR
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.metrics import average_precision_score, mean_absolute_error, mean_squared_error, r2_score, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline

HORIZONS = (1, 3, 5, 10, 20, 30)   # secondes ; modifiable (tests)
RISK_H = 5
MAX_ACTIVE_H = 10   # plafond opérationnel indicatif : au-delà, l'erreur absolue devient large même si le gain sur la baseline reste net
LAGS = [f"{k}_lag{i}" for k in ("rsrp", "snr") for i in range(1, 6)]
FEATS = ["rsrp", "snr"] + LAGS + ["rsrp_mean5", "rsrp_std5", "snr_mean5", "snr_std5", "rsrp_d1", "rsrp_d3", "snr_d1", "speed", "cell_changed", "pollution"]
def _m(x): return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), 4)
def _rmse(y, p): return float(np.sqrt(mean_squared_error(y, p)))

def algos():
    a = {"HistGradientBoosting": lambda it=150: HGR(max_iter=it, learning_rate=0.08, max_leaf_nodes=15, l2_regularization=1.0, random_state=42),
         "RandomForest": lambda it=150: make_pipeline(SimpleImputer(strategy="median"), RFR(n_estimators=80, max_depth=12, min_samples_leaf=5, max_features=0.6, max_samples=0.6, n_jobs=-1, random_state=42))}
    try:
        from xgboost import XGBRegressor
        a["XGBoost"] = lambda it=150: XGBRegressor(n_estimators=it, learning_rate=0.08, max_depth=5, subsample=0.8, colsample_bytree=0.8, n_jobs=-1, random_state=42, tree_method="hist")
    except Exception: pass
    return a

def build(df):
    key = ["operator", "ts"]; u = df.drop_duplicates(key)
    b = u[key + ["day", "zone", "lat", "lon", "rsrp", "snr", "speed", "cell_changed", "pollution"]].reset_index(drop=True)
    for c in ("speed", "cell_changed", "pollution"): b[c] = pd.to_numeric(b[c], errors="coerce")
    def sh(sec, suffix):
        s = u[key + ["rsrp", "snr"]].copy(); s["ts"] = s.ts + pd.Timedelta(seconds=sec)
        return s.rename(columns={"rsrp": "rsrp" + suffix, "snr": "snr" + suffix})
    for k in range(1, 6): b = b.merge(sh(k, f"_lag{k}"), on=key, how="left")
    for h in sorted(set(HORIZONS) | {RISK_H}): b = b.merge(sh(-h, f"_t{h}"), on=key, how="left")
    r = ["rsrp"] + [f"rsrp_lag{i}" for i in range(1, 6)]; s = ["snr"] + [f"snr_lag{i}" for i in range(1, 6)]
    b["rsrp_mean5"], b["rsrp_std5"], b["snr_mean5"], b["snr_std5"] = b[r].mean(axis=1), b[r].std(axis=1), b[s].mean(axis=1), b[s].std(axis=1)
    b["rsrp_d1"], b["rsrp_d3"], b["snr_d1"] = b.rsrp - b.rsrp_lag1, b.rsrp - b.rsrp_lag3, b.snr - b.snr_lag1
    return b.sort_values("ts").reset_index(drop=True)

def _split(d):
    cut = d.ts.iloc[int(len(d) * 0.85)]
    return d[d.ts < cut - pd.Timedelta(seconds=60)], d[d.ts >= cut]   # embargo de 60 s entre apprentissage et test
def _folds(d, groups):
    g = groups.astype(str); k = min(4, g.nunique())
    return list(GroupKFold(n_splits=k).split(d, groups=g)) if k >= 2 else []
def _fit(model, X, y):
    fe = [c for c in FEATS if X[c].notna().any()]   # écarte les variables entièrement vides
    return model.fit(X[fe], y), fe
def _imp(m, X, y, scoring):
    s = X.sample(min(3000, len(X)), random_state=0); r = permutation_importance(m, s, y.loc[s.index], n_repeats=3, random_state=0, scoring=scoring)
    return [{"variable": X.columns[i], "importance": _m(r.importances_mean[i])} for i in np.argsort(-r.importances_mean)[:8]]
def _unavail(base, n, why): return {**base, "status": "indisponible", "n_rows": int(n), "period": "", "metrics": {"raison": why}, "artifact": None, "selected": False}
def _status(passed): return "validé" if passed == 3 else "partiel" if passed >= 1 else "ne bat pas la baseline"
LIM = ["Mesures de Drive Test sur peu de jours et un seul périmètre : les performances ne se généralisent pas à d'autres zones ou périodes sans nouvelle validation.",
       "Aucune variable d'identité d'opérateur ni de position n'est utilisée, pour limiter les biais et fuites géographiques."]

def _reg(b, label, cur, h, A):
    tgt = f"{cur}_t{h}"; base = {"target": label, "kind": "regression", "horizon": f"T+{h} s", "horizon_s": h, "algo": "-"}
    d = b.dropna(subset=[cur, tgt]).reset_index(drop=True); d["y"] = d[tgt] - d[cur]
    if len(d) < 2000 or d.day.nunique() < 3: return _unavail(base, len(d), "Données insuffisantes : au moins 2 000 paires temporelles sur 3 jours sont nécessaires.")
    tr, te = _split(d); yt, pb = te[tgt], te[cur]; comp, best = [], None
    for name, mk in A.items():
        m, fe = _fit(mk(150), tr, tr.y); pm = pb + m.predict(te[fe]); r = _rmse(yt, pm)
        comp.append({"algo": name, "rmse": _m(r), "mae": _m(mean_absolute_error(yt, pm)), "r2": _m(r2_score(yt, pm))})
        if best is None or r < best[0]: best = (r, name, m, fe, pm)
    r_best, name, m, fe, pm = best; mk = A[name]
    bm = ((yt - pb) ** 2 - (yt - pm) ** 2).groupby(te.ts.dt.floor("60s")).mean(); mean = bm.mean(); se = bm.std(ddof=1) / np.sqrt(len(bm)) if len(bm) >= 5 else np.nan
    lo, hi = mean - 1.96 * se, mean + 1.96 * se; q10, q90 = np.quantile((yt - pm).values, [.1, .9])
    def cv(groups):
        rm, rb = [], []
        for a, c in _folds(d, groups):
            mm, f2 = _fit(mk(100), d.iloc[a], d.iloc[a].y); t = d.iloc[c]; rm.append(_rmse(t[tgt], t[cur] + mm.predict(t[f2]))); rb.append(_rmse(t[tgt], t[cur]))
        return {"modele_rmse": _m(np.mean(rm)) if rm else None, "baseline_rmse": _m(np.mean(rb)) if rb else None, "plis": len(rm), "meilleur": bool(rm and np.mean(rm) < np.mean(rb)), "executee": True}
    beats = bool(lo > 0)
    cj, cg = (cv(d.day), cv(d.lat.round(1).astype(str) + "_" + d.lon.round(1).astype(str))) if beats else ({"executee": False, "meilleur": False}, {"executee": False, "meilleur": False})
    passed = int(beats) + int(cj["meilleur"]) + int(cg["meilleur"])
    mt = {"test": {"modele": {"rmse": _m(r_best), "mae": _m(mean_absolute_error(yt, pm)), "r2": _m(r2_score(yt, pm))}, "baseline": {"rmse": _m(_rmse(yt, pb)), "mae": _m(mean_absolute_error(yt, pb)), "r2": _m(r2_score(yt, pb))},
                   "gain_rmse_pct": _m((1 - r_best / _rmse(yt, pb)) * 100), "gain_mse_ic95": [_m(lo), _m(hi)], "n_test": int(len(te)), "debut_test": str(te.ts.min()), "fin_test": str(te.ts.max()), "operateurs_test": sorted(te.operator.unique())},
          "comparaison_algos": comp, "algo_retenu": name, "intervalle_80": [_m(q10), _m(q90)], "cv_jours": cj, "cv_geo": cg, "importance": _imp(m, te[fe], te.y, "neg_root_mean_squared_error"), "n_train": int(len(tr)), "criteres_valides": passed,
          "criteres": "Validé si le modèle bat la baseline (valeur actuelle) sur les 3 critères : test final (IC 95 % du gain > 0), validation par jours, validation par blocs géographiques.", "limites": LIM}
    return {**base, "algo": name, "status": _status(passed), "n_rows": int(len(d)), "period": f"{d.ts.min():%Y-%m-%d} au {d.ts.max():%Y-%m-%d}", "metrics": mt, "selected": False,
            "artifact": {"model": m, "feats": fe, "cur": cur, "tgt": tgt, "kind": "regression", "target": label, "horizon_s": h, "algo": name, "q10": float(q10), "q90": float(q90), "debut_test": str(te.ts.min())}}

def _risk(b, th):
    """Classifieur : probabilité de passer sous un seuil « faible » (RSRP ou SNR) dans RISK_H secondes, alors que les deux sont aujourd'hui au-dessus."""
    h = RISK_H; tr_, ts_ = th["rsrp"][2], th["snr"][2]; fr, fs = f"rsrp_t{h}", f"snr_t{h}"
    base = {"target": "Risque de chute", "kind": "classification", "algo": "HistGradientBoosting", "horizon": f"T+{h} s", "horizon_s": h}
    d = b[((b.rsrp >= tr_) & ~(b.snr < ts_)) & (b[fr].notna() | b[fs].notna())].reset_index(drop=True); d["y"] = ((d[fr] < tr_) | (d[fs] < ts_)).astype(int)
    if len(d) < 2000 or d.y.sum() < 50 or d.y.sum() > len(d) - 50: return _unavail(base, len(d), "Événements insuffisants : au moins 50 passages sous un seuil « faible » et 2 000 mesures sont nécessaires.")
    tr, te = _split(d); mk = lambda it: HGC(max_iter=it, learning_rate=0.08, max_leaf_nodes=15, l2_regularization=1.0, random_state=42)
    m, fe = _fit(mk(150), tr, tr.y); p = m.predict_proba(te[fe])[:, 1]; margin = lambda x: np.fmin(x.rsrp.values - tr_, x.snr.values - ts_); bs = -margin(te); y = te.y.values
    if y.sum() < 5 or y.sum() == len(y): return _unavail(base, len(d), "Période de test sans assez d'événements pour évaluer.")
    k = max(1, int(.05 * len(te))); pk = lambda s: float(y[np.argsort(-s)[:k]].mean()); rk = lambda s: float(y[np.argsort(-s)[:k]].sum() / y.sum())
    def cv(groups):
        a_m, a_b = [], []
        for a, c in _folds(d, groups):
            t = d.iloc[c]
            if t.y.nunique() < 2 or d.iloc[a].y.nunique() < 2: continue
            mm, f2 = _fit(mk(100), d.iloc[a], d.iloc[a].y); a_m.append(roc_auc_score(t.y, mm.predict_proba(t[f2])[:, 1])); a_b.append(roc_auc_score(t.y, -margin(t)))
        return {"modele_auc": _m(np.mean(a_m)) if a_m else None, "baseline_auc": _m(np.mean(a_b)) if a_b else None, "plis": len(a_m), "meilleur": bool(a_m and np.mean(a_m) > np.mean(a_b))}
    cj, cg = cv(d.day), cv(d.lat.round(1).astype(str) + "_" + d.lon.round(1).astype(str)); apm, apb = average_precision_score(y, p), average_precision_score(y, bs)
    passed = int(apm > apb) + int(cj["meilleur"]) + int(cg["meilleur"])
    mt = {"test": {"evenement": f"RSRP sous {tr_} dBm ou SNR sous {ts_} dB dans {h} s, alors que les deux sont aujourd'hui au-dessus", "taux_evenement": _m(y.mean()), "n_test": int(len(te)), "debut_test": str(te.ts.min()), "fin_test": str(te.ts.max()), "operateurs_test": sorted(te.operator.unique()),
                   "modele": {"auc": _m(roc_auc_score(y, p)), "precision_moyenne": _m(apm), "precision_top5": _m(pk(p)), "rappel_top5": _m(rk(p))}, "baseline": {"auc": _m(roc_auc_score(y, bs)), "precision_moyenne": _m(apb), "precision_top5": _m(pk(bs)), "rappel_top5": _m(rk(bs))}},
          "cv_jours": cj, "cv_geo": cg, "importance": _imp(m, te[fe], te.y, "roc_auc"), "n_train": int(len(tr)), "criteres_valides": passed,
          "criteres": "Validé si le classifieur bat la baseline (marge actuelle au seuil le plus proche) sur les 3 critères : précision moyenne au test final, AUC par jours, AUC par blocs géographiques.", "limites": LIM}
    return {**base, "status": _status(passed), "n_rows": int(len(d)), "period": f"{d.ts.min():%Y-%m-%d} au {d.ts.max():%Y-%m-%d}", "metrics": mt, "selected": passed >= 1,
            "artifact": {"model": m, "feats": fe, "kind": "classification", "thr": tr_, "thr_snr": ts_, "target": "Risque de chute", "horizon_s": h, "algo": "HistGradientBoosting", "debut_test": str(te.ts.min())}}

def _select(results):
    for label in ("RSRP", "SNR"):
        c = [r for r in results if r["target"] == label and r.get("artifact") is not None]
        if not c: continue
        gain = lambda r: r["metrics"]["test"]["gain_rmse_pct"] or -1e9
        ok = [r for r in c if r["horizon_s"] <= MAX_ACTIVE_H] or c; v = [r for r in ok if r["status"] == "validé"]; p = [r for r in ok if r["status"] == "partiel"]
        sel = max(v, key=lambda r: r["horizon_s"]) if v else max(p, key=gain) if p else max(ok, key=gain)   # sans modèle validé : le meilleur, signalé comme tel
        sel["selected"] = True

def train(df, th, progress=None):
    A = algos(); steps = len(HORIZONS) * 2 + 1; i = 0; out = []
    def tick(msg):
        nonlocal i; i += 1
        if progress: progress(i, steps, msg)
    if progress: progress(0, steps, "Préparation des variables")
    b = build(df)
    for label, cur in (("RSRP", "rsrp"), ("SNR", "snr")):
        for h in HORIZONS: out.append(_reg(b, label, cur, h, A)); tick(f"{label} à T+{h} s")
    out.append(_risk(b, th)); tick("Risque de chute"); _select(out); return out

# ---------- inférence ----------
def load_artifact(path):
    a = joblib.load(path); m = a["model"]
    for params in ({"n_jobs": 1}, {k: 1 for k in m.get_params() if k.endswith("__n_jobs")}):
        try: m.set_params(**params); break
        except Exception: pass
    return a
def _f(x): return float("nan") if x is None else float(x)
def stream_features(buf, ts, row):
    """Mêmes variables que build(), calculées seconde par seconde à partir d'un tampon glissant (rejeu temps réel)."""
    nan = float("nan"); v = {"rsrp": _f(row.get("rsrp")), "snr": _f(row.get("snr"))}
    for k in range(1, 6):
        r, s = buf.get(ts - timedelta(seconds=k), (nan, nan)); v[f"rsrp_lag{k}"], v[f"snr_lag{k}"] = r, s
    def stat(p):
        ys = [x for x in [v[p]] + [v[f"{p}_lag{i}"] for i in range(1, 6)] if x == x]; mean = sum(ys) / len(ys) if ys else nan
        return mean, ((sum((y - mean) ** 2 for y in ys) / (len(ys) - 1)) ** .5 if len(ys) > 1 else nan)
    v["rsrp_mean5"], v["rsrp_std5"] = stat("rsrp"); v["snr_mean5"], v["snr_std5"] = stat("snr")
    v["rsrp_d1"], v["rsrp_d3"], v["snr_d1"] = v["rsrp"] - v["rsrp_lag1"], v["rsrp"] - v["rsrp_lag3"], v["snr"] - v["snr_lag1"]
    v["speed"], v["cell_changed"], v["pollution"] = _f(row.get("speed")), _f(row.get("cell_changed")), _f(row.get("pollution"))
    return v
def _X(art, feats): return pd.DataFrame([[feats[c] for c in art["feats"]]], columns=art["feats"])
def predict_delta(art, feats): return float(art["model"].predict(_X(art, feats))[0])
def predict_proba(art, feats): return float(art["model"].predict_proba(_X(art, feats))[0, 1])

def backtest(df, path, operator, day):
    a = joblib.load(path); b = build(df); b = b[(b.operator == operator) & (b.day == day)]
    if a["kind"] == "regression":
        d = b.dropna(subset=[a["cur"], a["tgt"]])
        if d.empty: return None
        d = d.iloc[::max(1, len(d) // 800)]; pm = d[a["cur"]] + a["model"].predict(d[a["feats"]])
        return {"kind": "regression", "horizon_s": a["horizon_s"], "intervalle": [a["q10"], a["q90"]], "serie": [{"ts": t.strftime("%H:%M:%S"), "reel": _m(r), "modele": _m(p), "baseline": _m(c)} for t, r, p, c in zip(d.ts, d[a["tgt"]], pm, d[a["cur"]])]}
    h = a["horizon_s"]; fr, fs = f"rsrp_t{h}", f"snr_t{h}"; d = b[((b.rsrp >= a["thr"]) & ~(b.snr < a["thr_snr"])) & (b[fr].notna() | b[fs].notna())]
    if d.empty: return None
    d = d.iloc[::max(1, len(d) // 800)]; pr = a["model"].predict_proba(d[a["feats"]])[:, 1]; ev = ((d[fr] < a["thr"]) | (d[fs] < a["thr_snr"])).astype(int)
    return {"kind": "classification", "seuil": a["thr"], "seuil_snr": a["thr_snr"], "horizon_s": h, "serie": [{"ts": t.strftime("%H:%M:%S"), "proba": _m(p), "evenement": int(e), "rsrp": _m(r)} for t, p, e, r in zip(d.ts, pr, ev, d.rsrp)]}
