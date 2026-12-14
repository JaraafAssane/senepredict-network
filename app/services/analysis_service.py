"""Cas d'usage d'analyse : décision, anomalies, comparaisons, qualité, indicateurs globaux."""
from ..core.errors import AppError
from ..domain import analytics as A
from ..repositories import measures_repo as repo
from ..repositories.settings_repo import thresholds
from .cache import cached

def need(df):
    if df.empty: raise AppError(404, "Aucune donnée pour ce périmètre : importez un fichier ou élargissez les filtres.")
def dec(kind, operator, start, end):
    return cached("dec", (kind, operator, start, end), lambda: A.decision(repo.load_df(operator, start, end), thresholds(), kind))
def stats(operator, start, end): return repo.stats(operator, start, end, thresholds()["rsrp"][2])
