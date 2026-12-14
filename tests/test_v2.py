"""Tests v0.2 sur un jeu SYNTHÉTIQUE généré ici (jamais présenté comme réel)."""
import io, json, os, tempfile, time
d = tempfile.mkdtemp()
for k, v in dict(SENEPREDICT_DB=f"{d}/t.db", SENEPREDICT_UPLOADS=f"{d}/up", SENEPREDICT_ADMIN_PASSWORD="Admin-pass-123").items(): os.environ.setdefault(k, v)
import numpy as np, pandas as pd
from fastapi.testclient import TestClient
from app.main import app

def synth():
    rng = np.random.default_rng(0); rows = []
    for day in range(1, 6):
        for t in range(700):
            zi = (t // 50) % 4; br, bs = [-75, -110, -85, -75][zi], [18, 5, -2, 18][zi]
            lat, lon = 14.70 + 0.01 * zi + rng.normal(0, .0008), -17.40 + rng.normal(0, .0008); ts = pd.Timestamp(f"2025-01-0{day} 10:00:00") + pd.Timedelta(seconds=t)
            ra, sa = br + rng.normal(0, 3), bs + rng.normal(0, 1.5)
            if day == 1 and 405 <= t <= 408: ra = -125.0   # chute injectée dans une zone saine
            rows += [("Alpha", ts, lon, lat, ra, sa, zi + 1, 0), ("Beta", ts, lon, lat, ra - 5 + rng.normal(0, 1), sa + rng.normal(0, 1), zi + 11, 0)]
    rows += [("Gamma", pd.Timestamp("2025-01-09 10:00:00") + pd.Timedelta(seconds=t), -17.4, 14.70, -90.0, 5.0, 31, 0) for t in range(200)]
    return pd.DataFrame(rows, columns=["Operatorname", "Timestamp", "Longitude", "Latitude", "Level", "SNR", "CellID", "Cell_Changed"])

import pytest
adm, ana = TestClient(app), TestClient(app)
CSV = synth().to_csv(index=False).encode()
@pytest.fixture(scope="module", autouse=True)
def comptes():
    adm.post("/api/login", json={"username": "admin", "password": "Admin-pass-123"})
    adm.post("/api/users", json={"username": "aminata", "password": "motdepasse1", "role": "analyste"}); ana.post("/api/login", json={"username": "aminata", "password": "motdepasse1"})
def zones(op="Alpha", kind="zone"): return {r["id"].split(",")[0]: r for r in adm.get(f"/api/decision?kind={kind}&operator={op}").json()["lignes"]}

def test_import_synthetique():
    pv = adm.post("/api/import/preview", files={"file": ("synthetic.csv", CSV)}).json()
    assert pv["propose"]["cell"] == "CellID" and pv["propose"]["cell_changed"] == "Cell_Changed"
    r = adm.post("/api/import", files={"file": ("synthetic.csv", CSV)}, data={"mapping": json.dumps(pv["propose"])}); assert r.status_code == 200 and r.json()["lignes_importees"] == 7200
def test_diagnostics_par_zone():
    z = zones(); assert set(z) >= {"14.7", "14.71", "14.72", "14.73"}
    assert z["14.71"]["diagnostic"] == "Limite de couverture" and z["14.72"]["diagnostic"] == "Interférences probables" and z["14.7"]["diagnostic"] == "Qualité satisfaisante"
    assert z["14.71"]["score"] > z["14.72"]["score"] > z["14.7"]["score"] and z["14.71"]["confiance"] == "Élevée"
def test_priorites_par_cellule(): assert len(zones(kind="cell")) >= 4
def test_fiche_et_inconnu():
    r = adm.get("/api/decision/fiche?kind=zone&operator=Alpha&id=" + [x for x in zones()["14.71"]["id"].split("\n")][0]).json()
    assert r["diagnostic"] == "Limite de couverture" and r["preuves"] and r["recommandation"].startswith("Hypothèse") and len(r["histogramme"]) == 10
    assert adm.get("/api/decision/fiche?kind=zone&operator=Alpha&id=0,0").status_code == 404 and adm.get("/api/decision?kind=x").status_code == 400
def test_anomalie_injectee():
    a = adm.get("/api/anomalies?operator=Alpha").json(); ep = [e for e in a["episodes"] if e["debut"].startswith("2025-01-01 10:06:4")]
    assert ep and ep[0]["explication"] and "pas une panne" in a["note"]
def test_comparaison_appariee():
    p = adm.get("/api/compare/paired").json(); x = [e for e in p["paires"] if e["a"] == "Alpha" and e["b"] == "Beta" and e["indicateur"] == "RSRP"][0]
    assert 4.5 < x["ecart_moyen"] < 5.5 and x["significatif"] is True and x["n_paires"] == 3500
    assert all("Gamma" not in (e["a"], e["b"]) for e in p["paires"]) and {n["b"] for n in p["non_appariables"]} >= {"Gamma"}
def test_evolution():
    r = adm.get("/api/compare/evolution?operator=Alpha").json(); assert "resultats" in r and abs(r["resultats"]["rsrp"]["ecart_moyen"]) < 2
    assert "erreur" in adm.get("/api/compare/evolution?operator=Gamma").json()
def test_qualite_et_maturite():
    q = adm.get("/api/quality").json(); assert any(m["etat"] == "Absent" and "PRB" in m["element"] for m in q["maturite"]) and q["completude"]["cell_id"] > 0
def _train_and_wait():
    from app.domain import ml
    ml.HORIZONS = (3, 5)   # test rapide
    assert adm.post("/api/models/train").status_code == 202
    for _ in range(240):
        st = adm.get("/api/models/train/status").json()
        if st["etat"] in ("termine", "erreur"): return st
        time.sleep(0.5)
    raise AssertionError("entraînement trop long")
def test_entrainement_reserve_admin(): assert ana.post("/api/models/train").status_code == 403
def test_entrainement_et_statuts():
    st = _train_and_wait(); assert st["etat"] == "termine", st
    rows = adm.get("/api/models/trained").json()["modeles"]; assert {"RSRP", "SNR", "Risque de chute"} <= {x["target"] for x in rows}
    assert all(x["status"] in ("validé", "partiel", "ne bat pas la baseline", "indisponible") for x in rows)
    act = {x["target"]: x for x in rows if x["actif"]}; assert "RSRP" in act and "SNR" in act and act["RSRP"]["horizon_s"] in (3, 5)
    t = act["RSRP"]["metrics"]["test"]; assert t["baseline"]["rmse"] > 0 and t["modele"]["rmse"] > 0 and len(act["RSRP"]["metrics"]["comparaison_algos"]) >= 2
def test_deuxieme_entrainement_refuse_si_en_cours():
    from app.services import model_service
    model_service._state["etat"] = "en_cours"
    try: assert adm.post("/api/models/train").status_code == 409
    finally: model_service._state["etat"] = "termine"
def test_prevision_statut_et_horizons():
    r = adm.get("/api/forecast/status").json(); assert [c["cible"] for c in r["cibles"]] == ["RSRP", "SNR"] and len(r["cibles"][0]["horizons"]) == 2
    assert r["cibles"][0]["actif"] is not None and r["classes"][0] == "Bonne stabilité" and r["parametres"]["proba_possible"] == 0.25
def test_backtest():
    r = adm.get("/api/predict/backtest?target=RSRP&operator=Alpha&day=2025-01-05"); assert r.status_code == 200 and len(r.json()["serie"]) > 100 and "intervalle" in r.json()
    assert adm.get("/api/predict/backtest?target=Inconnu&operator=Alpha&day=2025-01-05").status_code == 404
def test_zones_a_risque_hors_apprentissage():
    r = adm.get("/api/forecast/zones?operator=Alpha")
    assert r.status_code in (200, 409), r.text
    if r.status_code == 200: j = r.json(); assert all(z["n"] >= 20 for z in j["zones"]) and (not j["zones"] or j["periode_test"][0] >= "2025-01-04")
def test_parametres_de_risque():
    assert ana.put("/api/settings/risk", json={}).status_code == 403
    p = {"proba_possible": 0.6, "proba_importante": 0.5}; assert adm.put("/api/settings/risk", json=p).status_code == 400
    p["proba_possible"] = 0.25; assert adm.put("/api/settings/risk", json=p).status_code == 200
def test_classification_scalaire_et_vectorisee_coherentes():
    from app.domain import risk; th = {"rsrp": [-80, -90, -100], "snr": [13, 5, 0]}; p = {"proba_possible": .25, "proba_importante": .5}
    cas = [(-85, 10, -86, 9, None), (-85, 10, -86, 9, .1), (-85, 10, -86, 9, .3), (-85, 10, -86, 9, .6), (-105, 10, -106, 9, .1), (-85, -1, -86, 9, .9)]
    lv = risk.levels(*[[c[i] for c in cas] for i in range(5)], th, p); assert [risk.classify(*c, th, p)["niveau"] for c in cas] == list(lv) == [0, 0, 1, 2, 3, 3]
def test_choix_de_l_horizon_actif():
    assert ana.post("/api/forecast/activate", json={"target": "RSRP", "horizon_s": 3}).status_code == 403
    assert adm.post("/api/forecast/activate", json={"target": "RSRP", "horizon_s": 99}).status_code == 404
    assert adm.post("/api/forecast/activate", json={"target": "RSRP", "horizon_s": 3}).status_code == 200
    act = [x for x in adm.get("/api/models/trained").json()["modeles"] if x["actif"] and x["target"] == "RSRP"]; assert len(act) == 1 and act[0]["horizon_s"] == 3
def test_rejeu_temps_reel_sse():
    with adm.stream("GET", "/api/stream/live?operator=Alpha&day=2025-01-05&speed=200&limit=60") as r:
        assert r.status_code == 200; ev = [json.loads(l[6:]) for l in r.iter_lines() if l.startswith("data: ") and len(l) > 8]
    assert ev[0]["total"] == 60 and ev[0]["statut_jour"] in ("hors_apprentissage", "mixte", "apprentissage") and len(ev) >= 60
    e = ev[-1]; assert e["rsrp"] is not None and "RSRP" in e["pred"] and e["pred"]["RSRP"]["bas"] < e["pred"]["RSRP"]["valeur"] < e["pred"]["RSRP"]["haut"] and e["risque"]["classe"]
    assert e["live"]["rsrp"]["n"] > 0 and any(x.get("mature") for x in ev)
    assert adm.get("/api/stream/live?operator=Inconnu&day=2025-01-05").status_code == 404 and TestClient(app).get("/api/stream/live?operator=Alpha&day=2025-01-05").status_code == 401
def test_parite_variables_rejeu_et_entrainement():
    from datetime import datetime
    from app.domain import ml; from app.repositories import measures_repo as repo
    df = repo.load_df("Alpha"); b = ml.build(df); rows = repo.day_rows("Alpha", "2025-01-05")[:40]; buf = {}; bb = b[(b.operator == "Alpha") & (b.day == "2025-01-05")].set_index("ts")
    for r in rows:
        ts = datetime.strptime(r["ts"], "%Y-%m-%d %H:%M:%S"); f = ml.stream_features(buf, ts, r); ref = bb.loc[ts]
        for c in ml.FEATS:
            a, x = f[c], ref[c]
            assert (a != a and x != x) or abs(a - x) < 1e-9, (c, a, x)
        buf[ts] = (f["rsrp"], f["snr"])
def test_insights(): assert any(i["niveau"] == "alerte" and "Gamma" in i["texte"] for i in adm.get("/api/insights").json())
def test_rapports_pdf():
    for k in ("operateur", "regulateur", "investisseur"):
        r = ana.get(f"/api/report/{k}"); assert r.status_code == 200 and r.content[:5] == b"%PDF-" and len(r.content) > 5000
    assert ana.get("/api/report/inconnu").status_code == 404 and TestClient(app).get("/api/report/operateur").status_code == 401
def test_exports():
    c = adm.get("/api/export/priorites.csv?kind=zone"); assert c.status_code == 200 and "diagnostic" in c.text.splitlines()[0]
    assert adm.get("/api/export/analyse.xlsx").content[:2] == b"PK"
def test_suppression_import_admin_seulement():
    i = [x for x in adm.get("/api/imports").json() if x["filename"] == "synthetic.csv"][0]["id"]
    assert ana.delete(f"/api/imports/{i}").status_code == 403 and adm.delete(f"/api/imports/{i}").status_code == 200
    assert adm.get("/api/stats?operator=Alpha").json()["total"]["n"] == 0 and adm.delete(f"/api/imports/{i}").status_code == 404
