"""
Jeu de données initial : quelles sources, dans quel ordre, avec quelles limites.

En deux temps, pour que ce qui est importé soit exactement ce qui a été relu :
- preparer()  interroge les sources et rend un instantané (JSON) ; rien n'est écrit en base ;
- appliquer() enregistre un instantané, ou simule son enregistrement ; aucun appel réseau.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timedelta
from itertools import groupby
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from .fiches import Fiche
from .importation import _integrer_page
from .models import Entreprise, JournalImport
from .normalisation import domaine
from .sources import CONNECTEURS
from .sources.base import Page

FICHIER = Path(__file__).parent / "donnees" / "organisations_tunisiennes.csv"
AGE_MAXIMAL = timedelta(days=7)

# L'ordre compte : la première source crée la fiche, les suivantes la complètent.
PLAN = [
    # Tunisie : entreprises technologiques, IA, startups, investisseurs
    ("fichier", {"fichier": str(FICHIER)}),
    ("startup_tunisia", {"domaine": "ia"}),
    ("startup_tunisia", {"domaine": "logiciel", "limite": 45}),
    ("startup_tunisia", {"par_secteur": 9}),
    ("startup_tunisia", {"domaine": "accompagnement"}),
    # Tunisie : grandes entreprises, universités et hôpitaux (clients et partenaires potentiels)
    ("wikidata", {"pays": "TN", "limite": 80}),
    ("ror", {"pays": "TN", "domaine": "enseignement"}),
    ("ror", {"pays": "TN", "domaine": "sante"}),
    # International : les organisations les plus connues de chaque secteur
    *(("wikidata", {"domaine": d, "limite": 12}) for d in (
        "logiciel", "ia", "services_it", "recrutement", "ecommerce", "education", "sante", "finance", "investissement", "incubation")),
    # Registre des LEI : confirme l'identité des entreprises déjà présentes. Sans secteur ni site, il n'en crée aucune.
    ("gleif", {"pays": "TN", "enrichir": True}),
]

# Erreurs constatées en relisant l'aperçu : la source classe mal ces éléments.
A_ECARTER = {
    ("wikidata", "La Cámpora"): "parti politique, pas une entreprise",
    ("wikidata", "B3"): "bâtiment culturel, pas un incubateur",
    ("wikidata", "Amazon Prime Video"): "service d'Amazon, pas une organisation",
    ("wikidata", "Google AI"): "division de Google, pas une organisation",
    ("wikidata", "Credit Suisse"): "banque absorbée par UBS",
}
# Sites que ROR attribue à des hôpitaux tunisiens alors qu'ils appartiennent à d'autres organismes
SITES_ERRONES = {"tunisien.tn", "pm.gov.tn", "sites-test.uclouvain.be", "rmefrancophonie.org"}


def _relire(fiches, rejets):
    """Applique les corrections ci-dessus. Un site faux est retiré, jamais remplacé."""
    gardees = []
    for f in fiches:
        raison = A_ECARTER.get((f.source, f.get("nom")))
        if raison:
            rejets.append(f"{f.get('nom')} : {raison}")
            continue
        if f.source == "ror" and domaine(f.get("site_web")) in SITES_ERRONES:
            f.avertissements.append(f"site ignoré, il appartient à un autre organisme : {f.champs.pop('site_web')}")
        gardees.append(f)
    return gardees


def _collecter(etape):
    source, options = etape
    connecteur = CONNECTEURS[source]()
    connecteur.verifier_options(options)
    fiches, rejets, limite = [], [], options.get("limite")
    for page in connecteur.pages(options, {}):
        fiches += page.fiches
        rejets += page.rejets
        if limite and len(fiches) >= limite:
            break
    fiches = _relire(fiches[:limite], rejets)
    if source == "fichier":
        options = {**options, "fichier": Path(options["fichier"]).name}      # pas de chemin personnel dans le journal
    return {"source": source, "options": options, "fiches": [asdict(f) for f in fiches], "rejets": rejets}


def preparer(plan=None, suivi=None):
    """Instantané de tout le plan. Les sources différentes sont lues en parallèle, chacune une requête à la fois."""
    etapes = list(enumerate(PLAN if plan is None else plan))
    par_source = [list(g) for _, g in groupby(sorted(etapes, key=lambda e: (e[1][0], e[0])), key=lambda e: e[1][0])]

    def lire(groupe):
        lues = []
        for numero, etape in groupe:
            lues.append((numero, _collecter(etape)))
            if suivi:
                suivi(lues[-1][1])
        return lues

    with ThreadPoolExecutor(len(par_source) or 1) as executeur:
        lues = [x for groupe in executeur.map(lire, par_source) for x in groupe]
    return {"date": timezone.now().isoformat(), "etapes": [e for _, e in sorted(lues, key=lambda x: x[0])]}


def _fiche(donnees):
    """Reconstruit la fiche : elle repasse par tous les contrôles, au cas où le fichier aurait été modifié."""
    avertissements = donnees.pop("avertissements", [])
    fiche = Fiche(**donnees)
    fiche.avertissements = list(dict.fromkeys([*avertissements, *fiche.avertissements]))
    return fiche


def lignes_apercu():
    """Une ligne par organisation en base, pour relecture."""
    for e in Entreprise.objects.prefetch_related("sources", "capacites").order_by("-pays", "type_organisation", "nom"):
        sources = list(e.sources.all())
        yield {
            "nom": e.nom, "type": e.get_type_organisation_display(), "secteur": e.secteur, "pays": e.nom_pays, "ville": e.ville,
            "site_web": e.site_web, "verification": e.get_statut_verification_display(),
            "services_technologies_produits": " | ".join(c.libelle for c in e.capacites.all()), "description": e.description,
            "sources": " | ".join(s.get_source_display() for s in sources), "adresses_sources": " | ".join(s.url for s in sources),
        }


def appliquer(instantane, simulation=False, bilan=None):
    """Enregistre tout, ou rien si une étape échoue. Renvoie (journaux, résultat de `bilan()`).

    `bilan` est appelé avant l'annulation d'une simulation : c'est ce qui permet de montrer l'aperçu."""
    collectee_le = datetime.fromisoformat(instantane["date"])
    if not simulation and timezone.now() - collectee_le > AGE_MAXIMAL:
        raise ValueError(f"Cet aperçu a plus de {AGE_MAXIMAL.days} jours : préparez-en un nouveau.")
    journaux = []
    with transaction.atomic():
        for etape in instantane["etapes"]:
            journal = JournalImport(source=etape["source"], operation=JournalImport.IMPORT, options=etape["options"])
            fiches = [_fiche(dict(f)) for f in etape["fiches"]]
            _integrer_page(Page(fiches, None, list(etape["rejets"])), journal, collectee_le)
            journal.statut, journal.fin = JournalImport.TERMINE, timezone.now()
            journal.save()
            journaux.append(journal)
        resultat = bilan() if bilan else None
        if simulation:
            transaction.set_rollback(True)
    return journaux, resultat
