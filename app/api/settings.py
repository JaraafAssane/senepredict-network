"""Seuils de qualité et paramètres de risque (modifiables par l'administrateur)."""
from fastapi import APIRouter, Depends, HTTPException
from ..core.config import DEFAULT_RISK, KPIS
from ..core.db import log
from ..core.security import admin, user
from ..repositories import settings_repo as S
router = APIRouter()

@router.get("/api/settings")
def get_settings(u=Depends(user)):
    return {"seuils": S.thresholds(), "note": "Seuils indicatifs et configurables, issus du projet : ils ne constituent pas des normes officielles."}
@router.put("/api/settings")
def put_settings(b: dict, u=Depends(admin)):
    ok = set(b) == set(KPIS) and all(isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) for x in v) and v[0] >= v[1] >= v[2] for v in b.values())
    if not ok: raise HTTPException(400, "Format attendu : {rsrp,snr,dl,ul} → 3 nombres décroissants.")
    S.save_thresholds(b); log(u["username"], "maj_seuils"); return {"ok": True}
@router.get("/api/settings/risk")
def get_risk(u=Depends(user)):
    return {"parametres": S.risk_params(), "defauts": DEFAULT_RISK, "note": "Seuils de probabilité de la vigilance : indicatifs. Ils doivent être justifiés par les standards et le contexte d'usage avant tout usage opérationnel."}
@router.put("/api/settings/risk")
def put_risk(b: dict, u=Depends(admin)):
    ok = set(b) == set(DEFAULT_RISK) and all(isinstance(v, (int, float)) and v >= 0 for v in b.values()) and 0 <= b["proba_possible"] <= b["proba_importante"] <= 1
    if not ok: raise HTTPException(400, "Format attendu : proba_possible <= proba_importante, entre 0 et 1.")
    S.save_risk_params(b); log(u["username"], "maj_parametres_risque"); return {"ok": True}
