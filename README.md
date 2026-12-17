# SenePredict-Network

*Anticipate to connect.* An open research prototype that audits, diagnoses and forecasts mobile network quality from field measurements.

**Project website:** [https://sene-predict-network.vercel.app/]


## Data pipeline

The platform starts from a cleaned dataset. The work before that point (merging 18 Drive Test sessions, cleaning, imputation, feature engineering, model study) is documented in [`docs/DATA_PIPELINE.md`](docs/DATA_PIPELINE.md), with the notebooks in [`notebooks/`](notebooks/) (published without outputs).



## Quick start

```bash
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000
```

Open http://127.0.0.1:8000 and sign in as `admin`. On first start the password is printed once in the terminal (or set it in `.env`, see `.env.example`). Then import your own CSV or Excel measurements.

No real measurement data or trained model is included. Comments, interface and the documentation below are in French. Map tiles © OpenStreetMap contributors. Licensed under MIT.

---















# SenePredict Platform — prototype v0.1

*Anticiper pour connecter.* Plateforme d'analyse, de diagnostic et d'aide à la décision pour la qualité des réseaux mobiles, à partir de **Drive Tests** (Dakar–Thiès).
Tout est calculé sur les données importées. Aucune prédiction ni valeur n'est simulée, aucune connexion opérateur n'existe.

## Installation et lancement
```bash
python -m venv .venv && source .venv/bin/activate      # Windows : .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # renseigner SENEPREDICT_ADMIN_PASSWORD
uvicorn app.main:app --port 8000                       # puis ouvrir http://localhost:8000  (API : /docs)
```
Sans mot de passe défini, un mot de passe administrateur est généré et affiché **une seule fois** au premier démarrage. L'interface charge Leaflet, Chart.js, la police et les fonds de carte OpenStreetMap depuis Internet.

## Nouveautés v0.1
- **Architecture en couches** (voir `docs/ARCHITECTURE.md`) et nouveau design « météo du réseau ».
- **Temps réel simulé** : page « Temps réel (rejeu) » qui rejoue vos mesures réelles seconde par seconde et prévoit en continu (cône d'incertitude, vigilance, alertes, précision en direct).
- **Prévisions** de RSRP et SNR à six horizons (1 à 30 s), trois algorithmes comparés, horizon validé par les données.
- **Vigilance à quatre niveaux** (bonne stabilité, dégradation possible, dégradation importante, qualité insuffisante), évaluée hors apprentissage.
- Toutes les fonctions de la v0.2 sont conservées : import, tableau de bord, carte, priorités d'intervention, anomalies, comparaisons, évolution, rapports PDF, exports.

## Parcours
1. **Import** : choisir `dataset_ML_final.csv`, vérifier le mapping, importer.
2. **Prévisions et vigilance** (administrateur) : « Entraîner / ré-entraîner » (3 à 5 minutes, barre de progression).
3. **Temps réel (rejeu)** : choisir un opérateur et un jour (de préférence « hors apprentissage »), puis « Démarrer ».
4. **Observer / Comprendre / Décider** : tableau de bord, carte (4 couches), anomalies, opérateurs, évolution, priorités d'intervention.
5. **Rapports** : PDF opérateur, régulateur, investisseur ; exports Excel et CSV.

## Tests
```bash
pip install -r requirements-dev.txt && python -m pytest -q tests      # 38 tests
```

## Sauvegarde et restauration
Tout l'état est dans `data/` : base `senepredict.db`, fichiers originaux `data/uploads/`, modèles `data/models/`.
```bash
# application arrêtée :
cp -r data backups/data-$(date +%F)          # sauvegarde ;  restauration : recopier dans data/ puis relancer
```
Mise à jour depuis la v0.1 : la base est migrée automatiquement, mais les nouvelles colonnes (cellule, pollution…) exigent de ré-importer : Import, historique, « Supprimer les mesures » (administrateur), puis nouvel import.

## Limites et hypothèses
- Mesures sur peu de jours et un seul périmètre : aucune extrapolation nationale ; Free_SN (nov. 2024) et Yas (janv. 2025) n'ont aucune mesure simultanée et ne sont pas comparables directement.
- « Campagne » = jour de mesure ; « zone » = maille de 0,01° (~1 km), uniquement là où des mesures existent.
- Les gains des modèles sont mesurés sur ces données uniquement ; ils doivent être revalidés sur de nouvelles campagnes.
- Non inclus : PostgreSQL/PostGIS et Docker (SQLite utilisé), changement de mot de passe, limitation des tentatives de connexion, HTTPS (mettre `COOKIE_SECURE=1` derrière HTTPS), supervision temps réel, données de charge (PRB).
