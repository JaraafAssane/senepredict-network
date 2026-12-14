"""SenePredict Platform : point d'entrée de l'application (assemblage des couches)."""
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from .core import db as database, security
from .core.errors import AppError
from .api import analysis, auth, data, forecast, reports, settings

database.init(); security.ensure_admin()
app = FastAPI(title="SenePredict Platform", version="0.3", description="Observer, comprendre, anticiper et décider : qualité des réseaux mobiles")

@app.exception_handler(AppError)
async def _app_error(_, e: AppError): return JSONResponse({"detail": e.detail}, status_code=e.status)
for module in (auth, settings, data, analysis, forecast, reports): app.include_router(module.router)
app.mount("/", StaticFiles(directory=Path(__file__).parent.parent / "static", html=True), name="static")
