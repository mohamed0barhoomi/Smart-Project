"""
Détection des doublons.

    CERTAIN   même organisation : rapprochement automatique
    PROBABLE  à vérifier par une personne : jamais fusionné automatiquement
    None      organisations différentes

Règle : en cas de doute, on garde deux fiches. Une fausse fusion mélange deux organisations et se défait mal ;
un doublon, lui, est signalé par « detecter_doublons » et se corrige.
"""
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations

from django.db.models import Q

from . import normalisation as n
from .fiches import IDENTIFIANTS
from .models import Entreprise

CERTAIN, PROBABLE = "certain", "probable"


@dataclass
class Rapprochement:
    niveau: str
    raison: str


def _valeur(objet, champ):
    return objet.get(champ) if hasattr(objet, "get") else getattr(objet, champ)


def _different(a, b):
    """Vrai si les deux valeurs sont connues et différentes (une valeur inconnue ne prouve rien)."""
    return bool(a and b and a != b)


def comparer(a, b):
    """Compare deux organisations (Entreprise ou Fiche). Renvoie un Rapprochement ou None."""
    va, vb = ({c: _valeur(x, c) for c in (*IDENTIFIANTS, "identifiant_legal", "pays", "ville", "nom", "site_web")} for x in (a, b))
    communs = [c for c in IDENTIFIANTS if va[c] and va[c] == vb[c]]
    if va["identifiant_legal"] and va["identifiant_legal"] == vb["identifiant_legal"] and va["pays"] and va["pays"] == vb["pays"]:
        communs.append("identifiant_legal")
    opposes = [c for c in IDENTIFIANTS if _different(va[c], vb[c])]
    if va["pays"] == vb["pays"] and _different(va["identifiant_legal"], vb["identifiant_legal"]):
        opposes.append("identifiant_legal")
    if communs and opposes:
        return Rapprochement(PROBABLE, f"même {communs[0]} mais {opposes[0]} différent")
    if communs:
        return Rapprochement(CERTAIN, f"même {communs[0]}")
    if opposes:
        return None

    (cle_a, formes_a), (cle_b, formes_b) = n.analyser_nom(va["nom"]), n.analyser_nom(vb["nom"])
    domaine_a, domaine_b = n.domaine(va["site_web"]), n.domaine(vb["site_web"])
    meme_nom, meme_domaine = cle_a == cle_b, bool(domaine_a and domaine_a == domaine_b)
    if _different(va["pays"], vb["pays"]):               # filiales d'un groupe : organisations distinctes
        return None
    if not meme_nom:
        return Rapprochement(PROBABLE, "même site web, noms différents") if meme_domaine else None
    if _different(formes_a, formes_b):
        return Rapprochement(PROBABLE, "même nom, formes juridiques différentes")
    if meme_domaine:
        return Rapprochement(CERTAIN, "même nom et même site web")
    if domaine_a and domaine_b:
        return Rapprochement(PROBABLE, "même nom, sites web différents")
    if not (va["pays"] and vb["pays"]):
        return Rapprochement(PROBABLE, "même nom, pays inconnu")
    if _different(n.normaliser_nom(va["ville"]), n.normaliser_nom(vb["ville"])):
        return Rapprochement(PROBABLE, "même nom, villes différentes")
    return Rapprochement(CERTAIN, "même nom et même pays")


def candidats(fiche):
    """[(entreprise, Rapprochement)] : entreprises en base qui ressemblent à la fiche."""
    q = Q(cle_nom=n.cle_nom(fiche.get("nom")))
    for champ in (*IDENTIFIANTS, "identifiant_legal"):
        if fiche.get(champ):
            q |= Q(**{champ: fiche.get(champ)})
    if n.domaine(fiche.get("site_web")):
        q |= Q(domaine=n.domaine(fiche.get("site_web")))
    trouves = ((e, comparer(e, fiche)) for e in Entreprise.objects.filter(q).order_by("pk"))
    return [(e, r) for e, r in trouves if r]


def detecter():
    """[(entreprise, entreprise, Rapprochement)] parmi toutes les entreprises en base, les cas certains d'abord."""
    entreprises = {e.pk: e for e in Entreprise.objects.order_by("pk")}
    groupes = defaultdict(list)                          # on ne compare que les fiches qui partagent une clé
    for e in entreprises.values():
        for champ in ("cle_nom", "domaine", "identifiant_legal"):
            if getattr(e, champ):
                groupes[champ, getattr(e, champ)].append(e.pk)
    paires = {paire for pks in groupes.values() for paire in combinations(pks, 2)}
    trouvees = [(entreprises[a], entreprises[b], comparer(entreprises[a], entreprises[b])) for a, b in sorted(paires)]
    return sorted((t for t in trouvees if t[2]), key=lambda t: t[2].niveau != CERTAIN)
