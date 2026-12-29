"""
Rapport de qualité des données. Ne modifie rien.

    python manage.py rapport_qualite
    python manage.py rapport_qualite --json
"""
import json

from django.core.management.base import BaseCommand

from EntreprisesApp.qualite import rapport


class Command(BaseCommand):
    help = "Affiche le remplissage, la provenance et les problèmes des données."

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true")

    def handle(self, *args, **options):
        r = rapport()
        if options["json"]:
            self.stdout.write(json.dumps(r, ensure_ascii=False, indent=2))
            return
        for cle, valeur in r.items():
            if isinstance(valeur, dict):
                unite = " %" if cle == "remplissage" else ""
                valeur = ", ".join(f"{k} {v}{unite}" for k, v in list(valeur.items())[:15]) or "aucune"
            self.stdout.write(f"{cle.replace('_', ' ').capitalize()} : {valeur}")
