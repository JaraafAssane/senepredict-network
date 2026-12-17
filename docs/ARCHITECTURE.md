# Architecture – SenePredict Platform v0.1

```mermaid
flowchart LR
  A[18 raw Drive Test sessions] --> B[Merge, clean, impute]
  B --> C[Feature engineering]
  C --> D[Final dataset]
  D --> E[Platform: import, analysis, forecasting]
```

Architecture en couches : chaque couche ne dépend que des couches inférieures.

```
static/ (interface web, JavaScript natif, aucun build)      css/app.css · js/{core,observe,live,forecast,decide,understand,data,app}.js
   │  HTTP + Server-Sent Events
app/api/          Routeurs FastAPI minces : auth, settings, data, analysis, forecast, reports
app/services/     Cas d'usage : import, analyse (+cache), modèles (entraînement en tâche d'arrière-plan), rejeu temps réel
app/domain/       Logique métier pure, sans base ni HTTP : analytics, ml, risk, streaming, reports
app/repositories/ Accès aux données SQL : measures_repo, models_repo, settings_repo
app/core/         Configuration, base SQLite + migrations, sécurité (scrypt, sessions), erreurs métier
data/             Base SQLite, fichiers importés (originaux inchangés), modèles .joblib
```

## Flux principaux
- **Import** : fichier → mapping → validation (dates, coordonnées, doublons) → `measures` ; original conservé par empreinte SHA-256.
- **Entraînement** : `POST /api/models/train` lance un fil d'arrière-plan ; l'état se lit sur `/api/models/train/status`. Pour RSRP et SNR : 6 horizons × 3 algorithmes (HistGradientBoosting, RandomForest, XGBoost si installé) ; le meilleur algorithme est validé contre la baseline « valeur actuelle » par test chronologique avec embargo, validation par jours et par blocs géographiques. Un classifieur estime la probabilité de passer sous un seuil « faible » (RSRP ou SNR) dans 5 s.
- **Vigilance** (niveau 2) : quatre classes déduites de la probabilité et de l'état observé ; évaluée hors apprentissage (taux réel de passage sous un seuil par classe, précision et rappel face à une référence de même volume).
- **Temps réel simulé** : `/api/stream/live` rejoue des mesures réelles d'un opérateur et d'un jour, seconde par seconde (vitesse ×1 à ×200), calcule les variables avec un tampon glissant (parité testée avec l'entraînement), prédit RSRP, SNR et probabilité de risque, puis confronte chaque prévision à la mesure arrivée.
- **Choix de l'horizon** : l'horizon actif par défaut est le plus long horizon validé jusqu'à 10 s ; un administrateur peut en activer un autre.

## Extensibilité
Un connecteur de données réelles (OSS, compteurs de cellules) remplacerait la lecture de `measures` dans `stream_service` ; la base peut passer à PostgreSQL en ne modifiant que `core/db.py` et `repositories/`.
