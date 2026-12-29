"""
Supprime les entreprises FICTIVES créées par l'ancienne commande « demo_recommandation ».

    python manage.py purger_entreprises_demo              # affiche ce qui serait supprimé, sans rien modifier
    python manage.py purger_entreprises_demo --confirmer  # supprime

Une entreprise n'est supprimée que si elle porte les DEUX marqueurs de démonstration (nom et description).
Les comptes utilisateurs et leurs projets, y compris « demo_client », ne sont jamais touchés.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from EntreprisesApp.models import Entreprise

SUFFIXE = " (démo)"
MARQUEUR = "[DÉMO]"


class Command(BaseCommand):
    help = "Supprime les entreprises fictives de démonstration (et rien d'autre)."

    def add_arguments(self, parser):
        parser.add_argument("--confirmer", action="store_true", help="Supprime réellement les entreprises trouvées.")

    @transaction.atomic
    def handle(self, *args, **options):
        fictives = Entreprise.objects.filter(nom__endswith=SUFFIXE, description__startswith=MARQUEUR)
        nombre, restantes = fictives.count(), Entreprise.objects.count() - fictives.count()
        if options["confirmer"]:
            fictives.delete()
            self.stdout.write(self.style.SUCCESS(f"{nombre} entreprise(s) fictive(s) supprimée(s), {restantes} conservée(s)."))
        else:
            self.stdout.write(f"{nombre} entreprise(s) fictive(s) à supprimer, {restantes} conservée(s). "
                              "Relancez avec --confirmer pour supprimer.")
