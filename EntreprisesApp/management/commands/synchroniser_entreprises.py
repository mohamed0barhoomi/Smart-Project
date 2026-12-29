"""
Met à jour les fiches déjà importées, sans tout réimporter. Rien n'est jamais supprimé.

    python manage.py synchroniser_entreprises                      # toutes les sources, fiches de plus de 30 jours
    python manage.py synchroniser_entreprises gleif --jours 7
"""
from django.core.management.base import BaseCommand, CommandError

from EntreprisesApp.importation import ImportInterrompu, synchroniser
from EntreprisesApp.sources import CONNECTEURS

from .importer_entreprises import resume

ACTUALISABLES = sorted(code for code, c in CONNECTEURS.items() if c.actualisable)


class Command(BaseCommand):
    help = "Relit dans leur source les fiches qui n'ont pas été revues récemment."

    def add_arguments(self, parser):
        parser.add_argument("source", nargs="?", choices=ACTUALISABLES)
        parser.add_argument("--jours", type=int, default=30, help="Âge minimal des fiches à relire (30 par défaut).")
        parser.add_argument("--limite", type=int, help="Nombre maximal de fiches par source.")

    def handle(self, *args, source, jours, limite, **options):
        echecs = []
        for code in [source] if source else ACTUALISABLES:
            try:
                self.stdout.write(f"{code} : {resume(synchroniser(code, jours, limite))}")
            except ImportInterrompu as e:                # une source en panne n'empêche pas les autres
                echecs.append(code)
                self.stderr.write(f"{code} : interrompu. {e} Relancez la commande pour continuer.")
        if echecs:
            raise CommandError(f"Source(s) en échec : {', '.join(echecs)}.")
