"""
Liste les entreprises enregistrées en double. Ne modifie rien.

    python manage.py detecter_doublons
"""
from django.core.management.base import BaseCommand

from EntreprisesApp.doublons import detecter


class Command(BaseCommand):
    help = "Liste les doublons certains et probables, sans rien modifier."

    def handle(self, *args, **options):
        paires = detecter()
        for a, b, r in paires:
            self.stdout.write(f"[{r.niveau}] n° {a.pk} {a.nom} ({a.lieu or 'lieu inconnu'}) = "
                              f"n° {b.pk} {b.nom} ({b.lieu or 'lieu inconnu'}) : {r.raison}")
        self.stdout.write(f"{len(paires)} doublon(s) possible(s).")
        if paires:
            self.stdout.write("Pour réunir deux fiches : python manage.py fusionner_entreprises <n° gardé> <n° absorbé>")
