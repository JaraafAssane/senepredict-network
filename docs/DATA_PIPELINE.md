# Data pipeline

The platform starts from a cleaned dataset. This document describes the work done **before** that point: from raw Drive Test logs to the final training and analysis dataset. The raw logs are not published; the notebooks in `notebooks/` are published **without outputs**.

```mermaid
flowchart LR
  A[18 raw sessions<br/>tab-separated logs] --> B[1. Merge and time sort]
  B --> C[2. Column selection]
  C --> D[3. Cleaning]
  D --> E[4. Imputation]
  E --> F[5. Feature engineering]
  F --> G[6. Targets and final dataset]
  G --> H[7. Model study]
  G --> I[SenePredict platform<br/>import, analysis, forecasting]
```

## Pipeline steps

| # | Step | What is done | Notebook |
| --- | --- | --- | --- |
| 1 | Merge and sort | 18 measurement sessions (Samsung S22 logs) merged into one table. Malformed lines are skipped, extra columns are removed, a `_session` column keeps traceability. Rows are sorted by timestamp: 58,894 rows. | `01` |
| 2 | Column selection | From 271 raw columns, 26 are kept: position, speed, operator, technology, signal (`Level` = RSRP, `SNR`), throughput, band, bandwidth and six neighbouring-cell levels. | `01` |
| 3 | Cleaning | Seven unused columns dropped. Timestamps parsed (invalid ones dropped). `SNR` converted to numeric. Throughput value `-1` (not measured) turned into missing. Rows with `Level` outside −140…0 dBm removed (177). Accuracy above 100 m, downlink above 2,000 Mbps and uplink above 500 Mbps set to missing. Only three operators kept (4 rows removed). Result: **58,713 rows × 19 columns**. | `01` |
| 4 | Imputation | Deliberately limited. `SNR` filled with the median, `BANDWIDTH` with its most frequent value (20 MHz), `Accuracy` with 10 m. Throughput (about 50% missing, no active test) and neighbouring-cell levels (4–35% missing, no neighbour detected) are **kept as missing**, not invented. | `01` |
| 5 | Feature engineering | 25 new columns, per operator and in time order: neighbour summaries (strongest level, mean level, number of good neighbours, two weak-neighbour ratios); lags of 1 to 5 s, 5 s rolling mean and standard deviation, and short-term differences, for both `Level` and `SNR`. | `01` |
| 6 | Targets and final dataset | Future values at +3 s and +5 s become prediction targets, with mobility and cell-change variables and encoded categories. Final file: **56,099 rows × 60 columns**. | see note below |
| 7 | Model study | Random Forest, XGBoost, LSTM and SVM compared for `Level` and `SNR`; separate study for download and upload throughput. | `02`–`04` |
| 8 | Prototype | First map and demo application on the test set, before the web platform. | `05` |

**Note:** the notebooks cover steps 1 to 5 in full and use the final 60-column file from step 6 as input. The code that builds the targets and the mobility variables (step 6) is not in the published notebooks yet.

## Safeguards against data leakage

- Rolling statistics use values shifted by one second, so a row never sees its own value.
- Differences are computed from lagged values only.
- A "handover margin" feature was **removed** because it leaked information; interaction features were tested and disabled.
- The split is chronological (70% train, 15% validation, 15% test); scaling is fitted on the training part only.

## Findings that shaped the platform

- **Signal level and quality are forecastable**: four algorithms are compared per target and horizon, and the platform keeps a model only when it beats a simple baseline.
- **Throughput is not forecastable with this data**: in the study (`04`), only 4,723 downlink and 5,993 uplink rows have active tests, and the best test R² stays at or below zero (about −0.04 for downlink and −0.03 for uplink). The platform therefore does not offer throughput predictions.
- **Neighbour and short-term history features matter**, which is why the platform replays measurements second by second.

## Known limits

- Ten days of measurements, one corridor (Dakar–Thiès), three operators measured at different times.
- Imputation values (SNR median, bandwidth mode) were computed on the whole dataset, before the chronological split; the effect is small (3–4% of rows) but not zero.
- The notebooks are exploratory (Google Colab, French comments). The web platform retrains its own models with its own validation.
