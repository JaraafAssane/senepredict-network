"""Données : import, historique, filtres, statistiques et points de carte."""
import json
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from ..core.config import KPIS
from ..core.db import ex, log, q
from ..core.security import admin, user
from ..repositories import measures_repo as repo
from ..services import import_service as imports_svc
from ..services.analysis_service import stats as stats_svc
from ..services.cache import clear as clear_cache
router = APIRouter()

@router.post("/api/import/preview")
async def preview(file: UploadFile = File(...), u=Depends(user)): return imports_svc.preview(await file.read(), file.filename)
@router.post("/api/import")
async def do_import(file: UploadFile = File(...), mapping: str = Form(...), u=Depends(user)):
    return imports_svc.run_import(await file.read(), file.filename, mapping, u["username"])
@router.get("/api/imports")
def imports(u=Depends(user)):
    return [{**r, "mapping": json.loads(r["mapping"]), "report": json.loads(r["report"])} for r in q("select * from imports order by id desc")]
@router.delete("/api/imports/{imp_id}")
def del_import(imp_id: int, u=Depends(admin)):
    r = q("select filename from imports where id=?", (imp_id,))
    if not r: raise HTTPException(404, "Import introuvable.")
    ex("delete from measures where import_id=?", (imp_id,)); ex("delete from imports where id=?", (imp_id,)); clear_cache()
    log(u["username"], "suppression_import", r[0]["filename"]); return {"ok": True}
@router.get("/api/audit")
def audit(u=Depends(admin)): return q("select * from audit order by id desc limit 200")
@router.get("/api/filters")
def filters(u=Depends(user)): return repo.filters()
@router.get("/api/stats")
def stats(operator: str = None, start: str = None, end: str = None, u=Depends(user)): return stats_svc(operator, start, end)
@router.get("/api/points")
def points(kpi: str = "rsrp", operator: str = None, start: str = None, end: str = None, limit: int = 4000, u=Depends(user)):
    if kpi not in KPIS: raise HTTPException(400, "Indicateur inconnu.")
    return repo.points(kpi, operator, start, end, limit)
@router.get("/api/models")
def legacy_models(u=Depends(user)):
    reg = json.loads((Path(__file__).parent.parent / "models_registry.json").read_text(encoding="utf-8"))
    for r in reg: r["baseline_persistance"] = repo.persistence({"RSRP": "rsrp", "SNR": "snr"}[r["cible"]]) if r["cible"] in ("RSRP", "SNR") else None
    return {"modeles": reg, "note": "Modèles hérités des notebooks, non rejoués. Baseline = valeur actuelle reprise telle quelle, calculée sur toutes les données chargées."}
