"""
Données du projet pour l'estimation automatique (lecture seule, aucune écriture dans les modules de l'équipe).

    collecter(projet)      -> tout ce qui est utile : projet, chat, besoins, diagrammes (via calcul.analyser_projet)
    evaluer(donnees)       -> le projet est-il prêt ? quantité ET qualité ; données manquantes ; limites de l'estimation
    empreinte(projet)      -> SHA-256 des données IMPORTANTES : sert à savoir si une estimation est devenue obsolète
    contexte_ia(donnees)   -> données compactes envoyées à l'IA

Règles de préparation (aucune estimation n'est générée si les données sont insuffisantes) :
    BLOQUANT  - aucun besoin fonctionnel exploitable (titre >= 10 caractères ou description >= 30 caractères, hors « Won't ») ;
              - moins de 3 BF exploitables ET un contexte pauvre : description + messages du chat < 200 caractères
                ET aucun diagramme de cas d'utilisation exploitable.
    LIMITES   - signalées dans les résultats quand l'estimation est possible malgré des éléments absents
                (peu de BF, BF sans description, aucun BNF, aucun diagramme, contexte court, MoSCoW absente...).
"""
import hashlib
import json

from . import calcul

MIN_TITRE = 10
MIN_DESCRIPTION = 30
MIN_CONTEXTE = 200
MIN_BF_CONFORT = 3
MAX_CHAT = 4000              # caractères des messages utilisateur envoyés à l'IA
POSITIONS = {"x", "y", "w", "h"}


def _exploitable(besoin):
    return len(besoin["titre"].strip()) >= MIN_TITRE or len(besoin["description"].strip()) >= MIN_DESCRIPTION


def collecter(projet):
    from Besoin_App.models import Besoin

    analyse = calcul.analyser_projet(projet)
    descriptions = dict(Besoin.objects.filter(projet=projet).values_list("pk", "description"))
    for b in analyse["besoins"]:
        b["description"] = descriptions.get(b["pk"], "") or ""
    chat = "\n".join(projet.messages.filter(role="user").order_by("created_at", "pk").values_list("contenu", flat=True))
    return {"projet": projet, "analyse": analyse, "chat": chat}


def evaluer(donnees):
    """Renvoie {suffisant, manquants: [{texte, lien}], limites: [texte], completude, criteres, compteurs}."""
    projet, analyse = donnees["projet"], donnees["analyse"]
    bf = [b for b in analyse["besoins"] if b["type"] == "F" and b["moscow"] != "wont"]
    bnf = [b for b in analyse["besoins"] if b["type"] == "NF" and b["moscow"] != "wont"]
    bf_ok = [b for b in bf if _exploitable(b)]
    longueur_contexte = len((projet.description or "").strip()) + len(donnees["chat"].strip())
    a_cas = bool(analyse["nb_diagrammes_uc"])
    a_classes = bool(analyse["nb_diagrammes_classes"])

    manquants = []
    if not bf_ok:
        manquants.append({"texte": "Aucun besoin fonctionnel exploitable : ajoutez des besoins fonctionnels avec un titre explicite "
                                   f"(au moins {MIN_TITRE} caractères) ou une description, ou générez-les depuis le chat.", "lien": "besoins"})
    elif len(bf_ok) < MIN_BF_CONFORT and longueur_contexte < MIN_CONTEXTE and not a_cas:
        manquants.append({"texte": f"Seulement {len(bf_ok)} besoin(s) fonctionnel(s) exploitable(s), sans description du projet ni "
                                   "diagramme de cas d'utilisation : le périmètre est trop flou pour estimer un coût.", "lien": "besoins"})
        manquants.append({"texte": f"Décrivez le projet dans le chat (au moins {MIN_CONTEXTE} caractères au total) ou ajoutez un "
                                   "diagramme de cas d'utilisation.", "lien": "chat"})

    limites = []
    if bf_ok and len(bf_ok) < MIN_BF_CONFORT:
        limites.append(f"Seulement {len(bf_ok)} besoin(s) fonctionnel(s) exploitable(s) : le périmètre est probablement incomplet.")
    vagues = [b["code"] for b in bf if not _exploitable(b)]
    if vagues:
        limites.append(f"Besoin(s) trop vague(s), pris en compte avec prudence : {', '.join(vagues[:8])}{'…' if len(vagues) > 8 else ''}.")
    sans_desc = [b["code"] for b in bf_ok if not b["description"].strip()]
    if sans_desc:
        limites.append(f"{len(sans_desc)} besoin(s) fonctionnel(s) sans description : complexité estimée d'après le titre seul.")
    if not bnf:
        limites.append("Aucun besoin non fonctionnel : exigences de sécurité, performance et disponibilité supposées standard.")
    if not a_cas:
        limites.append("Aucun diagramme de cas d'utilisation exploitable : acteurs et interactions déduits des besoins.")
    if not a_classes:
        limites.append("Aucun diagramme de classes exploitable : complexité du modèle de données inconnue.")
    if longueur_contexte < MIN_CONTEXTE:
        limites.append("Description du projet très courte (projet et chat) : contexte métier limité.")
    if any(b["moscow_deduit"] for b in bf):
        limites.append("Certains besoins n'ont pas de priorité MoSCoW : priorité déduite de la priorité haute/moyenne/basse.")
    wont = sum(1 for b in analyse["besoins"] if b["moscow"] == "wont")
    if wont:
        limites.append(f"{wont} besoin(s) « Won't » exclu(s) de l'estimation.")
    limites += analyse["avertissements"]

    criteres = [
        {"libelle": "Besoins fonctionnels exploitables", "valeur": round(100 * len(bf_ok) / len(bf)) if bf else 0},
        {"libelle": "Au moins un besoin non fonctionnel", "valeur": 100 if bnf else 0},
        {"libelle": "Diagramme de cas d'utilisation exploitable", "valeur": 100 if a_cas else 0},
        {"libelle": "Diagramme de classes exploitable", "valeur": 100 if a_classes else 0},
        {"libelle": f"Description du projet (≥ {MIN_CONTEXTE} caractères, projet + chat)", "valeur": min(100, round(100 * longueur_contexte / MIN_CONTEXTE))},
    ]
    return {
        "suffisant": not manquants, "manquants": manquants, "limites": limites,
        "completude": round(sum(c["valeur"] for c in criteres) / len(criteres)), "criteres": criteres,
        "compteurs": {"bf": len(bf), "bf_exploitables": len(bf_ok), "bnf": len(bnf), "acteurs": len(analyse["acteurs"]),
                      "classes": analyse["nb_classes"], "cas": len(analyse["cas_utilisation"]), "contexte": longueur_contexte},
    }


def empreinte(projet):
    """SHA-256 des données qui influencent l'estimation. Exclus : dates, messages du chat (bavarder ne rend pas l'estimation
    obsolète), positions des éléments dans l'éditeur visuel (déplacer une boîte ne change rien au projet)."""
    from Besoin_App.models import Besoin
    from Diagramme_App.models import LienTracabilite

    besoins = list(Besoin.objects.filter(projet=projet).order_by("pk").values_list(
        "pk", "type_besoin", "titre", "description", "priorite", "priorite_moscow", "categorie"))
    diagrammes = []
    for pk, type_d, modele, code in projet.diagrammes.order_by("pk").values_list("pk", "type_diagramme", "modele", "code_plantuml"):
        if modele:
            elements = [{k: v for k, v in e.items() if k not in POSITIONS} for e in modele.get("elements", [])]
            diagrammes.append([pk, type_d, elements, modele.get("relations", [])])
        else:
            diagrammes.append([pk, type_d, hashlib.sha256(code.encode("utf-8")).hexdigest()])
    liens = sorted(LienTracabilite.objects.filter(diagramme__projet=projet).values_list("diagramme_id", "element_id", "besoin_id"))
    contenu = {"projet": [projet.nom, projet.description], "besoins": besoins, "diagrammes": diagrammes, "liens": liens}
    texte = json.dumps(contenu, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def contexte_ia(donnees, evaluation):
    projet, analyse = donnees["projet"], donnees["analyse"]
    chat = donnees["chat"].strip()
    if len(chat) > MAX_CHAT:
        chat = "…" + chat[-MAX_CHAT:]
    return {
        "projet": {"nom": projet.nom, "description": projet.description},
        "description_du_chat": chat,
        "besoins_fonctionnels": [
            {"code": b["code"], "titre": b["titre"], "description": b["description"][:300], "moscow": b["moscow"],
             "cas_utilisation_lies": b.get("cas", []), "complexite_tracabilite": calcul.LIBELLES_COMPLEXITE[b["complexite_proposee"]]
             if b.get("source_proposee") == "tracabilite" else "inconnue"}
            for b in analyse["besoins"] if b["type"] == "F" and b["moscow"] != "wont"][:60],
        "besoins_non_fonctionnels": [
            {"code": b["code"], "titre": b["titre"], "categorie": b["categorie"], "description": b["description"][:200], "moscow": b["moscow"]}
            for b in analyse["besoins"] if b["type"] == "NF" and b["moscow"] != "wont"][:40],
        "acteurs": [a["nom"] for a in analyse["acteurs"]],
        "cas_utilisation": analyse["cas_utilisation"][:60],
        "classes": analyse["classes"][:60],
        "limites_des_donnees": evaluation["limites"],
    }
