"""
Méthode Use Case Points (UCP) de G. Karner (1993), adaptée à SmartProjects.

RÔLE DEPUIS LA GÉNÉRATION AUTOMATIQUE : ce n'est PLUS ce module qui produit l'estimation (c'est l'IA, voir ia.py).
Il sert de GARDE-FOU : `reference_ucp()` donne un ordre de grandeur indépendant de la charge, comparé à celle
proposée par l'IA (écart > ×3 -> demande de correction, puis avertissement visible). Il lit aussi le projet
(`analyser_projet`) pour fournir à l'IA la complexité de chaque besoin.

Aucune IA ni apprentissage automatique ici : uniquement des formules déterministes.

============================================================================================================
1. FORMULES ORIGINALES DE KARNER (reprises telles quelles)
============================================================================================================
    UUCW = Σ poids des cas d'utilisation         simple = 5, moyen = 10, complexe = 15
    UAW  = Σ poids des acteurs                   simple (système via API) = 1, moyen = 2, complexe (humain via IHM) = 3
    TCF  = 0,6 + 0,01 × Σ (poids_Ti × influence_Ti)     13 facteurs techniques, influence de 0 à 5 (3 = neutre)
    ECF  = 1,4 − 0,03 × Σ (poids_Ei × influence_Ei)     8 facteurs d'environnement, influence de 0 à 5 (3 = neutre)
    UCP  = (UUCW + UAW) × TCF × ECF
    Effort (heures) = UCP × heures par UCP       (Karner : 20 h / UCP)

============================================================================================================
2. ADAPTATIONS HEURISTIQUES PROPRES À SMARTPROJECTS (signalées comme hypothèses dans l'interface)
============================================================================================================
    A1. Un besoin fonctionnel (BF) joue le rôle d'un cas d'utilisation de Karner.
    A2. Complexité d'un BF déduite de la traçabilité :
            T = nb de cas d'utilisation liés au BF + nb de relations include/extend touchant ces cas
            T = 1 -> simple ; 2–3 -> moyen ; >= 4 -> complexe ; aucun lien -> moyen (hypothèse par défaut)
        L'utilisateur peut corriger chaque complexité avant le calcul (source « manuel »).
    A3. Périmètre par priorité MoSCoW (à défaut, priorité historique : haute=must, moyenne=should, basse=could).
        Les besoins « Won't » ne sont jamais comptés.
    A4. Type d'acteur deviné par son nom : système externe (API, service, paiement…) -> 1, sinon humain -> 3.
    A5. Les BNF (catégories ISO 25010) fixent l'influence des facteurs techniques correspondants :
            0 BNF -> 3 (neutre) ; 1 BNF -> 4 ; >= 2 BNF -> 5
    A6. Le diagramme de classes fixe l'influence de T4 (traitement interne complexe) selon le nombre N de classes :
            pas de diagramme -> 3 ; N <= 5 -> 2 ; 6–12 -> 3 ; 13–20 -> 4 ; N > 20 -> 5
    A7. Le niveau de l'équipe fixe les 4 facteurs d'expérience E1–E4 : débutante 1, intermédiaire 3, confirmée 5.
    A8. Indice de complétude des données (pas une probabilité) = moyenne de 4 critères ; il détermine le niveau
        de risque de l'estimation : >= 75 % faible, >= 50 % moyen, sinon élevé.

============================================================================================================
3. CONVERSION EN CHARGE, COÛT ET DÉLAI
============================================================================================================
    Charge brute (JH) = UCP × heures_par_point / heures_par_jour
    Charge (JH)       = Charge brute × (1 + marge_risque / 100)
    Coût (TND)        = Charge × taux_journalier
    Délai (semaines)  = Charge / (taille_equipe × jours_par_semaine × disponibilité / 100)
                        (suppose un travail parfaitement parallélisable : voir la loi de Brooks)
"""
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from ai import modele_diagramme
from ai.schemas import sans_accents

VERSION_METHODE = "ucp-1.0"

# --- Karner : poids des cas d'utilisation et des acteurs ----------------------------------------------
POIDS_COMPLEXITE = {"simple": 5, "moyen": 10, "complexe": 15}
LIBELLES_COMPLEXITE = {"simple": "Simple", "moyen": "Moyenne", "complexe": "Complexe"}
POIDS_ACTEUR_HUMAIN = 3
POIDS_ACTEUR_SYSTEME = 1

# --- Karner : 13 facteurs techniques (code, libellé, poids) -------------------------------------------
FACTEURS_TECHNIQUES = [
    ("T1", "Système distribué", Decimal("2")),
    ("T2", "Performance / temps de réponse", Decimal("1")),
    ("T3", "Efficacité pour l'utilisateur final", Decimal("1")),
    ("T4", "Traitement interne complexe", Decimal("1")),
    ("T5", "Code réutilisable", Decimal("1")),
    ("T6", "Facilité d'installation", Decimal("0.5")),
    ("T7", "Facilité d'utilisation", Decimal("0.5")),
    ("T8", "Portabilité", Decimal("2")),
    ("T9", "Facilité de modification", Decimal("1")),
    ("T10", "Accès concurrents / disponibilité", Decimal("1")),
    ("T11", "Sécurité", Decimal("1")),
    ("T12", "Accès pour des tiers", Decimal("1")),
    ("T13", "Formation des utilisateurs", Decimal("1")),
]
# --- Karner : 8 facteurs d'environnement ---------------------------------------------------------------
FACTEURS_ENVIRONNEMENT = [
    ("E1", "Familiarité avec le processus de développement", Decimal("1.5")),
    ("E2", "Expérience du domaine de l'application", Decimal("0.5")),
    ("E3", "Expérience de l'orienté objet", Decimal("1")),
    ("E4", "Compétence de l'analyste principal", Decimal("0.5")),
    ("E5", "Motivation", Decimal("1")),
    ("E6", "Stabilité des exigences", Decimal("2")),
    ("E7", "Personnel à temps partiel", Decimal("-1")),
    ("E8", "Difficulté du langage de programmation", Decimal("-1")),
]
NEUTRE = 3

# --- Adaptations heuristiques ---------------------------------------------------------------------------
# A5 : catégorie de BNF -> facteurs techniques influencés
CATEGORIE_VERS_FACTEURS = {
    "performance": ("T2",),
    "securite": ("T11",),
    "utilisabilite": ("T3", "T7"),
    "ergonomie": ("T3", "T7"),
    "fiabilite": ("T10",),
    "disponibilite": ("T10",),
    "maintenabilite": ("T9",),
    "portabilite": ("T8",),
}
# A7 : niveau de l'équipe -> influence des facteurs d'expérience E1–E4
INFLUENCE_NIVEAU = {"debutant": 1, "intermediaire": 3, "confirme": 5}
FACTEURS_EXPERIENCE = ("E1", "E2", "E3", "E4")
# A3 : priorité historique -> MoSCoW (même correspondance que ai/schemas.py)
PRIORITE_VERS_MOSCOW = {"haute": "must", "moyenne": "should", "basse": "could"}
PERIMETRES = {
    "must": ("must",),
    "must_should": ("must", "should"),
    "must_should_could": ("must", "should", "could"),
}
LIBELLES_MOSCOW = {"must": "Must", "should": "Should", "could": "Could", "wont": "Won't"}
# A4 : mots qui désignent un système externe plutôt qu'un humain
MOTIF_SYSTEME = re.compile(r"\b(systeme|system|api|service|serveur|server|passerelle|gateway|banque|bank|paiement|payment|"
                           r"externe|plateforme|application|logiciel|erp|crm|sms|mail|capteur|horloge|timer)\b")
KINDS_CLASSE = ("class", "abstract", "interface", "enum")

Q2 = Decimal("0.01")
Q3 = Decimal("0.001")


def _q(valeur, pas=Q2):
    return Decimal(valeur).quantize(pas, rounding=ROUND_HALF_UP)


def _norm(texte):
    return " ".join(sans_accents(str(texte)).lower().split())


def complexite_depuis_t(t):
    """A2 : nombre de « transactions » T -> complexité (None si aucun lien : valeur par défaut)."""
    if t <= 0:
        return None
    if t == 1:
        return "simple"
    if t <= 3:
        return "moyen"
    return "complexe"


def influence_bnf(n):
    """A5 : nombre de BNF d'une catégorie -> influence du facteur technique."""
    return NEUTRE if n == 0 else (4 if n == 1 else 5)


def influence_classes(n):
    """A6 : nombre de classes -> influence de T4 (None = pas de diagramme de classes exploitable)."""
    if n is None:
        return NEUTRE
    if n <= 5:
        return 2
    if n <= 12:
        return 3
    if n <= 20:
        return 4
    return 5


def poids_acteur(nom):
    """A4 : 1 pour un système externe, 3 pour un humain."""
    return POIDS_ACTEUR_SYSTEME if MOTIF_SYSTEME.search(_norm(nom)) else POIDS_ACTEUR_HUMAIN


# ======================================================================================================
# 1) Lecture des données du projet (seule partie qui touche la base ; lecture seule)
# ======================================================================================================
def analyser_projet(projet):
    """Rassemble tout ce dont le calcul a besoin : besoins (avec complexité proposée), acteurs, classes, avertissements.
    Nombre de requêtes fixe : besoins, diagrammes, liens de traçabilité."""
    from Besoin_App.models import Besoin
    from Diagramme_App.models import LienTracabilite

    avertissements = []

    # --- Besoins (codes BF-01 / BNF-01 calculés en une seule requête, comme dans Projet_App/apercu.py)
    besoins, rang = [], {"F": 0, "NF": 0}
    for pk, type_b, titre, moscow, priorite, categorie in (
            Besoin.objects.filter(projet=projet).order_by("pk")
            .values_list("pk", "type_besoin", "titre", "priorite_moscow", "priorite", "categorie")):
        rang[type_b] += 1
        besoins.append({
            "pk": pk, "type": type_b, "titre": titre, "categorie": categorie or "",
            "code": f"{'BF' if type_b == 'F' else 'BNF'}-{rang[type_b]:02d}",
            "moscow": moscow or PRIORITE_VERS_MOSCOW.get(priorite, "should"),
            "moscow_deduit": not moscow,
        })

    # --- Diagrammes : modèle visuel, sinon conversion du code PlantUML (lecture seule)
    elements_uc = {}                 # (diagramme_id, element_id) -> nom du cas
    relations_uc = {}                # (diagramme_id, element_id) -> nb de relations include/extend
    acteurs, classes = {}, {}
    nb_uc_exploitables = nb_cl_exploitables = 0
    diagrammes_ignores = []
    for d in projet.diagrammes.all():
        modele = d.modele
        if modele is None:
            modele, _erreur = modele_diagramme.convertir_code(d.code_plantuml, d.type_diagramme)
        if not modele:
            diagrammes_ignores.append(d.titre)
            continue
        elements = modele.get("elements", [])
        if d.type_diagramme == "usecase":
            nb_uc_exploitables += 1
            for e in elements:
                if e.get("kind") == "usecase":
                    elements_uc[(d.pk, e.get("id"))] = e.get("nom", "")
                elif e.get("kind") == "actor" and e.get("nom", "").strip():
                    acteurs.setdefault(_norm(e["nom"]), e["nom"].strip())
            for r in modele.get("relations", []):
                if r.get("type") in ("include", "extend"):
                    for bout in (r.get("de"), r.get("vers")):
                        cle = (d.pk, bout)
                        relations_uc[cle] = relations_uc.get(cle, 0) + 1
        else:
            nb_cl_exploitables += 1
            for e in elements:
                if e.get("kind") in KINDS_CLASSE and e.get("nom", "").strip():
                    classes.setdefault(_norm(e["nom"]), e["nom"].strip())
    for titre in diagrammes_ignores:
        avertissements.append(f"Diagramme « {titre} » ignoré : son code n'a pas pu être analysé.")

    # --- Traçabilité : cas liés à chaque BF (une requête)
    cas_par_besoin = {}
    for besoin_id, diag_id, element_id in (LienTracabilite.objects.filter(diagramme__projet=projet)
                                           .values_list("besoin_id", "diagramme_id", "element_id")):
        cas_par_besoin.setdefault(besoin_id, set()).add((diag_id, element_id))

    for b in besoins:
        if b["type"] != "F":
            continue
        cas = cas_par_besoin.get(b["pk"], set())
        t = len(cas) + sum(relations_uc.get(c, 0) for c in cas)
        b["transactions"] = t
        b["cas"] = sorted(elements_uc.get(c, "") for c in cas if elements_uc.get(c))
        auto = complexite_depuis_t(t)
        b["complexite_proposee"] = auto or "moyen"
        b["source_proposee"] = "tracabilite" if auto else "defaut"

    return {
        "besoins": besoins,
        "acteurs": [{"nom": nom, "poids": poids_acteur(nom), "type": "système" if poids_acteur(nom) == 1 else "humain"}
                    for nom in sorted(acteurs.values(), key=str.lower)],
        "nb_classes": len(classes) if nb_cl_exploitables else None,
        "classes": sorted(classes.values(), key=str.lower),
        "cas_utilisation": sorted({n for n in elements_uc.values() if n.strip()}, key=str.lower),
        "nb_diagrammes_uc": nb_uc_exploitables,
        "nb_diagrammes_classes": nb_cl_exploitables,
        "avertissements": avertissements,
    }


# ======================================================================================================
# 2) Calcul (fonctions pures : aucune requête, testables directement)
# ======================================================================================================
@dataclass
class Parametres:
    taux_journalier: Decimal
    taille_equipe: int
    marge_risque: Decimal
    niveau_equipe: str = "intermediaire"
    perimetre: str = "must_should_could"
    heures_par_point: Decimal = Decimal("20")
    heures_par_jour: Decimal = Decimal("8")
    jours_par_semaine: int = 5
    disponibilite: int = 100


def calculer_tcf(bnf_du_perimetre, nb_classes):
    """TCF de Karner ; influences fixées par les BNF (A5) et le diagramme de classes (A6). Renvoie (tcf, détail)."""
    nb_par_facteur = {}
    for b in bnf_du_perimetre:
        for code in CATEGORIE_VERS_FACTEURS.get(b["categorie"], ()):
            nb_par_facteur[code] = nb_par_facteur.get(code, 0) + 1
    facteurs_bnf = {code for codes in CATEGORIE_VERS_FACTEURS.values() for code in codes}
    detail, somme = [], Decimal("0")
    for code, libelle, poids in FACTEURS_TECHNIQUES:
        if code == "T4":
            influence = influence_classes(nb_classes)
            source = "neutre (pas de diagramme de classes)" if nb_classes is None else f"diagramme de classes : {nb_classes} classe(s)"
        elif code in facteurs_bnf:
            n = nb_par_facteur.get(code, 0)
            influence = influence_bnf(n)
            source = f"{n} BNF" if n else "neutre (aucun BNF)"
        else:
            influence, source = NEUTRE, "neutre (pas de donnée)"
        somme += poids * influence
        detail.append({"code": code, "libelle": libelle, "poids": str(poids), "influence": influence, "source": source})
    return Decimal("0.6") + Decimal("0.01") * somme, detail


def calculer_ecf(niveau):
    """ECF de Karner ; le niveau de l'équipe fixe E1–E4 (A7), les autres facteurs restent neutres."""
    niveau_influence = INFLUENCE_NIVEAU.get(niveau, NEUTRE)
    detail, somme = [], Decimal("0")
    for code, libelle, poids in FACTEURS_ENVIRONNEMENT:
        influence = niveau_influence if code in FACTEURS_EXPERIENCE else NEUTRE
        somme += poids * influence
        detail.append({"code": code, "libelle": libelle, "poids": str(poids), "influence": influence,
                       "source": "niveau de l'équipe" if code in FACTEURS_EXPERIENCE else "neutre"})
    return Decimal("1.4") - Decimal("0.03") * somme, detail


def _chiffrer(uucw, uaw, tcf, ecf, p):
    ucp = (uucw + uaw) * tcf * ecf
    charge_brute = ucp * p.heures_par_point / p.heures_par_jour
    charge = charge_brute * (1 + p.marge_risque / 100)
    capacite = Decimal(p.taille_equipe) * p.jours_par_semaine * Decimal(p.disponibilite) / 100
    return {
        "ucp": ucp, "charge_brute_jh": charge_brute, "charge_jh": charge,
        "cout_hors_marge": charge_brute * p.taux_journalier, "cout_total": charge * p.taux_journalier,
        "duree_semaines": charge / capacite,
    }


def reference_ucp(analyse):
    """Charge de référence (jours-homme, sans marge) par la méthode UCP avec des paramètres neutres
    (équipe intermédiaire, 20 h/UCP, 8 h/jour, tout le périmètre hors Won't). None s'il n'y a aucun BF."""
    r = calculer(analyse, Parametres(taux_journalier=Decimal("1"), taille_equipe=1, marge_risque=Decimal("0")))
    if r["vide"]:
        return None
    return {"charge_jh": r["charge_brute_jh"], "ucp": r["ucp"], "uucw": r["uucw"], "uaw": r["uaw"], "tcf": r["tcf"], "ecf": r["ecf"]}


def calculer(analyse, p, complexites=None):
    """Calcule l'estimation. `complexites` : {pk du BF: "simple"|"moyen"|"complexe"} saisies par l'utilisateur
    (elles remplacent la complexité proposée). Renvoie un dict : valeurs du périmètre choisi + `detail` (JSON)."""
    complexites = complexites or {}
    avertissements = list(analyse["avertissements"])
    bf_tous = [dict(b) for b in analyse["besoins"] if b["type"] == "F"]
    bnf_tous = [b for b in analyse["besoins"] if b["type"] == "NF"]

    for b in bf_tous:
        manuel = complexites.get(b["pk"])
        if manuel in POIDS_COMPLEXITE and manuel != b["complexite_proposee"]:
            b["complexite"], b["source"] = manuel, "manuel"
        else:
            b["complexite"], b["source"] = b["complexite_proposee"], b["source_proposee"]
        b["poids"] = POIDS_COMPLEXITE[b["complexite"]]

    uaw = Decimal(sum(a["poids"] for a in analyse["acteurs"]))
    ecf, detail_ecf = calculer_ecf(p.niveau_equipe)

    # Chaque périmètre est calculé (affichage du coût du MVP), le périmètre choisi est le résultat principal
    perimetres = {}
    for nom, priorites in PERIMETRES.items():
        bf = [b for b in bf_tous if b["moscow"] in priorites]
        bnf = [b for b in bnf_tous if b["moscow"] in priorites]
        uucw = Decimal(sum(b["poids"] for b in bf))
        tcf, detail_tcf = calculer_tcf(bnf, analyse["nb_classes"])
        res = _chiffrer(uucw, uaw, tcf, ecf, p) if bf else None
        perimetres[nom] = {"bf": bf, "bnf": bnf, "uucw": uucw, "tcf": tcf, "detail_tcf": detail_tcf, "res": res}

    choisi = perimetres[p.perimetre]
    if choisi["res"] is None:
        return {"vide": True, "message": "Aucun besoin fonctionnel dans le périmètre choisi : ajoutez des besoins ou élargissez le périmètre."}
    res, uucw, tcf = choisi["res"], choisi["uucw"], choisi["tcf"]
    bf_perimetre, bnf_perimetre = choisi["bf"], choisi["bnf"]

    # --- Répartition du coût (somme exacte = coût total) : points × coût d'un point, + marge de risque
    cout_point = tcf * ecf * p.heures_par_point / p.heures_par_jour * p.taux_journalier
    repartition = []
    for moscow in ("must", "should", "could"):
        points = sum(b["poids"] for b in bf_perimetre if b["moscow"] == moscow)
        if points:
            repartition.append({"code": moscow, "libelle": f"Fonctionnalités {LIBELLES_MOSCOW[moscow]}",
                                "points": points, "montant": points * cout_point})
    if uaw:
        repartition.append({"code": "acteurs", "libelle": "Acteurs et interfaces", "points": int(uaw), "montant": uaw * cout_point})
    marge = res["cout_total"] - res["cout_hors_marge"]
    if marge:
        repartition.append({"code": "marge", "libelle": "Imprévus (marge de risque)", "points": None, "montant": marge})
    for r in repartition:
        r["pct"] = float(_q(100 * r["montant"] / res["cout_total"], Decimal("0.1")))
        r["montant"] = str(_q(r["montant"], Q3))

    # --- Indice de complétude des données (A8)
    connus = sum(1 for b in bf_perimetre if b["source"] != "defaut")
    criteres = [
        {"libelle": "BF dont la complexité est connue (traçabilité ou saisie)", "valeur": round(100 * connus / len(bf_perimetre))},
        {"libelle": "Diagramme de cas d'utilisation exploitable", "valeur": 100 if analyse["nb_diagrammes_uc"] else 0},
        {"libelle": "Diagramme de classes exploitable", "valeur": 100 if analyse["nb_diagrammes_classes"] else 0},
        {"libelle": "Au moins un besoin non fonctionnel dans le périmètre", "valeur": 100 if bnf_perimetre else 0},
    ]
    completude = round(sum(c["valeur"] for c in criteres) / len(criteres))
    niveau_risque = "faible" if completude >= 75 else ("moyen" if completude >= 50 else "eleve")

    # --- Avertissements (hypothèses visibles dans les résultats)
    par_defaut = [b["code"] for b in bf_perimetre if b["source"] == "defaut"]
    if par_defaut:
        avertissements.append(f"{len(par_defaut)} BF sans lien de traçabilité ({', '.join(par_defaut[:6])}"
                              f"{'…' if len(par_defaut) > 6 else ''}) : complexité « moyenne » par défaut (hypothèse A2).")
    if not analyse["nb_diagrammes_uc"]:
        avertissements.append("Aucun diagramme de cas d'utilisation exploitable : aucun acteur compté (UAW = 0).")
    if analyse["nb_classes"] is None:
        avertissements.append("Aucun diagramme de classes exploitable : le facteur T4 reste neutre (3).")
    hors_iso = [b["code"] for b in bnf_perimetre if b["categorie"] not in CATEGORIE_VERS_FACTEURS]
    if hors_iso:
        avertissements.append(f"BNF sans catégorie ISO 25010 exploitable, non pris en compte dans le TCF : {', '.join(hors_iso)}.")
    wont = [b["code"] for b in analyse["besoins"] if b["moscow"] == "wont"]
    if wont:
        avertissements.append(f"{len(wont)} besoin(s) « Won't » exclu(s) du périmètre.")
    deduits = [b["code"] for b in bf_perimetre if b["moscow_deduit"]]
    if deduits:
        avertissements.append(f"{len(deduits)} BF sans priorité MoSCoW : priorité déduite de la priorité haute/moyenne/basse (A3).")
    if p.taille_equipe > 1:
        avertissements.append("Le délai suppose un travail parfaitement parallélisable entre les membres de l'équipe "
                              "(en pratique, ajouter des personnes ne réduit pas le délai proportionnellement).")

    def _res_json(r):
        return None if r is None else {k: str(_q(v, Q3 if k.startswith("cout") else Q2)) for k, v in r.items()}

    inclus = {b["pk"] for b in bf_perimetre} | {b["pk"] for b in bnf_perimetre}
    detail = {
        "version": VERSION_METHODE,
        "besoins_fonctionnels": [
            {k: b[k] for k in ("pk", "code", "titre", "moscow", "transactions", "cas", "complexite_proposee",
                               "source_proposee", "complexite", "source", "poids")} | {"inclus": b["pk"] in inclus}
            for b in bf_tous],
        "besoins_non_fonctionnels": [{k: b[k] for k in ("pk", "code", "titre", "moscow", "categorie")} | {"inclus": b["pk"] in inclus}
                                     for b in bnf_tous],
        "acteurs": analyse["acteurs"],
        "nb_classes": analyse["nb_classes"],
        "facteurs_techniques": choisi["detail_tcf"],
        "facteurs_environnement": detail_ecf,
        "perimetres": {nom: {"nb_bf": len(v["bf"]), "nb_bnf": len(v["bnf"]), "uucw": str(v["uucw"]), "tcf": str(_q(v["tcf"], Q3)),
                             "resultat": _res_json(v["res"])} for nom, v in perimetres.items()},
        "repartition": repartition,
        "completude": completude,
        "criteres_completude": criteres,
        "niveau_risque": niveau_risque,
        "avertissements": avertissements,
    }
    return {
        "vide": False,
        "uucw": _q(uucw), "uaw": _q(uaw), "tcf": _q(tcf, Q3), "ecf": _q(ecf, Q3), "ucp": _q(res["ucp"]),
        "charge_brute_jh": _q(res["charge_brute_jh"]), "charge_jh": _q(res["charge_jh"]),
        "cout_hors_marge": _q(res["cout_hors_marge"], Q3), "cout_total": _q(res["cout_total"], Q3),
        "duree_semaines": _q(res["duree_semaines"]), "detail": detail,
    }
