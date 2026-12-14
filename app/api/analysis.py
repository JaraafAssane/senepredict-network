"""Analyses : décision, anomalies, comparaisons, évolution, qualité, indicateurs."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile, File, Form
router = APIRouter()
from ..core.security import user
from ..domain import analytics as A
from ..repositories.measures_repo import load_df
from ..repositories.models_repo import latest
from ..repositories.settings_repo import thresholds
from ..services.analysis_service import dec, need
from ..services.cache import cached

@router.get("/api/decision")
def decision(kind: str = "zone", operator: str = None, start: str = None, end: str = None, u=Depends(user)):
    if kind not in ("zone", "cell"): raise HTTPException(400, "Type inconnu (zone ou cell).")
    r = dec(kind, operator, start, end)
    hint = "Aucune cellule exploitable : réimportez les données avec la colonne CellID associée." if kind == "cell" and not r else None
    return {"lignes": r, "regles": A.RULES_TEXT, "note": A.NOTE_DECISION, "indication": hint}
@router.get("/api/decision/fiche")
def fiche(kind: str, operator: str, id: str, start: str = None, end: str = None, u=Depends(user)):
    if kind not in ("zone", "cell"): raise HTTPException(400, "Type inconnu.")
    df = load_df(operator, start, end); need(df); r = A.fiche(df, thresholds(), kind, operator, id)
    if not r: raise HTTPException(404, "Élément introuvable ou trop peu de mesures.")
    return r
@router.get("/api/anomalies")
def anomalies(operator: str = None, start: str = None, end: str = None, u=Depends(user)):
    return cached("anom", (operator, start, end), lambda: A.anomalies(load_df(operator, start, end), thresholds()))
@router.get("/api/compare/paired")
def paired(start: str = None, end: str = None, u=Depends(user)):
    return cached("pair", (start, end), lambda: A.paired(load_df(None, start, end)))
@router.get("/api/compare/evolution")
def evolution(operator: str = None, a_start: str = None, a_end: str = None, b_start: str = None, b_end: str = None, u=Depends(user)):
    a = (a_start, a_end) if a_start and a_end else None; b = (b_start, b_end) if b_start and b_end else None
    return A.evolution(load_df(), operator, a, b)
@router.get("/api/quality")
def quality(u=Depends(user)): return A.quality(load_df())
@router.get("/api/insights")
def insights(operator: str = None, start: str = None, end: str = None, u=Depends(user)):
    def f():
        df = load_df(operator, start, end)
        return A.insights(df, thresholds(), A.decision(df, thresholds(), "zone"), A.anomalies(df, thresholds()), A.paired(load_df(None, start, end)), latest()) if not df.empty else []
    return cached("ins", (operator, start, end), f)
