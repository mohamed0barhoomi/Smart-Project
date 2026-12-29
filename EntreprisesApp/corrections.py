"""
Corrections de l'utilisateur sur le profil de son projet.

Trois choses restent toujours séparées :
    analyse          ce que Python lit dans le projet (recalculé quand le projet change)
    complements_ia   ce que l'IA propose : EN ATTENTE, sans aucun effet tant que l'utilisateur n'a pas accepté
    corrections      ce que l'utilisateur a confirmé, ajouté ou retiré : jamais modifié par l'analyse ni par l'IA

corrections = {"competences": {"Paiement en ligne": {"etat": "ajoute", "par": "utilisateur", "preuves": [...], "date": "2026-12-28"}}, ...}
"""
from django.db import transaction
from django.utils import timezone

CONFIRME, AJOUTE, RETIRE = "confirme", "ajoute", "retire"
UTILISATEUR, IA = "utilisateur", "ia"
LIEU = "Profil corrigé par vous"
POIDS_AJOUT, POIDS_CONFIRME = 4, 3
NOTE_MAX, TECHNOLOGIE_MAX = 300, 60
CATEGORIES = {"domaines": "Domaines", "competences": "Compétences nécessaires", "technologies": "Technologies", "besoins": "Besoins et fonctions", "publics": "Publics visés"}


def codes(categorie):
    """{libellé: code ou None} : les valeurs que le moteur sait comparer. Les technologies acceptent aussi un nom libre."""
    from . import vocabulaire_besoins as vb, vocabulaire_projet as v, vocabulaire_relations as r
    if categorie == "besoins":
        return {**{libelle: code for code, (_, libelle, _) in r.FONCTIONS.items()}, **{b: None for b in vb.BESOINS if b not in v.COMPETENCES}}
    if categorie in ("domaines", "publics"):
        return {libelle: code for code, (libelle, _) in (v.DOMAINES if categorie == "domaines" else v.PUBLICS).items()}
    return dict.fromkeys(v.COMPETENCES if categorie == "competences" else v.TECHNOLOGIES)


def reconnaitre(categorie, texte):
    """Libellé officiel, ou "" si la valeur n'est pas acceptée."""
    from .models import CapaciteEntreprise
    texte = " ".join(str(texte).split())
    connus = {CapaciteEntreprise.cle(libelle): libelle for libelle in codes(categorie)}
    trouve = connus.get(CapaciteEntreprise.cle(texte), "") if texte else ""
    libre = categorie == "technologies" and len(texte) <= TECHNOLOGIE_MAX and any(c.isalpha() for c in texte)
    return trouve or (texte if libre else "")


def appliquer(categorie, elements, corrections):
    """Éléments lus dans le projet, corrigés par l'utilisateur. `origine_initiale` garde la trace de ce qui a été lu."""
    choix, resultat, vus = (corrections or {}).get(categorie, {}), [], set()
    for e in elements:
        vus.add(e["libelle"])
        c = choix.get(e["libelle"])
        if not c:
            resultat.append(e)
        elif c["etat"] != RETIRE:
            resultat.append({**e, "origine": UTILISATEUR, "origine_initiale": e.get("origine", "citee"), "etat": CONFIRME, "par": c.get("par", UTILISATEUR),
                             "poids": max(e.get("poids", 0), POIDS_CONFIRME)})
    connus, poids = codes(categorie) if choix else {}, POIDS_AJOUT
    if categorie == "domaines":                             # un domaine ajouté compte autant que le premier domaine lu
        poids = max([POIDS_AJOUT, *(e.get("poids", 0) for e in elements)])
    for libelle, c in choix.items():
        if libelle in vus or c["etat"] == RETIRE or (libelle not in connus and categorie != "technologies"):
            continue
        plus = {"code": connus[libelle]} if connus.get(libelle) else {}
        resultat.append({"libelle": libelle, "origine": UTILISATEUR, "origine_initiale": c.get("par", UTILISATEUR), "etat": c["etat"], "par": c.get("par", UTILISATEUR),
                         "poids": poids, "essentielle": False, "preuves": c.get("preuves") or [{"lieu": LIEU, "extrait": libelle}], **plus})
    return resultat


def etat(corrections, libelle, categories=CATEGORIES):
    """« confirme », « ajoute », « retire » ou "" : un même libellé peut être une compétence et un besoin."""
    return next((c["etat"] for k in categories if (c := (corrections or {}).get(k, {}).get(libelle))), "")


def en_attente(profil):
    """{catégorie: propositions de l'IA que l'utilisateur n'a pas encore acceptées ou refusées}"""
    attente = {}
    for categorie in CATEGORIES:
        connus = {e["libelle"] for e in getattr(profil, categorie)} | set(profil.corrections.get(categorie, {}))
        if reste := [e for e in profil.complements_ia.get(categorie, []) if e["libelle"] not in connus]:
            attente[categorie] = reste
    return attente


def corriger(profil, action, categorie, libelle, note=""):
    """
    Enregistre une décision de l'utilisateur et renvoie un message, ou lève ValueError si elle n'a pas de sens.
    confirmer / retirer un élément lu, ajouter une valeur connue, accepter / refuser une proposition de l'IA, annuler une décision.
    """
    from .models import ProfilProjet
    if action in ("trancher_oui", "trancher_non"):          # une contradiction peut porter sur une compétence ou sur un besoin
        categorie = "competences" if libelle in codes("competences") else "besoins"
    if categorie not in CATEGORIES:
        raise ValueError("Rubrique inconnue.")
    with transaction.atomic():
        profil = ProfilProjet.objects.select_for_update().get(pk=profil.pk)      # deux onglets ouverts : on part de la dernière version
        corrections = {k: dict(x) for k, x in profil.corrections.items()}
        choix = corrections.setdefault(categorie, {})
        if action == "annuler":
            if choix.pop(libelle, None) is None:
                raise ValueError("Cette correction n'existe plus.")
            message = f"« {libelle} » : votre correction est annulée."
        else:
            choix[libelle], message = _decision(profil, action, categorie, libelle, note)
            if (nom := choix[libelle].pop("libelle")) != libelle:
                choix[nom] = choix.pop(libelle)
        profil.corrections = {k: x for k, x in corrections.items() if x}
        profil.save(update_fields=["corrections", "date_modification"])
    return message


def _decision(profil, action, categorie, libelle, note):
    base = {"libelle": libelle, "par": UTILISATEUR, "date": timezone.localdate().isoformat()}
    if action in ("accepter", "refuser"):
        proposition = next((e for e in en_attente(profil).get(categorie, []) if e["libelle"] == libelle), None)
        if not proposition:
            raise ValueError("Cette proposition n'est plus disponible.")
        accepte = action == "accepter"
        return ({**base, "etat": AJOUTE if accepte else RETIRE, "par": IA, "preuves": proposition["preuves"]},
                f"« {libelle} » : proposition de l'IA {'acceptée' if accepte else 'refusée'}.")
    if action in ("trancher_oui", "trancher_non"):
        contradiction = next((c for c in profil.contradictions if c["libelle"] == libelle), None)
        if not contradiction:
            raise ValueError("Cette contradiction n'existe plus.")
        oui = action == "trancher_oui"
        return {**base, "etat": CONFIRME if oui else RETIRE, "preuves": contradiction["preuves"][:1] if oui else contradiction["preuves"][1:]}, f"« {libelle} » : {'nécessaire' if oui else 'exclu du projet'}."
    if action == "ajouter":
        nom = reconnaitre(categorie, libelle)
        if not nom:
            raise ValueError("Choisissez une valeur de la liste : le moteur ne sait comparer que celles-ci.")
        note = " ".join(note.split())[:NOTE_MAX]
        return {**base, "libelle": nom, "etat": AJOUTE, "preuves": [{"lieu": LIEU, "extrait": note or nom}]}, f"« {nom} » ajouté à votre profil de projet."
    if action in ("confirmer", "retirer"):
        element = next((e for e in presenter(profil, categorie) if e["libelle"] == libelle), None)
        if not element:
            raise ValueError("Cet élément n'est plus dans le profil.")
        return ({**base, "etat": CONFIRME if action == "confirmer" else RETIRE, "par": element.get("par", UTILISATEUR), "preuves": element["preuves"]},
                f"« {libelle} » {'confirmé' if action == 'confirmer' else 'retiré : il ne compte plus dans les recommandations'}.")
    raise ValueError("Action inconnue.")


def presenter(profil, categorie):
    """Éléments à montrer dans une rubrique. Un besoin concret qui porte le nom d'une compétence se range avec les compétences."""
    if categorie not in ("competences", "besoins"):
        return getattr(profil, categorie)
    noms = codes("competences")
    if categorie == "besoins":
        return [e for e in profil.besoins if e["libelle"] not in noms]
    vues = {e["libelle"] for e in profil.competences}
    return profil.competences + [e for e in profil.besoins if e["libelle"] in noms and e["libelle"] not in vues]
