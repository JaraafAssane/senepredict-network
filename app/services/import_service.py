"""Import de campagnes de mesure : lecture, mapping, validation, écriture. Les données d'origine ne sont jamais modifiées."""
import hashlib, io, json
import pandas as pd
from ..core.config import FIELDS, KPIS, MAX_MB, REQUIRED, UPLOADS
from ..core.db import db, ex, log, now, q
from ..core.errors import AppError

def read_file(raw, name):
    ext = (name or "").lower().rsplit(".", 1)[-1]
    if ext not in ("csv", "xlsx"): raise AppError(400, "Format non pris en charge : utilisez un fichier .csv ou .xlsx.")
    if len(raw) > MAX_MB << 20: raise AppError(413, f"Fichier trop volumineux (maximum {MAX_MB} Mo).")
    try: return (pd.read_csv(io.BytesIO(raw)) if ext == "csv" else pd.read_excel(io.BytesIO(raw))), ext
    except Exception: raise AppError(400, "Fichier illisible : vérifiez le format et l'encodage.")
def preview(raw, filename):
    df, _ = read_file(raw, filename); low = {c.lower(): c for c in df.columns}
    return {"colonnes": list(df.columns), "propose": {f: next((low[a] for a in al if a in low), None) for f, al in FIELDS.items()},
            "apercu": json.loads(df.head(5).to_json(orient="records")), "lignes": len(df)}

def run_import(raw, filename, mapping, username):
    df, ext = read_file(raw, filename); m = json.loads(mapping)
    sha = hashlib.sha256(raw).hexdigest()
    if q("select 1 from imports where sha=?", (sha,)): raise AppError(409, "Ce fichier a déjà été importé.")
    miss = [f for f in REQUIRED if m.get(f) not in df.columns]
    if miss: raise AppError(400, "Colonnes obligatoires non associées : " + ", ".join(miss))
    d = pd.DataFrame({f: df[m[f]] for f in FIELDS if m.get(f) in df.columns}).reindex(columns=list(FIELDS))
    (UPLOADS / f"{sha}.{ext}").write_bytes(raw)  # original conservé tel quel
    rep = {"lignes_lues": len(d)}
    d["ts"] = pd.to_datetime(d["ts"], errors="coerce")
    for c in ("lon", "lat", "cell_changed", "pollution", "speed") + KPIS: d[c] = pd.to_numeric(d[c], errors="coerce")
    bad_ts = d.ts.isna(); geo = d.lat.between(-90, 90) & d.lon.between(-180, 180) & ~((d.lat == 0) & (d.lon == 0))
    rep["horodatage_invalide"] = int(bad_ts.sum()); rep["coordonnees_invalides"] = int((~geo & ~bad_ts).sum())
    d = d[~bad_ts & geo].copy()
    dup = d.duplicated(["ts", "lon", "lat", "operator"]); rep["doublons_ignores"] = int(dup.sum()); d = d[~dup].copy()
    rep["valeurs_manquantes"] = {c: int(d[c].isna().sum()) for c in KPIS}; rep["lignes_importees"] = len(d)
    rep["note"] = "Aucune valeur n'est modifiée : les lignes invalides ou en doublon sont écartées et comptées ici ; le fichier original est conservé."
    imp = ex("insert into imports(filename,sha,user,at,mapping,report) values(?,?,?,?,?,?)", (filename, sha, username, now(), json.dumps(m), json.dumps(rep)))
    d["operator"] = d.operator.fillna("Inconnu"); d["import_id"] = imp
    d["ts"] = d.ts.dt.strftime("%Y-%m-%d %H:%M:%S"); d["day"] = d.ts.str[:10]; d["zone"] = d.lat.round(2).astype(str) + "," + d.lon.round(2).astype(str)
    d["cell_id"] = d["cell"].map(lambda x: None if pd.isna(x) else (str(int(x)) if isinstance(x, (int, float)) and float(x).is_integer() else str(x)))
    cols = ["import_id", "ts", "day", "lon", "lat", "zone", "operator", "tech", "rsrp", "snr", "dl", "ul", "cell_id", "cell_changed", "pollution", "band", "speed"]
    with db() as c: c.executemany(f"insert into measures({','.join(cols)}) values({','.join('?' * len(cols))})", d[cols].astype(object).where(d[cols].notna(), None).values.tolist())
    log(username, "import", f"{filename}: {len(d)} lignes"); return rep
