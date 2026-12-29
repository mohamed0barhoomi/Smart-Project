"""
Liste les fiches à corriger. Ne modifie rien.

    python manage.py valider_entreprises
"""
from django.core.management.base import BaseCommand

from EntreprisesApp.qualite import anomalies


class Command(BaseCommand):
    help = "Liste les anomalies : données sans source, valeurs invalides, fiches anciennes."

    def handle(self, *args, **options):
        trouvees = anomalies()
        for e, texte in trouvees:
            self.stdout.write(f"n° {e.pk} {e.nom} : {texte}")
        self.stdout.write(f"{len(trouvees)} anomalie(s).")
