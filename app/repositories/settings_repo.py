"""Paramètres persistés : seuils de qualité et paramètres de risque."""
import json
from ..core.config import DEFAULT_RISK, DEFAULT_TH
from ..core.db import ex, q

def _get(key, default):
    r = q("select v from settings where k=?", (key,)); return json.loads(r[0]["v"]) if r else default
def _put(key, value): ex("insert or replace into settings values(?,?)", (key, json.dumps(value)))
def thresholds(): return _get("thresholds", DEFAULT_TH)
def save_thresholds(v): _put("thresholds", v)
def risk_params(): return {**DEFAULT_RISK, **_get("risk_params", {})}
def save_risk_params(v): _put("risk_params", v)
