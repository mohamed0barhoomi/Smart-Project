"""
Capacités lues sur les sites officiels et dans les descriptions : proposition, puis enregistrement de ce qui a été relu.

    proposer(sites)            ce qu'on pourrait ajouter, sans rien écrire
    appliquer(propositions)    enregistre les propositions marquées « garder »

Rien d'existant n'est modifié : chaque ajout forme une source NOUVELLE et séparée. Une capacité déjà connue est laissée
telle quelle, et une capacité exclue par un administrateur le reste.
"""
from collections import Counter
from datetime import datetime

from django.db import transaction

from . import controle_site, extraction_capacites as x, normalisation
from .fusion import recalculer
from .models import CapaciteEntreprise, Entreprise, SourceEntreprise
from .sources import lecture_site

GARDER, ECARTER = "garder", "écarter"
TEXTE_MIN = 300                        # en dessous, la page ne dit presque rien (souvent un site qui exige JavaScript)

# Une seule issue par organisation
ENRICHIE, DEJA_CONNU, SANS_PREUVE, TEXTE_INSUFFISANT, SITE_DOUTEUX, SITE_ETRANGER, HORS_PERIMETRE, SANS_SITE, NON_LU = (
    "capacités trouvées", "seulement des capacités déjà connues", "aucune capacité prouvée", "texte insuffisant",
    "site à confirmer par une personne", "appartenance du site non établie", "contrôle du site seulement",
    "pas de site connu", "site non lu")
ETATS = {lecture_site.INJOIGNABLE: "site injoignable", lecture_site.REFUSE: "accès refusé par le site", lecture_site.ROBOTS: "interdit par robots.txt",
         lecture_site.CONDITIONS: "interdit par les conditions d'utilisation", lecture_site.A_VENDRE: "domaine à vendre"}
PREUVES = {x.EXPLICITE: CapaciteEntreprise.DECLAREE, x.DEDUITE: CapaciteEntreprise.DEDUITE}
SOURCES = {x.METHODE_SITE: "site_officiel", x.METHODE_DESCRIPTION: "analyse_description"}


def _source_description(entreprise):
    """La source dont vient la description affichée : c'est elle qu'il faut citer."""
    return next((s for s in entreprise.sources.all() if s.champs.get("description") == entreprise.description), None)


def _trouvailles(entreprise, site, confirme):
    trouvailles = []
    if confirme:
        for page in site["pages"]:
            blocs = (x.presentation(page) if page["type"] == "accueil" else []) + page["blocs"]
            trouvailles += x.extraire(blocs, [entreprise.nom, *entreprise.autres_noms], url=page["url"], page=page["type"], lue_le=page["lue_le"])
    origine = _source_description(entreprise) if entreprise.description else None
    if origine:
        trouvailles += x.extraire([["texte", "", entreprise.description]], methode=x.METHODE_DESCRIPTION, url=origine.url,
                                  page=origine.get_source_display(), lue_le=origine.date_collecte.isoformat(timespec="seconds"))
    return trouvailles


def proposer(sites):
    """(bilans, propositions, refus) : une ligne par organisation, par capacité proposée, par mention refusée."""
    lus = {s["entreprise"]: s for s in sites}
    entreprises = list(Entreprise.objects.prefetch_related("sources", "capacites").order_by("pk"))
    par_domaine = Counter(e.domaine for e in entreprises if e.domaine)
    bilans, propositions, refus = [], [], []
    for e in entreprises:
        site = lus.get(e.pk)
        decision, indices, detail = "", [], ""
        if not e.site_web:
            issue = SANS_SITE
        elif site is None:
            issue = NON_LU
        elif site["etat"] != lecture_site.LU:
            issue, detail = ETATS[site["etat"]], site["detail"]
        else:
            decision, indices = controle_site.controler(site, e, e.sources.all(), par_domaine[e.domaine] > 1)
            texte = sum(len(b[2]) for p in site["pages"] for b in p["blocs"])
            issue = (SITE_ETRANGER if decision == controle_site.NON_CONFIRME else SITE_DOUTEUX if decision == controle_site.A_CONFIRMER
                     else HORS_PERIMETRE if e.type_organisation in x.HORS_PERIMETRE else TEXTE_INSUFFISANT if texte < TEXTE_MIN else SANS_PREUVE)
        nouvelles, connues = [], []
        if e.type_organisation not in x.HORS_PERIMETRE:
            retenues, refusees = x.resumer(_trouvailles(e, site, decision == controle_site.CONFIRME))
            deja = {c.libelle_normalise for c in e.capacites.all()}
            exclues = {cle for s in e.sources.all() for _, cle in s.champs.get("capacites_exclues", [])}
            for t in retenues:
                cle = CapaciteEntreprise.cle(t.libelle)
                (connues if cle in deja or cle in exclues else nouvelles).append(t)
            propositions += [{"entreprise": e.pk, "organisation": e.nom, **t.dict()} for t in nouvelles]
            refus += [{"entreprise": e.pk, "organisation": e.nom, **t.dict()} for t in refusees]
        bilans.append({"entreprise": e.pk, "organisation": e.nom, "type": e.type_organisation or "inconnu", "pays": e.pays, "site": e.site_web,
                       "finale": site["finale"] if site else "", "issue_site": issue, "detail": detail or " ; ".join(indices),
                       "pages_lues": len(site["pages"]) if site else 0, "pages_en_echec": len(site["echecs"]) if site else 0,
                       "resultat": ENRICHIE if nouvelles else DEJA_CONNU if connues else issue})
    return bilans, propositions, refus


@transaction.atomic
def appliquer(propositions):
    """Enregistre les propositions « garder ». Renvoie {"capacites": n, "organisations": n, "ignorees": n}."""
    gardees = {}
    for p in propositions:
        if p["decision"] == GARDER:
            gardees.setdefault((int(p["entreprise"]), p["methode"]), []).append(p)
    compte = Counter(ignorees=0)
    touchees = set()
    for (pk, methode), lignes in gardees.items():
        entreprise = Entreprise.objects.prefetch_related("capacites", "sources").get(pk=pk)
        identifiant = f"capacites:{entreprise.domaine or pk}"
        ancienne = entreprise.sources.filter(source=SOURCES[methode], identifiant_externe=identifiant).first()
        # Déjà connues par une AUTRE source : on n'y touche pas
        deja = {c.libelle_normalise for c in entreprise.capacites.all() if ancienne is None or c.source_id != ancienne.pk}
        nouvelles = [p for p in lignes if CapaciteEntreprise.cle(p["libelle"]) not in deja]
        compte["ignorees"] += len(lignes) - len(nouvelles)
        if not nouvelles:
            continue
        champs = {"capacites": [{"type": p["type"], "libelle": p["libelle"], "preuve": PREUVES[p["niveau"]], "extrait": p["phrase"],
                                 "url": p["url"], "lue_le": p["lue_le"], "methode": p["methode"], "niveau": p["niveau"]} for p in nouvelles]}
        source = ancienne or SourceEntreprise(entreprise=entreprise, source=SOURCES[methode], identifiant_externe=identifiant)
        source.champs, source.url = champs, normalisation.url(nouvelles[0]["url"])
        source.date_collecte = max(datetime.fromisoformat(p["lue_le"]) for p in nouvelles)
        source.save()
        recalculer(Entreprise.objects.get(pk=pk))
        compte["capacites"] += len(nouvelles)
        touchees.add(pk)
    return {**compte, "organisations": len(touchees)}
