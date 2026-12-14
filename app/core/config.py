"""Configuration centrale : variables d'environnement, constantes et correspondance des colonnes."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
DB = os.environ.get("SENEPREDICT_DB", "data/senepredict.db")
UPLOADS = Path(os.environ.get("SENEPREDICT_UPLOADS", "data/uploads"))
MODELS_DIR = Path(DB).parent / "models"
MAX_MB = int(os.environ.get("MAX_UPLOAD_MB", 50))
SESSION_H = 12
COOKIE_SECURE = os.environ.get("COOKIE_SECURE") == "1"
KPIS = ("rsrp", "snr", "dl", "ul")
for _p in (Path(DB).parent, UPLOADS, MODELS_DIR): _p.mkdir(parents=True, exist_ok=True)

# Seuils INDICATIFS (non normatifs), configurables : [excellent, bon, moyen] ; en dessous = faible
DEFAULT_TH = {"rsrp": [-80, -90, -100], "snr": [13, 5, 0], "dl": [30, 10, 2], "ul": [10, 3, 1]}
FIELDS = {"ts": ["timestamp", "time", "datetime", "date"], "lon": ["longitude", "lon", "lng"], "lat": ["latitude", "lat"],
          "operator": ["operatorname", "operator", "operateur"], "tech": ["networktech", "tech"],
          "rsrp": ["level", "rsrp"], "snr": ["snr", "sinr"], "dl": ["dl_bitrate", "download", "dl"], "ul": ["ul_bitrate", "upload", "ul"],
          "cell": ["cellid", "cell_id", "cell"], "cell_changed": ["cell_changed", "handover"], "pollution": ["neighborhood_pollution", "pollution_ratio", "pollution"], "band": ["band", "bande"], "speed": ["speed", "vitesse"]}
REQUIRED = ["ts", "lon", "lat"]
# Paramètres de la classification du risque (niveau 2) : INDICATIFS, à justifier avec le contexte d'usage et les standards
DEFAULT_RISK = {"proba_possible": 0.25, "proba_importante": 0.5}
