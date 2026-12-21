"""Les 5 étapes d'un projet, affichées en onglets en haut de chaque page du projet
(Description -> Besoins -> Diagrammes -> Estimation -> Scrum) et sur le tableau de bord."""
from django.urls import NoReverseMatch, reverse


def _url(nom, *args):
    try:
        return reverse(nom, args=args)
    except NoReverseMatch:
        return ""


def etapes_projet(projet):
    """Liste ordonnée des étapes : code (= onglet), libellé, url, fait (étape terminée), nombre."""
    nb_messages = projet.messages.count() if hasattr(projet, "messages") else 0
    nb_besoins = projet.besoins.count()
    nb_diagrammes = projet.diagrammes.count()
    estimee = hasattr(projet, "estimations") and projet.estimations.filter(etat="terminee").exists()
    etapes = [
        {"code": "chat", "libelle": "Description", "url": _url("chat", projet.pk), "fait": nb_messages > 0, "nombre": None},
        {"code": "besoins", "libelle": "Besoins", "url": _url("besoin_list", projet.pk), "fait": nb_besoins > 0, "nombre": nb_besoins},
        {"code": "diagrammes", "libelle": "Diagrammes", "url": _url("diagramme_list", projet.pk), "fait": nb_diagrammes > 0, "nombre": nb_diagrammes},
        {"code": "estimation", "libelle": "Estimation", "url": _url("estimation_accueil", projet.pk), "fait": estimee, "nombre": None},
        {"code": "scrum", "libelle": "Scrum", "url": _url("scrum_workspace"), "fait": False, "nombre": None},
    ]
    for numero, etape in enumerate(etapes, start=1):
        etape["numero"] = numero
    return [e for e in etapes if e["url"]]


def etape_suivante(etapes):
    """Première étape non terminée (la dernière si tout est fait)."""
    return next((e for e in etapes if not e["fait"]), etapes[-1] if etapes else None)
