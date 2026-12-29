"""
Lit les sites officiels et range leur texte dans un dossier. N'écrit rien en base.

    python manage.py lire_sites DOSSIER --echantillon 60     échantillon représentatif (type et pays), toujours le même
    python manage.py lire_sites DOSSIER                      toutes les organisations ; reprend là où la lecture s'est arrêtée
    python manage.py lire_sites DOSSIER --numeros 12 45 --complet    ces organisations seulement, avec leurs pages « à propos »

Établissements d'enseignement et investisseurs : accueil seulement, pour contrôler le site. Les technologies qu'ils citent
sont enseignées ou financées, pas proposées.
"""
import json
import random
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from django.core.management.base import BaseCommand

from EntreprisesApp.models import Entreprise
from EntreprisesApp.sources import lecture_site

ACCUEIL_SEULEMENT = {"ENSEIGNEMENT", "INVESTISSEUR"}
SIMULTANES = 32                        # sites différents lus en même temps


def echantillon(entreprises, taille, graine=2026):
    """Tirage proportionnel par type et par pays (Tunisie / international), reproductible."""
    groupes = defaultdict(list)
    for e in entreprises:
        groupes[e.type_organisation, e.pays == "TN"].append(e)
    hasard, tires = random.Random(graine), []
    for cle in sorted(groupes):
        tires += hasard.sample(groupes[cle], min(len(groupes[cle]), max(1, round(taille * len(groupes[cle]) / len(entreprises)))))
    return tires


def deja_lus(dossier):
    fichier = Path(dossier) / "sites.jsonl"
    return [json.loads(ligne) for ligne in fichier.read_text(encoding="utf-8").splitlines()] if fichier.exists() else []


class Command(BaseCommand):
    help = "Lit les sites officiels des organisations dans un dossier, sans rien écrire en base."

    def add_arguments(self, parser):
        parser.add_argument("dossier")
        parser.add_argument("--echantillon", type=int)
        parser.add_argument("--graine", type=int, default=2026, help="Autre valeur : autre échantillon")
        parser.add_argument("--numeros", nargs="+", type=int, help="Seulement ces organisations")
        parser.add_argument("--complet", action="store_true", help="Lire aussi les pages intérieures des établissements et des investisseurs")
        parser.add_argument("--types", nargs="+", help="Seulement ces types d'organisation (« inconnu » : type absent)")

    def handle(self, *args, **options):
        dossier = Path(options["dossier"])
        dossier.mkdir(parents=True, exist_ok=True)
        (dossier / ".gitignore").write_text("*\n", encoding="utf-8")
        entreprises = [e for e in Entreprise.objects.exclude(site_web="").order_by("pk") if not e.site_signale]
        faites = {s["entreprise"] for s in deja_lus(dossier)}
        if options["numeros"]:
            entreprises = [e for e in entreprises if e.pk in options["numeros"]]
        if options["types"]:
            entreprises = [e for e in entreprises if (e.type_organisation or "inconnu") in options["types"]]
        if options["echantillon"]:
            entreprises = echantillon([e for e in entreprises if e.pk not in faites], options["echantillon"], options["graine"])
        # Un même site n'est jamais lu par deux fils à la fois
        par_hote = defaultdict(list)
        for e in entreprises:
            if e.pk not in faites:
                par_hote[e.domaine].append(e)

        def lire(groupe):
            return [{"entreprise": e.pk, **lecture_site.lire(e.site_web, options["complet"] or e.type_organisation not in ACCUEIL_SEULEMENT)} for e in groupe]

        self.stdout.write(f"{sum(map(len, par_hote.values()))} site(s) à lire, {len(faites)} déjà lu(s)")
        faits = 0
        with ThreadPoolExecutor(SIMULTANES) as executeur, open(dossier / "sites.jsonl", "a", encoding="utf-8") as sortie:
            for tache in as_completed([executeur.submit(lire, g) for g in par_hote.values()]):
                for site in tache.result():
                    sortie.write(json.dumps(site, ensure_ascii=False) + "\n")
                    faits += 1
                sortie.flush()
                if faits % 50 == 0:
                    self.stdout.write(f"  {faits} lus")
        self.stdout.write(self.style.SUCCESS(f"{faits} site(s) lu(s) dans {dossier}"))
