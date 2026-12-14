"""Rapports PDF et exports Excel/CSV."""
import io
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile, File, Form
router = APIRouter()
from ..core.db import log
from ..core.security import user
from ..domain import analytics as A, reports as R
from ..repositories.measures_repo import load_df
from ..repositories.models_repo import latest
from ..repositories.settings_repo import thresholds
from ..services.analysis_service import dec, need, stats as stats_svc

def _ctx(kind, operator, start, end):
    df = load_df(operator, start, end); need(df); th = thresholds()
    c = {"df": df, "th": th, "filters": {"operator": operator, "start": start, "end": end}, "stats": stats_svc(operator, start, end), "note_decision": A.NOTE_DECISION, "models": latest()}
    if kind == "operateur": c.update(zones=A.decision(df, th, "zone"), cells=A.decision(df, th, "cell"), anomalies=A.anomalies(df, th))
    elif kind == "regulateur": c["paired"] = A.paired(load_df(None, start, end))
    else: c["quality"] = A.quality(df)
    return c
@router.get("/api/report/{kind}")
def report(kind: str, operator: str = None, start: str = None, end: str = None, u=Depends(user)):
    if kind not in ("operateur", "regulateur", "investisseur"): raise HTTPException(404, "Type de rapport inconnu.")
    pdf = R.build(kind, _ctx(kind, operator, start, end)); log(u["username"], "rapport", kind)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="senepredict-{kind}.pdf"'})
@router.get("/api/export/priorites.csv")
def export_csv(kind: str = "zone", operator: str = None, start: str = None, end: str = None, u=Depends(user)):
    if kind not in ("zone", "cell"): raise HTTPException(400, "Type inconnu.")
    d = pd.DataFrame(dec(kind, operator, start, end)); log(u["username"], "export_csv", kind)
    return Response(d.to_csv(index=False).encode("utf-8-sig"), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="priorites-{kind}.csv"'})
@router.get("/api/export/analyse.xlsx")
def export_xlsx(operator: str = None, start: str = None, end: str = None, u=Depends(user)):
    df = load_df(operator, start, end); need(df); th = thresholds(); buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for name, rows_ in (("Priorites zones", A.decision(df, th, "zone")), ("Priorites cellules", A.decision(df, th, "cell")), ("Anomalies", A.anomalies(df, th)["episodes"]), ("Comparaisons", A.paired(load_df(None, start, end))["paires"]), ("Operateurs", stats_svc(operator, start, end)["par_operateur"])):
            pd.DataFrame(rows_).to_excel(w, sheet_name=name, index=False)
    log(u["username"], "export_xlsx"); return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="senepredict-analyse.xlsx"'})
