"""Niveau 2 : classification du risque de dégradation en quatre classes.
La probabilité vient d'un classifieur entraîné sur les mesures et évalué hors apprentissage ; les seuils de probabilité sont INDICATIFS
et doivent être justifiés par les standards et le contexte d'usage avant tout usage opérationnel."""
import numpy as np

CLASSES = ["Bonne stabilité", "Dégradation possible", "Dégradation importante", "Qualité insuffisante"]
RULES = ["Qualité insuffisante : le RSRP ou le SNR observé est déjà sous le seuil « faible ».",
         "Dégradation importante : la probabilité de passer sous un seuil « faible » (RSRP ou SNR) dans les prochaines secondes atteint le seuil « importante ».",
         "Dégradation possible : cette probabilité atteint le seuil « possible » sans atteindre « importante ».",
         "Bonne stabilité : probabilité inférieure au seuil « possible ».",
         "La probabilité vient d'un classifieur évalué hors apprentissage (voir la page Prévisions) ; ses seuils de probabilité sont indicatifs."]
def _lt(a, b): return a is not None and a == a and a < b

def classify(cur_rsrp, cur_snr, pred_rsrp, pred_snr, proba, th, p, classifieur=True):
    rt, st = th["rsrp"], th["snr"]; why = []
    if _lt(cur_rsrp, rt[2]): why.append(f"RSRP observé {cur_rsrp:.0f} dBm sous {rt[2]} dBm")
    if _lt(cur_snr, st[2]): why.append(f"SNR observé {cur_snr:.0f} dB sous {st[2]} dB")
    if why: return {"niveau": 3, "classe": CLASSES[3], "raisons": why, "evalue": True}
    if proba is None: return {"niveau": 0, "classe": CLASSES[0], "raisons": [], "evalue": False}
    lvl = 2 if proba >= p["proba_importante"] else 1 if proba >= p["proba_possible"] else 0
    why = [f"probabilité de passer sous un seuil « faible » : {proba*100:.0f} %"] if lvl else []
    if lvl and pred_rsrp is not None and pred_rsrp == pred_rsrp: why.append(f"RSRP prévu {pred_rsrp:.0f} dBm")
    if lvl and pred_snr is not None and pred_snr == pred_snr: why.append(f"SNR prévu {pred_snr:.0f} dB")
    return {"niveau": lvl, "classe": CLASSES[lvl], "raisons": why, "evalue": True}

def levels(cur_rsrp, cur_snr, pred_rsrp, pred_snr, proba, th, p):
    """Version vectorisée de classify() (tableaux numpy), pour évaluer sur de grandes périodes."""
    rt, st = th["rsrp"], th["snr"]; cr, cs, pb = (np.asarray(x, float) for x in (cur_rsrp, cur_snr, proba))
    with np.errstate(invalid="ignore"):
        insuf = (cr < rt[2]) | (cs < st[2])
        return np.where(insuf, 3, np.where(pb >= p["proba_importante"], 2, np.where(pb >= p["proba_possible"], 1, 0)))
