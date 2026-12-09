"""
Matrice de traçabilité : besoins fonctionnels (lignes) x cas d'utilisation (colonnes).

Mode EXACT : cases issues des liens enregistrés (table LienTracabilite : génération IA, amélioration IA, liaison manuelle).
Mode ESTIMATION : projet sans aucun lien -> cases déduites par mots-clés (heuristique de Projet_App.apercu), clairement signalées.
Un nombre fixe de requêtes, quel que soit le nombre de besoins et de cas.
"""
import csv
import io

from ai import modele_diagramme, plantuml
from Besoin_App.models import Besoin
from Projet_App import apercu

from .models import LienTracabilite


def _cas_du_diagramme(d):
    """[(id de l'élément, nom)] des cas d'utilisation d'un diagramme (modèle visuel, sinon conversion du PlantUML)."""
    modele = d.modele
    if modele is None:
        modele, _ = modele_diagramme.convertir_code(d.code_plantuml, "usecase")
    if modele is None:
        return []
    return [(e["id"], e.get("nom", "")) for e in modele.get("elements", []) if e.get("kind") == "usecase" and e.get("nom", "").strip()]


def matrice(projet):
    bf, rang = [], 0
    for pk, titre in Besoin.objects.filter(projet=projet, type_besoin="F").order_by("pk").values_list("pk", "titre"):
        rang += 1
        bf.append({"pk": pk, "code": f"BF-{rang:02d}", "titre": titre})
    diagrammes = [d for d in projet.diagrammes.filter(type_diagramme="usecase").order_by("pk")]
    colonnes = [{"cle": (d.pk, eid), "nom": nom, "diagramme": d.titre, "diagramme_pk": d.pk} for d in diagrammes for eid, nom in _cas_du_diagramme(d)]
    liens = set(LienTracabilite.objects.filter(diagramme__projet=projet).values_list("besoin_id", "diagramme_id", "element_id"))
    exacte = bool(liens) or any(d.suivi_besoins for d in diagrammes)
    cases = set()
    if exacte:
        cases = {(pk, (d, e)) for pk, d, e in liens}
    else:
        racines = {c["cle"]: apercu._racines(c["nom"]) for c in colonnes}
        for b in bf:
            rt = apercu._racines(b["titre"])
            for c in colonnes:
                if apercu.correspond(b["titre"], b["code"], c["nom"], racines[c["cle"]], rt):
                    cases.add((b["pk"], c["cle"]))
    for b in bf:
        b["cas"] = [c["cle"] for c in colonnes if (b["pk"], c["cle"]) in cases]
        b["nb"] = len(b["cas"])
    for c in colonnes:
        c["nb"] = sum(1 for b in bf if c["cle"] in b["cas"])
    couverts = sum(1 for b in bf if b["nb"])
    # ligne de cases prête pour le gabarit : [(coche, colonne)]
    for b in bf:
        b["cases"] = [c["cle"] in b["cas"] for c in colonnes]
    plusieurs = len({c["diagramme_pk"] for c in colonnes}) > 1
    return {"besoins": bf, "colonnes": colonnes, "exacte": exacte, "plusieurs_diagrammes": plusieurs,
            "total": len(bf), "couverts": couverts, "pct": round(100 * couverts / len(bf)) if bf else 0,
            "non_couverts": [b for b in bf if not b["nb"]]}


def _libelle_colonne(c, m):
    return f"{c['nom']} ({c['diagramme']})" if m["plusieurs_diagrammes"] else c["nom"]


def vers_csv(m):
    """CSV pour Excel : séparateur « ; », UTF-8 avec BOM. Une colonne par cas, « X » = couvert."""
    sortie = io.StringIO()
    w = csv.writer(sortie, delimiter=";", lineterminator="\r\n")
    w.writerow(["Code", "Besoin fonctionnel", *[_libelle_colonne(c, m) for c in m["colonnes"]], "Nb de cas"])
    for b in m["besoins"]:
        w.writerow([b["code"], b["titre"], *["X" if x else "" for x in b["cases"]], b["nb"]])
    w.writerow(["", "Nb de besoins couverts", *[c["nb"] for c in m["colonnes"]], ""])
    if not m["exacte"]:
        w.writerow([])
        w.writerow(["", "Estimation par mots-clés : aucun lien enregistré pour ce projet."])
    return "\ufeff" + sortie.getvalue()


def _c(texte):
    return str(texte).replace("|", "¦").replace("\n", " ").replace('"', "'")


def vers_plantuml(m, titre_projet=""):
    """Tableau PlantUML (rendu en PDF/PNG par le jar local, comme les autres exports)."""
    lignes = ["@startuml", "skinparam shadowing false", "skinparam defaultFontName SansSerif",
              "skinparam note {", "  BackgroundColor #FFFFFF", "  BorderColor #8A8F98", "}",
              f"title Matrice de traçabilité — {_c(titre_projet)}" + ("" if m["exacte"] else " (estimation par mots-clés)"),
              "note as M"]
    entete = "|= Besoin |= " + " |= ".join(_c(_libelle_colonne(c, m)) for c in m["colonnes"]) + " |= Nb |" if m["colonnes"] else "|= Besoin |= Nb |"
    lignes.append(entete)
    for b in m["besoins"]:
        cases = " | ".join("**X**" if x else " " for x in b["cases"])
        lignes.append(f"| {_c(b['code'])} {_c(b['titre'])[:70]} | " + (cases + " | " if m["colonnes"] else "") + f"{b['nb']} |")
    lignes += ["end note", "@enduml"]
    return "\n".join(lignes)


def vers_pdf(m, titre_projet=""):
    return plantuml.rendre(vers_plantuml(m, titre_projet), "pdf")
