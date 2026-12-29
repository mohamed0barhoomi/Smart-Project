"""
Aperçu des présentations et des adresses à ajouter aux fiches presque vides, à partir des sites lus par lire_sites.

    python manage.py apercu_presentations DOSSIER               écrit les fichiers à relire ; rien en base
    python manage.py apercu_presentations DOSSIER --appliquer   enregistre les lignes « garder » de presentations.csv

Une ligne déjà relue est conservée quand on relance l'aperçu. Pour choisir une autre phrase, copiez-la depuis presentations_candidates.csv avec
son adresse : tout texte absent de la page citée est refusé.
"""
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from EntreprisesApp import presentations
from EntreprisesApp.enrichissement import ECARTER, GARDER
from EntreprisesApp.management.commands.apercu_enrichissement import ecrire_csv, lire_csv
from EntreprisesApp.management.commands.lire_sites import deja_lus
from EntreprisesApp.models import Entreprise

CHAMPS = ["decision", "motif", "entreprise", "organisation", "champ", "valeur", "ville", "actuelle", "url", "page", "lue_le"]


class Command(BaseCommand):
    help = "Prépare, puis enregistre après relecture, les présentations et adresses lues sur les sites officiels."

    def add_arguments(self, parser):
        parser.add_argument("dossier")
        parser.add_argument("--appliquer", action="store_true", help="Enregistrer les lignes marquées « garder »")

    def handle(self, *args, **options):
        dossier = Path(options["dossier"])
        relues, sites = lire_csv(dossier / "presentations.csv"), deja_lus(dossier)
        if not sites:
            raise CommandError("Aucun site lu : lancez d'abord lire_sites.")
        if options["appliquer"]:
            sans = sum(p["decision"] not in (GARDER, ECARTER) for p in relues)
            if not relues or sans:
                raise CommandError(f"{sans} ligne(s) sans décision : écrivez « garder » ou « écarter » dans presentations.csv." if relues else "Aucune proposition : lancez d'abord l'aperçu.")
            if erreurs := presentations.verifier(relues, sites):
                raise CommandError("Rien n'a été enregistré.\n" + "\n".join(erreurs))
            r = presentations.appliquer(relues)
            self.stdout.write(self.style.SUCCESS(f"{r['presentation']} présentation(s) et {r['localisation']} adresse(s) enregistrées ; {r['deja']} déjà en base ; "
                                                 f"{r['ignorees']} ignorée(s) car la fiche a déjà cette information"))
            return
        propositions, issues = presentations.proposer(sites)
        decidees = {(p["entreprise"], p["champ"]): p for p in relues if p["decision"]}
        propositions = [decidees.get((str(p["entreprise"]), p["champ"]), p) for p in propositions]
        ecrire_csv(dossier / "presentations.csv", CHAMPS, propositions)
        par_numero, entreprises = {s["entreprise"]: s for s in sites}, Entreprise.objects.in_bulk()
        candidates = [{"entreprise": n, "organisation": entreprises[n].nom, "valeur": c["texte"], **c} for n in dict.fromkeys(int(p["entreprise"]) for p in propositions)
                      for c in presentations.candidates(par_numero[n], entreprises[n])[:6]]
        ecrire_csv(dossier / "presentations_candidates.csv", ["entreprise", "organisation", "valeur", "url", "page", "lue_le"], candidates)
        ecrire_csv(dossier / "fiches_a_completer.csv", ["entreprise", "organisation", "type", "pays", "site", "issue"], issues)
        for issue, nombre in Counter(i["issue"].split(" : ")[0] for i in issues).most_common():
            self.stdout.write(f"{nombre:4}  {issue}")
        self.stdout.write(self.style.SUCCESS(f"{len(propositions)} proposition(s). Relisez {dossier / 'presentations.csv'}."))
