"""Prévisions : entraînement, état des modèles, vigilance, zones à risque, rétro-test et rejeu temps réel."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from ..core.db import log
from ..core.security import admin, user
from ..domain import ml as M
from ..repositories import models_repo as MR
from ..repositories.measures_repo import load_df
from ..services import model_service, stream_service
from ..services.analysis_service import need
from ..services.cache import clear as clear_cache
router = APIRouter()

class Activate(BaseModel): target: str; horizon_s: int

@router.get("/api/models/trained")
def models_trained(u=Depends(user)):
    return {"modeles": MR.trained(), "note": "Chaque modèle est comparé à une baseline simple. Le statut résume trois critères : test chronologique final, validation par jours, validation par blocs géographiques."}
@router.post("/api/models/train", status_code=202)
def train_models(u=Depends(admin)): return model_service.start_training(u["username"])
@router.get("/api/models/train/status")
def train_status(u=Depends(user)): return model_service.status()
@router.post("/api/forecast/activate")
def activate(b: Activate, u=Depends(admin)):
    if not MR.set_active(b.target, b.horizon_s): raise HTTPException(404, "Modèle introuvable pour cette cible et cet horizon (dernier entraînement).")
    model_service._artifacts.clear(); clear_cache(); log(u["username"], "activation_horizon", f"{b.target}@{b.horizon_s}"); return {"ok": True}
@router.get("/api/forecast/status")
def forecast_status(u=Depends(user)): return model_service.forecast_status()
@router.get("/api/forecast/zones")
def forecast_zones(operator: str = None, u=Depends(user)): return model_service.forecast_zones(operator)
@router.get("/api/predict/backtest")
def backtest(target: str, operator: str, day: str, u=Depends(user)):
    m = MR.active_by_target().get(target)
    if not m or not m["path"]: raise HTTPException(404, "Aucun modèle entraîné et disponible pour cette cible.")
    df = load_df(); need(df); out = M.backtest(df, m["path"], operator, day)
    if not out: raise HTTPException(404, "Pas assez de mesures consécutives pour cet opérateur et ce jour.")
    warn = "Ce modèle ne bat pas sa baseline : affichage à titre d'exploration uniquement." if m["status"] == "ne bat pas la baseline" else None
    return {**out, "modele": {"target": target, "version": m["version"], "statut": m["status"], "algo": m["algo"]}, "avertissement": warn,
            "note": "Rétro-test : prédictions comparées à ce qui s'est réellement produit. Sur un jour d'apprentissage, ce n'est pas une mesure de performance hors échantillon."}
@router.get("/api/stream/sources")
def stream_sources(u=Depends(user)): return stream_service.sources()
@router.get("/api/stream/live")
def stream_live(request: Request, operator: str, day: str, speed: float = 5, start: int = 0, limit: int = 0, u=Depends(user)):
    return StreamingResponse(stream_service.live(operator, day, speed, start, limit, request), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
