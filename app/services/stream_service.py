"""Rejeu temps réel (SSE) de mesures réelles avec prévisions et classification du risque."""
import asyncio, json
from datetime import datetime
import pandas as pd
from ..core.errors import AppError
from ..domain import risk
from ..domain.streaming import Replay
from ..repositories import measures_repo as repo
from ..repositories.settings_repo import risk_params, thresholds
from . import model_service

def sources():
    arts = model_service.active_artifacts(); cut = model_service.test_start(arts); items = []
    for r in repo.operator_days():
        s = "inconnu" if cut is None else "hors_apprentissage" if pd.Timestamp(r["day"]) > cut.normalize() else "mixte" if pd.Timestamp(r["day"]) == cut.normalize() else "apprentissage"
        items.append({**r, "statut": s})
    return {"sources": items, "debut_test": None if cut is None else str(cut), "modeles": {k: {"horizon_s": a["horizon_s"], "statut": a.get("statut"), "algo": a["algo"], "version": a.get("version")} for k, a in arts.items()}}
def _sse(data, event=None): return (f"event: {event}\n" if event else "") + f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
def live(operator, day, speed, start, limit, request):
    rows = repo.day_rows(operator, day)
    if not rows: raise AppError(404, "Aucune mesure pour cet opérateur et ce jour.")
    speed = min(max(float(speed), 1.0), 200.0); arts = model_service.active_artifacts(); rows = rows[max(int(start), 0):][: (int(limit) if limit else None)]
    src = sources(); meta = next((s for s in src["sources"] if s["operator"] == operator and s["day"] == day), {})
    async def gen():
        rep = Replay(arts, thresholds(), risk_params())
        yield _sse({"total": len(rows), "speed": speed, "statut_jour": meta.get("statut"), "modeles": src["modeles"], "classes": risk.CLASSES}, "init")
        prev = None
        for row in rows:
            yield _sse(rep.step(row)); ts = datetime.strptime(row["ts"], "%Y-%m-%d %H:%M:%S")
            dt = (ts - prev).total_seconds() if prev else 1.0; prev = ts
            await asyncio.sleep(min(max(dt, 0.05), 2.0) / speed)
            if await request.is_disconnected(): return
        yield _sse({}, "end")
    return gen()
