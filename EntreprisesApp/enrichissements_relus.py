"""
Enrichissements relus à la main, gardés dans donnees/enrichissements_relus.json pour qu'une base neuve puisse les reprendre.

    exporter()   ce que la base contient : capacités, présentations et adresses lues sur les sites, descriptions corrigées par un
                 administrateur (un nom de personne retiré, par exemple) et sites signalés
    charger()    l'ajoute aux organisations de même nom, même pays et même domaine ; n'écrase rien, relancer n'écrit rien
"""
import json
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from django.db import transaction

from .fusion import recalculer
from .models import Entreprise, SourceEntreprise

FICHIER = Path(__file__).parent / "donnees" / "enrichissements_relus.json"
SOURCES = {"site_officiel", "analyse_description"}
PREFIXES = ("capacites:", "presentation:", "localisation:")


def _cle(entreprise):
    return entreprise.cle_nom, entreprise.pays, entreprise.domaine


def _manuelle(entreprise):
    return next((s for s in entreprise.sources.all() if s.source == SourceEntreprise.SAISIE_MANUELLE), None)


def exporter():
    organisations = []
    for e in Entreprise.objects.prefetch_related("sources").order_by("nom", "pays"):
        sources = [{"source": s.source, "identifiant": s.identifiant_externe, "url": s.url, "licence": s.licence, "lue_le": s.date_collecte.isoformat(), "champs": s.champs}
                   for s in e.sources.all() if s.source in SOURCES and s.identifiant_externe.startswith(PREFIXES)]
        signalement = {"motif": e.motif_suspect, "date": e.date_suspect.isoformat() if e.date_suspect else None} if e.site_signale else None
        manuelle = _manuelle(e)
        correction = {"description": manuelle.champs["description"], "url": manuelle.url, "licence": manuelle.licence,
                      "lue_le": manuelle.date_collecte.isoformat()} if manuelle and "description" in manuelle.champs else None
        if sources or signalement or correction:
            organisations.append({"nom": e.nom, "cle": _cle(e), "sources": sources, "site_signale": signalement, "correction": correction})
    return organisations


@transaction.atomic
def charger(organisations=None):
    """{"ajoutees", "deja", "ignorees", "corrigees", "signales", "absentes": [noms]}"""
    organisations = json.loads(FICHIER.read_text(encoding="utf-8")) if organisations is None else organisations
    connues, compte, absentes = {}, Counter(ajoutees=0, deja=0, ignorees=0, corrigees=0, signales=0), []
    for e in Entreprise.objects.prefetch_related("sources"):
        connues.setdefault(_cle(e), []).append(e)
    for o in organisations:
        trouvees = connues.get(tuple(o["cle"]), [])
        if len(trouvees) != 1:                               # absente, ou ambiguë : on ne devine pas
            absentes.append(o["nom"])
            continue
        e, nouvelles = trouvees[0], False
        presentes = list(e.sources.all())
        for s in o["sources"]:
            if any((p.source, p.identifiant_externe) == (s["source"], s["identifiant"]) for p in presentes):
                compte["deja"] += 1
            elif s["identifiant"].startswith("localisation:") and (e.ville or e.adresse or any({"ville", "adresse"} & set(p.champs) for p in presentes if p.source == SourceEntreprise.SAISIE_MANUELLE)):
                compte["ignorees"] += 1                      # lieu déjà connu, ou corrigé par un administrateur
            else:
                SourceEntreprise.objects.create(entreprise=e, source=s["source"], identifiant_externe=s["identifiant"], url=s["url"], licence=s["licence"],
                                                champs=s["champs"], date_collecte=datetime.fromisoformat(s["lue_le"]))
                compte["ajoutees"] += 1
                nouvelles = True
        if c := o.get("correction"):
            manuelle = _manuelle(e)
            if manuelle and "description" in manuelle.champs:    # cette base a déjà sa propre correction : elle l'emporte
                compte["deja" if manuelle.champs["description"] == c["description"] else "ignorees"] += 1
            else:
                manuelle = manuelle or SourceEntreprise(entreprise=e, source=SourceEntreprise.SAISIE_MANUELLE, champs={}, url=c["url"], licence=c["licence"],
                                                        date_collecte=datetime.fromisoformat(c["lue_le"]))
                manuelle.champs = {**manuelle.champs, "description": c["description"]}
                manuelle.save()
                compte["corrigees"] += 1
                nouvelles = True
        if o["site_signale"] and not e.domaine_suspect:
            e.domaine_suspect, e.motif_suspect = e.domaine, o["site_signale"]["motif"]
            e.date_suspect = date.fromisoformat(o["site_signale"]["date"]) if o["site_signale"]["date"] else None
            e.save()
            compte["signales"] += 1
        if nouvelles:
            recalculer(Entreprise.objects.get(pk=e.pk))
    return {**compte, "absentes": absentes}
