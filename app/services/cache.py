"""Cache mémoire des analyses coûteuses, invalidé dès que les mesures, les seuils ou les modèles changent."""
import json
from ..core.db import q
from ..repositories.settings_repo import risk_params, thresholds

_cache = {}
def cached(name, args, fn):
    st = q("select count(*) n, coalesce(max(id),0) m from measures")[0]; mo = q("select count(*) c, coalesce(max(id),0) m, coalesce(sum(active),0) a from models")[0]
    k = (name, args, st["n"], st["m"], mo["c"], mo["m"], mo["a"], json.dumps(thresholds(), sort_keys=True), json.dumps(risk_params(), sort_keys=True))
    if k not in _cache:
        if len(_cache) > 60: _cache.clear()
        _cache[k] = fn()
    return _cache[k]
def clear(): _cache.clear()
