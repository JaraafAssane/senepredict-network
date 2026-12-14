"""Rapports PDF (opérateur, régulateur, investisseur) générés à partir des données réellement chargées."""
import io
from datetime import datetime
from xml.sax.saxutils import escape
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

SS = getSampleStyleSheet(); NAVY = colors.HexColor("#0d2b3e")
H1 = ParagraphStyle("h1", parent=SS["Title"], textColor=NAVY, fontSize=19, alignment=0); H2 = ParagraphStyle("h2", parent=SS["Heading2"], textColor=NAVY, fontSize=13, spaceBefore=12)
B = ParagraphStyle("b", parent=SS["BodyText"], fontSize=9.5, leading=13); S = ParagraphStyle("s", parent=B, fontSize=8, leading=10); NOTE = ParagraphStyle("n", parent=B, textColor=colors.HexColor("#5b6b75"), fontSize=8.5)
TITRES = {"operateur": "Rapport opérateur : priorités d'intervention", "regulateur": "Rapport régulateur : comparaison méthodique des opérateurs", "investisseur": "Rapport investisseur : capacités et rigueur de la plateforme"}
def P(t, st=B): return Paragraph(escape(str(t)), st)
def f(v, d=1): return "-" if v is None else f"{v:.{d}f}"
def tbl(data, widths=None):
    t = Table([[P(c, S) for c in r] for r in data], colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e3ecf0")), ("GRID", (0, 0), (-1, -1), .3, colors.HexColor("#c7d2d8")), ("VALIGN", (0, 0), (-1, -1), "TOP")])); return t
def fig(fn):
    buf = io.BytesIO(); fn(); plt.tight_layout(); plt.savefig(buf, format="png", dpi=130); plt.close(); buf.seek(0); return Image(buf, width=16 * cm, height=6.2 * cm)

def charts(ctx):
    s, df, th = ctx["stats"], ctx["df"], ctx["th"]; out = []
    def c1():
        plt.figure(figsize=(8, 3.1))
        for op in sorted({r["operator"] for r in s["serie"]}):
            x = [r for r in s["serie"] if r["operator"] == op and r["rsrp"] is not None]; plt.plot([r["day"][5:] for r in x], [r["rsrp"] for r in x], marker="o", label=op)
        plt.ylabel("RSRP moyen (dBm)"); plt.legend(fontsize=7); plt.xticks(rotation=45, fontsize=7)
    def c2():
        plt.figure(figsize=(8, 3.1)); d = df.dropna(subset=["rsrp"]).sample(min(6000, len(df)), random_state=1)
        plt.scatter(d.lon, d.lat, c=d.rsrp, cmap="RdYlGn", vmin=th["rsrp"][2] - 15, vmax=th["rsrp"][0], s=3); plt.colorbar(label="RSRP (dBm)"); plt.xlabel("Longitude"); plt.ylabel("Latitude")
    return [P("Évolution du RSRP moyen par jour de mesure", S), fig(c1), P("Tracé des mesures colorées par RSRP (sans fond de carte ; les zones sans point n'ont pas été mesurées)", S), fig(c2)]

def build(kind, ctx):
    s, t, fl, th = ctx["stats"], ctx["stats"]["total"], ctx["filters"], ctx["th"]; el = [P(TITRES[kind], H1), P(f"Généré le {datetime.now():%d/%m/%Y à %H:%M} par SenePredict Platform. Document produit à partir des seules données importées.", NOTE)]
    el += [P("1. Périmètre et données", H2), tbl([["Période", "Observations", "Jours de mesure", "Opérateurs", "Zones mesurées (mailles 0,01°)", "Emprise"],
           [f"{t['debut']} au {t['fin']}", t["n"], t["jours"], t["operateurs"] if not fl.get("operator") else fl["operator"], t["zones"], f"lat {f(t['lat_min'],2)} à {f(t['lat_max'],2)} ; lon {f(t['lon_min'],2)} à {f(t['lon_max'],2)}"]]),
           Spacer(1, 6), tbl([["Opérateur", "Observations", "Période", "RSRP moyen (dBm)", "SNR moyen (dB)", "Download moyen (Mbps)", "Upload moyen (Mbps)"]] + [[o["operator"], o["n"], f"{o['debut']} au {o['fin']}", f(o["rsrp"]), f(o["snr"]), f(o["dl"]), f(o["ul"])] for o in s["par_operateur"]]),
           P(f"Débits renseignés pour {t['n_dl']} observations seulement ; les valeurs nulles sont incluses dans les moyennes. Seuils de qualité indicatifs et configurables (RSRP faible sous {th['rsrp'][2]} dBm, SNR faible sous {th['snr'][2]} dB), non normatifs.", NOTE)]
    el += [P("2. Indicateurs", H2)] + charts(ctx)
    if kind == "operateur":
        el += [P("3. Zones prioritaires et diagnostic", H2), tbl([["Rang", "Opérateur", "Maille", "Diagnostic", "Score", "Confiance", "Mesures", "RSRP", "SNR"]] + [[i + 1, z["operator"], z["id"], z["diagnostic"], z["score"], z["confiance"], z["n"], f(z["rsrp"]), f(z["snr"])] for i, z in enumerate(ctx["zones"][:10])]),
               P("Lecture : " + ctx["note_decision"], NOTE)]
        if ctx["cells"]: el += [P("4. Cellules prioritaires", H2), tbl([["Opérateur", "Cellule", "Diagnostic", "Score", "Mesures", "RSRP", "SNR"]] + [[z["operator"], z["id"], z["diagnostic"], z["score"], z["n"], f(z["rsrp"]), f(z["snr"])] for z in ctx["cells"][:10]])]
        an = ctx["anomalies"]; el += [P("5. Anomalies statistiques", H2), P(f"{an['totaux']['episodes']} épisode(s) détecté(s). {an['note']}")]
        if an["episodes"]: el += [tbl([["Opérateur", "Début", "Durée (s)", "Type", "Explication"]] + [[e["operator"], e["debut"], e["duree_s"], e["types"], e["explication"]] for e in an["episodes"][:8]])]
        el += [P("6. Recommandations (hypothèses à vérifier)", H2)] + [P(f"- {z['operator']}, maille {z['id']} : {z['recommandation']}") for z in ctx["zones"][:3] if z["diagnostic"] != "Qualité satisfaisante"]
    elif kind == "regulateur":
        pr = ctx["paired"]; el += [P("3. Comparaisons appariées entre opérateurs", H2), P(pr["note"], NOTE)]
        if pr["paires"]: el += [tbl([["Comparaison (A - B)", "Indicateur", "Écart moyen", "IC 95 %", "Paires", "Jours", "Part où A est meilleur", "Lecture"]] + [[f"{p['a']} - {p['b']}", p["indicateur"], f"{p['ecart_moyen']} {p['unite']}", f"{f(p['ic_bas'],2)} à {f(p['ic_haut'],2)}", p["n_paires"], p["jours"], f"{p['part_a_meilleur']*100:.0f} %", p["lecture"]] for p in pr["paires"]])]
        for n in pr["non_appariables"]: el += [P(f"Non comparables : {n['a']} et {n['b']}. {n['raison']}")]
        el += [P("4. Méthode", H2), P("Appariement sur l'horodatage exact ; écart moyen et intervalle de confiance par blocs d'une minute ; seuils de classification configurables et non normatifs ; aucune pondération nationale ni extrapolation. Les résultats décrivent les trajets mesurés, pas la qualité réelle d'ensemble des opérateurs.")]
    else:
        el += [P("3. Rigueur des modèles prédictifs", H2)]
        if ctx["models"]: el += [tbl([["Modèle", "Horizon", "Statut", "Période des données", "Gain sur la baseline", "Critères validés"]] + [[m["target"], m["horizon"], m["status"], m["period"], (f"{m['metrics']['test']['gain_rmse_pct']} % de RMSE" if m["kind"] == "regression" else f"AUC {m['metrics']['test']['modele']['auc']} contre {m['metrics']['test']['baseline']['auc']}") if "test" in m["metrics"] else m["metrics"].get("raison", ""), f"{m['metrics'].get('criteres_valides', '-')} sur 3"] for m in ctx["models"]]), P("Chaque modèle est comparé à une baseline simple et évalué hors apprentissage (test chronologique, par jours, par blocs géographiques). Un statut défavorable est affiché tel quel.", NOTE)]
        else: el += [P("Aucun modèle entraîné pour le moment.")]
        q = ctx["quality"]; el += [P("4. Maturité des données et extensions prévues", H2), tbl([["Élément", "État", "Ce que cela permettrait"]] + [[m["element"], m["etat"], m["detail"]] for m in q["maturite"]]),
               P("L'architecture est prête à accueillir de nouvelles sources (import par lots, mapping configurable). Aucune connexion aux infrastructures des opérateurs ni aucun partenariat n'est supposé.", NOTE)]
    lim = ["Données de Drive Test limitées en jours, en zone (Dakar-Thiès) et en trajets : aucune extrapolation nationale.", "Les anomalies et diagnostics sont des hypothèses statistiques, pas des pannes ou causes confirmées.", "Les débits sont peu renseignés et non prédictibles avec les variables radio actuelles.", "Les seuils de qualité sont indicatifs, non issus de normes officielles."]
    el += [P("Limites méthodologiques", H2)] + [P("- " + x) for x in lim]
    if kind == "operateur" and ctx["zones"]: tp = ctx["zones"][0]; concl = f"Priorité d'investigation : maille {tp['id']} ({tp['operator']}), {tp['diagnostic'].lower()} (score {tp['score']}, confiance {tp['confiance'].lower()}). À confirmer par mesure terrain."
    elif kind == "regulateur": concl = "Les écarts significatifs ci-dessus décrivent les trajets mesurés ; les opérateurs sans mesure simultanée ne sont pas comparés."
    else: concl = "La plateforme démontre une chaîne complète import, analyse, décision et validation contre baseline, avec des limites de données explicites et des extensions identifiées."
    el += [P("Conclusion", H2), P(concl)]
    buf = io.BytesIO(); SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm, bottomMargin=1.8 * cm, title=TITRES[kind], author="SenePredict Platform").build(el); return buf.getvalue()
