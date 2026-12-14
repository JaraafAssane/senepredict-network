import os, tempfile
d = tempfile.mkdtemp()
os.environ.update(SENEPREDICT_DB=f"{d}/t.db", SENEPREDICT_UPLOADS=f"{d}/up", SENEPREDICT_ADMIN_PASSWORD="Admin-pass-123")
from fastapi.testclient import TestClient
from app.main import app

CSV = ("Timestamp,Longitude,Latitude,Operatorname,Level,SNR,DL_bitrate\n"
       "2025-01-01 10:00:00,-17.40,14.70,Orange_SN,-80,10,0\n"
       "2025-01-01 10:00:03,-17.40,14.70,Orange_SN,-90,12,50\n"
       "2025-01-01 10:00:03,-17.40,14.70,Orange_SN,-90,12,50\n"   # doublon
       "2025-01-01 10:00:06,-17.41,95.00,Orange_SN,-85,11,\n"      # latitude invalide
       "pas-une-date,-17.4,14.7,Orange_SN,-70,9,\n")               # horodatage invalide
MAP = '{"ts":"Timestamp","lon":"Longitude","lat":"Latitude","operator":"Operatorname","rsrp":"Level","snr":"SNR","dl":"DL_bitrate"}'
def login(c, u, p): return c.post("/api/login", json={"username": u, "password": p})
adm, ana = TestClient(app), TestClient(app)

def test_acces_sans_session(): assert TestClient(app).get("/api/stats").status_code == 401
def test_login_refuse(): assert login(TestClient(app), "admin", "mauvais").status_code == 401
def test_roles_et_permissions():
    assert login(adm, "admin", "Admin-pass-123").status_code == 200
    assert adm.post("/api/users", json={"username": "aminata", "password": "motdepasse1", "role": "analyste"}).status_code == 200
    assert adm.post("/api/users", json={"username": "x", "password": "court", "role": "analyste"}).status_code == 400
    assert adm.post("/api/users", json={"username": "y", "password": "motdepasse1", "role": "root"}).status_code == 400
    assert login(ana, "aminata", "motdepasse1").status_code == 200
    assert ana.get("/api/users").status_code == 403 and ana.get("/api/audit").status_code == 403
def test_mot_de_passe_hache():
    import sqlite3; pw = sqlite3.connect(os.environ["SENEPREDICT_DB"]).execute("select pw from users where username='aminata'").fetchone()[0]
    assert "motdepasse1" not in pw
def test_base_vide():
    assert adm.get("/api/stats").json()["total"]["n"] == 0
def test_format_refuse():
    assert ana.post("/api/import/preview", files={"file": ("x.exe", b"abc")}).status_code == 400
def test_import_validation_et_stats():
    r = ana.post("/api/import", files={"file": ("m.csv", CSV.encode())}, data={"mapping": MAP}); assert r.status_code == 200, r.text
    j = r.json(); assert (j["lignes_lues"], j["horodatage_invalide"], j["coordonnees_invalides"], j["doublons_ignores"], j["lignes_importees"]) == (5, 1, 1, 1, 2)
    t = ana.get("/api/stats").json()["total"]; assert t["n"] == 2 and t["rsrp"] == -85 and t["dl"] == 25 and t["dl_zero"] == 0.5
    assert ana.post("/api/import", files={"file": ("m.csv", CSV.encode())}, data={"mapping": MAP}).status_code == 409
def test_colonnes_obligatoires():
    assert ana.post("/api/import", files={"file": ("n.csv", b"a,b\n1,2\n")}, data={"mapping": '{"ts":null}'}).status_code == 400
def test_filtre_operateur(): assert ana.get("/api/stats?operator=Inconnu").json()["total"]["n"] == 0
def test_injection_kpi_refusee(): assert ana.get("/api/points?kpi=rsrp;drop table users").status_code == 400
def test_points(): assert ana.get("/api/points?kpi=rsrp").json()["total"] == 2
def test_modeles_honnetes():
    m = {x["cible"]: x for x in ana.get("/api/models").json()["modeles"]}
    assert m["Download"]["statut"] == "non fiable" and m["RSRP"]["statut"] == "indisponible"
def test_seuils_admin_seulement():
    assert ana.put("/api/settings", json={}).status_code == 403
    assert adm.put("/api/settings", json={"rsrp": [-70, -80, -90], "snr": [13, 5, 0], "dl": [30, 10, 2], "ul": [10, 3, 1]}).status_code == 200
    assert adm.put("/api/settings", json={"rsrp": [-90, -80, -70]}).status_code == 400
def test_journal(): assert any(a["action"] == "import" for a in adm.get("/api/audit").json())
def test_deconnexion():
    c = TestClient(app); login(c, "admin", "Admin-pass-123"); c.post("/api/logout"); assert c.get("/api/me").status_code == 401
