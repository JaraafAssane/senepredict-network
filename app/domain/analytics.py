"""Moteur d'analyse : diagnostic radio, priorités, anomalies, comparaisons appariées, évolution, qualité des données.
Règles explicites et documentées ; tout est calculé sur les mesures importées. Les sorties sont des hypothèses, pas des pannes confirmées."""
import json
from itertools import combinations
import numpy as np
import pandas as pd

SEUIL_COUV, SEUIL_SNR, SEUIL_PP, SEUIL_HO, MIN_N = 0.35, 0.35, 0.03, 0.08, 30
RULES_TEXT = [
    f"Limite de couverture : au moins {int(SEUIL_COUV*100)} % des mesures sous le seuil « faible » de RSRP.",
    f"Interférences probables : RSRP globalement correct mais au moins {int(SEUIL_SNR*100)} % des mesures sous le seuil « faible » de SNR.",
    f"Mobilité instable : au moins {int(SEUIL_PP*100)} % d'allers-retours rapides entre deux cellules (en 10 s) ou {int(SEUIL_HO*100)} % de mesures avec changement de cellule.",
    f"Un élément n'est évalué qu'à partir de {MIN_N} mesures. Score = 100 x (0,45 gravité + 0,15 profondeur + 0,25 persistance + 0,15 mobilité) x min(1, mesures/100). Gravité = part de mesures sous seuil ; profondeur = écart du RSRP moyen au seuil (sur 20 dB) ; persistance = part des jours mesurés où au moins 30 % des mesures sont sous seuil.",
    "Confiance : élevée si au moins 200 mesures sur 3 jours, moyenne si au moins 50 mesures, faible sinon."]
NOTE_DECISION = "Le diagnostic est une hypothèse déduite de mesures de Drive Test (RSRP, SNR, changements de cellule). Il ne remplace ni une analyse de charge/PRB (absente ici) ni une vérification terrain, et un score élevé n'est pas une panne confirmée."
REC = {"Limite de couverture": "Hypothèse : niveau de signal insuffisant sur cette zone. Pistes à vérifier : portée et orientation des cellules voisines, besoin d'une cellule ou d'un site supplémentaire. À confirmer par une mesure terrain ciblée.",
       "Interférences probables": "Hypothèse : signal correct mais rapport signal/bruit dégradé, ce qui évoque des interférences ou une pollution par des cellules voisines. Pistes : plan de fréquences, inclinaison des antennes, recouvrement entre cellules. À confirmer avec des données de charge (PRB), absentes ici.",
       "Mobilité instable": "Hypothèse : changements de cellule fréquents, avec des allers-retours rapides. Pistes : paramètres de handover (hystérésis, temporisation) entre les cellules concernées. À confirmer.",
       "Qualité satisfaisante": "Aucune action indiquée par les mesures disponibles.",
       "Données insuffisantes": "Trop peu de mesures pour conclure."}

def rows(df): return json.loads(df.to_json(orient="records")) if len(df) else []
def _z(x, d=0): return d if pd.isna(x) else x

def prep(df, th):
    d = df.copy().sort_values(["operator", "ts"]).reset_index(drop=True)
    d["rsrp_bad"] = (d.rsrp < th["rsrp"][2]).astype(float).where(d.rsrp.notna())
    d["snr_bad"] = (d.snr < th["snr"][2]).astype(float).where(d.snr.notna())
    d["cell_changed"] = pd.to_numeric(d.cell_changed, errors="coerce")
    c = d.cell_id; same = (d.operator == d.operator.shift(1)) & (d.operator == d.operator.shift(2))
    dt = (d.ts - d.ts.shift(2)).dt.total_seconds()
    d["pp"] = (same & (c == c.shift(2)) & (c != c.shift(1)) & (dt <= 10) & c.notna()).astype(float)
    return d

def group_metrics(d, keys, th, min_n):
    if d.empty: return pd.DataFrame()
    m = d.groupby(keys).agg(n=("id", "size"), rsrp=("rsrp", "mean"), snr=("snr", "mean"), rsrp_bad=("rsrp_bad", "mean"), snr_bad=("snr_bad", "mean"),
                            ho=("cell_changed", "mean"), pp=("pp", "mean"), pollution=("pollution", "mean"), jours=("day", "nunique"), lat=("lat", "mean"), lon=("lon", "mean")).reset_index()
    m = m[m.n >= min_n].copy()
    if m.empty: return m
    x = d.groupby(keys + ["day"])[["rsrp_bad", "snr_bad"]].mean()
    x["bad"] = ((x.rsrp_bad >= .3) | (x.snr_bad >= .3)).astype(int)
    jd = x.groupby(level=list(range(len(keys))))["bad"].sum().rename("jours_degrades").reset_index()
    return m.merge(jd, on=keys, how="left")

def classify(r, th):
    rb, sb, pp, ho = _z(r.rsrp_bad), _z(r.snr_bad), _z(r.pp), _z(r.ho)
    if rb >= SEUIL_COUV: dg = "Limite de couverture"
    elif sb >= SEUIL_SNR: dg = "Interférences probables"
    elif pp >= SEUIL_PP or ho >= SEUIL_HO: dg = "Mobilité instable"
    else: dg = "Qualité satisfaisante"
    depth = 0 if pd.isna(r.rsrp) else min(1, max(0, (th["rsrp"][2] - r.rsrp) / 20))
    pers = (_z(r.jours_degrades) / r.jours) if r.jours else 0
    score = round(100 * (0.45 * max(rb, sb) + 0.15 * depth + 0.25 * pers + 0.15 * min(1, pp * 10)) * min(1, r.n / 100), 1)
    conf = "Élevée" if r.n >= 200 and r.jours >= 3 else "Moyenne" if r.n >= 50 else "Faible"
    return pd.Series({"diagnostic": dg, "score": score, "confiance": conf})

def decision(df, th, kind):
    if df.empty: return []
    p = prep(df, th)
    if kind == "cell": p = p[p.cell_id.notna()]; keys = ["operator", "cell_id"]
    else: keys = ["operator", "zone"]
    m = group_metrics(p, keys, th, MIN_N)
    if m.empty: return []
    m = pd.concat([m, m.apply(lambda r: classify(r, th), axis=1)], axis=1)
    m["id"] = m[keys[1]]; m["recommandation"] = m.diagnostic.map(REC)
    return rows(m.sort_values("score", ascending=False))

def fiche(df, th, kind, operator, ident):
    p = prep(df, th); col = "cell_id" if kind == "cell" else "zone"
    p = p[(p.operator == operator) & (p[col] == ident)]
    if len(p) < MIN_N: return None
    m = group_metrics(p, ["operator", col], th, 1).iloc[0]; c = classify(m, th)
    pd_ = p.groupby("day").agg(n=("id", "size"), rsrp=("rsrp", "mean"), snr=("snr", "mean"), part_faible=("rsrp_bad", "mean")).reset_index()
    bins = list(range(-140, -30, 10)); cnt, _ = np.histogram(p.rsrp.dropna(), bins=bins)
    oth, ocol = (p[p.cell_id.notna()], "cell_id") if kind == "zone" else (p, "zone")
    o = oth.groupby(ocol).agg(n=("id", "size"), rsrp=("rsrp", "mean"), snr=("snr", "mean")).reset_index().sort_values("n", ascending=False).head(8)
    o["part"] = o.n / len(p)
    ev = [f"{_z(m.rsrp_bad)*100:.0f} % des mesures ont un RSRP sous {th['rsrp'][2]} dBm (moyenne {_z(m.rsrp):.1f} dBm).",
          f"{_z(m.snr_bad)*100:.0f} % des mesures ont un SNR sous {th['snr'][2]} dB (moyenne {_z(m.snr):.1f} dB).",
          f"Dégradation observée sur {int(_z(m.jours_degrades))} jour(s) sur {int(m.jours)} mesuré(s) ; {int(m.n)} mesures au total."]
    if _z(m.pp) > 0: ev.append(f"{m.pp*100:.1f} % d'allers-retours rapides entre cellules ; {_z(m.ho)*100:.1f} % de mesures avec changement de cellule.")
    if not pd.isna(m.pollution): ev.append(f"Pollution de voisinage moyenne : {m.pollution:.2f}.")
    tend = None
    if len(pd_) >= 2: tend = float(pd_.rsrp.iloc[-1] - pd_.rsrp.iloc[0]); ev.append(f"RSRP moyen entre le premier et le dernier jour mesuré : {tend:+.1f} dB (jours différents, trajets pouvant différer).")
    n_ep = None
    if kind == "zone":
        e = _episodes(prep(df, th), th); n_ep = int(((e.operator == operator) & (e.zone == ident)).sum()) if len(e) else 0
    return {"kind": kind, "operator": operator, "id": ident, "diagnostic": c.diagnostic, "score": c.score, "confiance": c.confiance, "n": int(m.n), "lat": float(m.lat), "lon": float(m.lon),
            "preuves": ev, "recommandation": REC[c.diagnostic], "par_jour": rows(pd_), "histogramme": [{"classe": f"{bins[i]} à {bins[i+1]}", "n": int(cnt[i])} for i in range(len(cnt))],
            "associes": rows(o), "associes_label": "Cellules servantes" if kind == "zone" else "Zones desservies", "episodes_anomalies": n_ep, "tendance_rsrp": tend, "regles": RULES_TEXT, "note": NOTE_DECISION}

def _episodes(p, th):
    gz = p.groupby(["operator", "zone"]); nz = gz["id"].transform("size")
    for col, thr in (("rsrp", th["rsrp"][2]), ("snr", th["snr"][2])):
        med = gz[col].transform("median")
        mad = (p[col] - med).abs().groupby([p.operator, p.zone]).transform("median").replace(0, np.nan).fillna(1.0)
        p["z_" + col] = 0.6745 * (p[col] - med) / mad; p["med_" + col] = med
        p["f_" + col] = (p["z_" + col] <= -3.5) & (p[col] < thr) & (nz >= 20)
    prev = p.groupby("operator")["rsrp"].shift(1); gap = (p.ts - p.groupby("operator")["ts"].shift(1)).dt.total_seconds()
    p["f_drop"] = ((p.rsrp - prev) <= -15) & (gap <= 2) & (p.rsrp < th["rsrp"][1])
    a = p[p.f_rsrp | p.f_snr | p.f_drop].copy()
    if a.empty: return pd.DataFrame()
    a["ep"] = ((a.operator != a.operator.shift()) | ((a.ts - a.ts.shift()).dt.total_seconds() > 10)).cumsum()
    e = a.groupby("ep").agg(operator=("operator", "first"), debut=("ts", "min"), fin=("ts", "max"), points=("id", "size"), rsrp_min=("rsrp", "min"), snr_min=("snr", "min"), lat=("lat", "mean"), lon=("lon", "mean"),
                            zone=("zone", "first"), z_rsrp=("z_rsrp", "min"), z_snr=("z_snr", "min"), med_rsrp=("med_rsrp", "first"), med_snr=("med_snr", "first"), f_r=("f_rsrp", "max"), f_s=("f_snr", "max"), f_d=("f_drop", "max")).reset_index(drop=True)
    e["gravite"] = np.nanmax(np.vstack([-e.z_rsrp.fillna(0).values, -e.z_snr.fillna(0).values]), axis=0).round(1)
    e["duree_s"] = ((e.fin - e.debut).dt.total_seconds() + 1).astype(int)
    def typ(r): return ", ".join(t for t, f in (("RSRP anormalement bas", r.f_r), ("SNR anormalement bas", r.f_s), ("chute brutale (15 dB ou plus en 1-2 s)", r.f_d)) if f)
    def expl(r):
        t = []
        if r.f_r or r.f_d: t.append(f"RSRP minimal {r.rsrp_min:.0f} dBm pour une médiane de maille de {r.med_rsrp:.0f} dBm (écart robuste {r.z_rsrp:.1f})")
        if r.f_s: t.append(f"SNR minimal {r.snr_min:.0f} dB pour une médiane de {r.med_snr:.0f} dB (écart robuste {r.z_snr:.1f})")
        return " ; ".join(t)
    e["types"] = e.apply(typ, axis=1); e["explication"] = e.apply(expl, axis=1)
    e["debut"] = e.debut.dt.strftime("%Y-%m-%d %H:%M:%S"); e["fin"] = e.fin.dt.strftime("%Y-%m-%d %H:%M:%S")
    return e.drop(columns=["f_r", "f_s", "f_d"]).sort_values("gravite", ascending=False).reset_index(drop=True)

def anomalies(df, th):
    note = "Anomalie statistique (écart marqué par rapport à la médiane de la maille et sous le seuil « faible », ou chute brutale) : ce n'est pas une panne réseau confirmée."
    if df.empty: return {"episodes": [], "zones": [], "totaux": {"episodes": 0}, "note": note}
    p = prep(df, th); e = _episodes(p, th)
    if e.empty: return {"episodes": [], "zones": [], "totaux": {"episodes": 0}, "note": note}
    obs = p.groupby(["operator", "zone"]).size().rename("obs"); c = e.groupby(["operator", "zone"]).agg(episodes=("gravite", "size"), lat=("lat", "mean"), lon=("lon", "mean")).join(obs)
    c = c[c.obs >= 50].copy(); c["pour_1000"] = (c.episodes / c.obs * 1000).round(1)
    return {"episodes": rows(e.head(150)), "zones": rows(c.sort_values("pour_1000", ascending=False).head(10).reset_index()), "totaux": {"episodes": int(len(e)), "operateurs": int(e.operator.nunique())}, "note": note}

KP = ("rsrp", "snr", "dl", "ul"); UNITE = {"rsrp": "dB", "snr": "dB", "dl": "Mbps", "ul": "Mbps"}; NOM = {"rsrp": "RSRP", "snr": "SNR", "dl": "Download", "ul": "Upload"}
def paired(df, th=None):
    note = "Comparaison sur mesures simultanées (même horodatage). Intervalle de confiance à 95 % calculé par blocs d'une minute pour tenir compte de l'autocorrélation. Mesures de Drive Test : périmètre et période limités, pas un classement national. Appareil et trajet supposés identiques d'après les noms de dossiers : à confirmer."
    if df.empty: return {"paires": [], "non_appariables": [], "note": note}
    ops = sorted(df.operator.unique()); out, non = [], []
    for a, b in combinations(ops, 2):
        sa = df[df.operator == a].drop_duplicates("ts").set_index("ts")[list(KP)]; sb = df[df.operator == b].drop_duplicates("ts").set_index("ts")[list(KP)]
        j = sa.join(sb, lsuffix="_a", rsuffix="_b", how="inner")
        if len(j) < 200: non.append({"a": a, "b": b, "raison": "Aucune mesure simultanée (ou moins de 200) : ces opérateurs ont été mesurés à des dates différentes, ils ne peuvent pas être comparés directement."}); continue
        for k in KP:
            x = (j[k + "_a"] - j[k + "_b"]).dropna()
            if len(x) < 200: continue
            bm = x.groupby(x.index.floor("60s")).mean(); mean = float(x.mean()); se = float(bm.std(ddof=1) / np.sqrt(len(bm))) if len(bm) >= 5 else None
            lo, hi = (mean - 1.96 * se, mean + 1.96 * se) if se is not None else (None, None); sig = None if se is None else bool(lo > 0 or hi < 0)
            lect = "écart non significatif" if sig is False else (f"{a if mean > 0 else b} supérieur de {abs(mean):.1f} {UNITE[k]} en moyenne" if sig else "intervalle non calculable")
            out.append({"a": a, "b": b, "indicateur": NOM[k], "unite": UNITE[k], "n_paires": int(len(x)), "jours": int(x.index.normalize().nunique()), "periode": f"{x.index.min():%Y-%m-%d} au {x.index.max():%Y-%m-%d}",
                        "ecart_moyen": round(mean, 2), "ic_bas": None if lo is None else round(lo, 2), "ic_haut": None if hi is None else round(hi, 2), "part_a_meilleur": round(float((x > 0).mean()), 3), "significatif": sig, "lecture": lect})
    return {"paires": out, "non_appariables": non, "note": note}

def evolution(df, operator=None, a=None, b=None):
    if df.empty: return {"erreur": "Aucune donnée."}
    if not operator: operator = df.groupby("operator").day.nunique().idxmax()
    d = df[df.operator == operator]; days = sorted(d.day.unique())
    if len(days) < 2: return {"erreur": "Il faut au moins deux jours de mesure pour cet opérateur.", "operateur": operator}
    if not a or not b:
        g = [(pd.Timestamp(days[i + 1]) - pd.Timestamp(days[i])).days for i in range(len(days) - 1)]; i = int(np.argmax(g)); a, b = (days[0], days[i]), (days[i + 1], days[-1])
    ag = lambda x: x.groupby("zone").agg(n=("id", "size"), rsrp=("rsrp", "mean"), snr=("snr", "mean"), lat=("lat", "mean"), lon=("lon", "mean"))
    j = ag(d[(d.day >= a[0]) & (d.day <= a[1])]).join(ag(d[(d.day >= b[0]) & (d.day <= b[1])]), lsuffix="_a", rsuffix="_b", how="inner"); j = j[(j.n_a >= 15) & (j.n_b >= 15)]
    base = {"operateur": operator, "periode_a": list(a), "periode_b": list(b), "note": "Écart observé entre deux périodes de mesure, pas un effet causal : trajets, horaires et conditions peuvent différer. Les zones sont pesées à égalité."}
    if j.empty: return {**base, "erreur": "Aucune zone mesurée dans les deux périodes avec au moins 15 observations."}
    res = {}
    for k in ("rsrp", "snr"):
        x = (j[k + "_b"] - j[k + "_a"]).dropna(); kz = len(x); mean = float(x.mean()); se = float(x.std(ddof=1) / np.sqrt(kz)) if kz >= 5 else None
        res[k] = {"ecart_moyen": round(mean, 2), "ic_bas": None if se is None else round(mean - 1.96 * se, 2), "ic_haut": None if se is None else round(mean + 1.96 * se, 2), "part_zones_ameliorees": round(float((x > 0).mean()), 3), "zones": kz}
    j["delta_rsrp"] = (j.rsrp_b - j.rsrp_a).round(1); j["lat"] = j.lat_a; j["lon"] = j.lon_a; t = j.reset_index()[["zone", "n_a", "n_b", "rsrp_a", "rsrp_b", "delta_rsrp", "lat", "lon"]].round(1)
    return {**base, "resultats": res, "ameliorees": rows(t.sort_values("delta_rsrp", ascending=False).head(8)), "degradees": rows(t.sort_values("delta_rsrp").head(8))}

MATURITE = [("Mesures de Drive Test (RSRP, SNR, cellule, GPS)", "Disponible", "Base actuelle de toutes les analyses."),
            ("Mesures simultanées multi-opérateurs", "Partiel", "Orange avec Free (nov.) et avec Yas (janv.) : comparaisons appariées possibles, mais pas Free contre Yas."),
            ("Débit descendant et montant", "Partiel", "Renseigné pour un seul opérateur ; majorité de valeurs nulles : aucune prédiction de débit fiable."),
            ("Charge des cellules (PRB)", "Absent", "Permettrait de confirmer ou d'écarter les hypothèses d'interférence et de congestion."),
            ("Données crowdsourcées", "Absent", "Étendraient la couverture géographique et temporelle au-delà des trajets de Drive Test."),
            ("Flux opérateur (OSS/KPI de cellules, alarmes)", "Absent", "Nécessitent un partenariat : la plateforme est structurée pour les accueillir, sans simuler de connexion."),
            ("Supervision temps réel", "Absent", "Hors périmètre actuel : les données sont importées par lots."),
            ("Couverture nationale", "Absent", "Les mesures couvrent Dakar-Thiès uniquement.")]
def quality(df):
    if df.empty: return {}
    comp = {k: round(float(df[k].notna().mean()), 3) for k in ("rsrp", "snr", "dl", "ul", "cell_id", "pollution")}
    po = []
    for op, g in df.sort_values("ts").groupby("operator"):
        gp = g.ts.diff().dt.total_seconds().dropna()
        po.append({"operateur": op, "n": int(len(g)), "jours": int(g.day.nunique()), "ecarts_sup_10s": round(float((gp > 10).mean()), 3) if len(gp) else None, "debit_renseigne": round(float(g.dl.notna().mean()), 3)})
    tech = (df.tech.value_counts(normalize=True).round(3).to_dict() if df.tech.notna().any() else {})
    simult = float((df.groupby("ts").operator.nunique() >= 2).mean())
    return {"observations": int(len(df)), "jours_mesure": int(df.day.nunique()), "jours_calendaires": int((pd.Timestamp(df.day.max()) - pd.Timestamp(df.day.min())).days + 1), "completude": comp, "par_operateur": po, "technologies": tech,
            "part_horodatages_simultanes": round(simult, 3), "maturite": [{"element": e, "etat": s, "detail": d} for e, s, d in MATURITE]}

def insights(df, th, zones, anom, pr, models):
    out = []
    if zones:
        bad = [z for z in zones if z["diagnostic"] != "Qualité satisfaisante" and z["confiance"] != "Faible"]; t = zones[0]
        out.append({"niveau": "info", "texte": f"{len(bad)} zone(s) présentent un diagnostic de dégradation. Priorité n°1 : maille {t['zone']} ({t['operator']}), {t['diagnostic'].lower()}, score {t['score']}."})
    if anom["totaux"]["episodes"]: out.append({"niveau": "info", "texte": f"{anom['totaux']['episodes']} épisode(s) d'anomalie statistique détecté(s) : à vérifier, ce ne sont pas des pannes confirmées."})
    for n in pr["non_appariables"]: out.append({"niveau": "alerte", "texte": f"{n['a']} et {n['b']} n'ont aucune mesure simultanée : leur comparaison directe n'est pas valide."})
    for m in models: out.append({"niveau": "alerte" if m["status"] != "validé" else "ok", "texte": f"Modèle {m['target']} (v{m['version']}) : statut « {m['status']} » par rapport à sa baseline."})
    if not models: out.append({"niveau": "alerte", "texte": "Aucun modèle entraîné : ouvrez « Modèles et risque » pour en entraîner et voir s'ils battent la baseline."})
    q = quality(df); out.append({"niveau": "info", "texte": f"Les données couvrent {q['jours_mesure']} jour(s) de mesure sur {q['jours_calendaires']} jours calendaires : les conclusions restent limitées à ce périmètre."})
    return out
