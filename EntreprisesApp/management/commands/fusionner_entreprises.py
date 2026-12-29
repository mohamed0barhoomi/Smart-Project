"""
Réunit deux fiches de la même organisation. La seconde est supprimée ; ses sources et ses capacités sont conservées.

    python manage.py fusionner_entreprises 12 48              # montre ce qui serait fait, sans rien modifier
    python manage.py fusionner_entreprises 12 48 --confirmer  # fusionne
"""
from django.core.management.base import BaseCommand, CommandError

from EntreprisesApp.fusion import FusionImpossible, fusionner, verifier_fusion
from EntreprisesApp.models import Entreprise


class Command(BaseCommand):
    help = "Fusionne deux entreprises en double (simulation sans --confirmer)."

    def add_arguments(self, parser):
        parser.add_argument("gardee", type=int, help="Numéro de l'entreprise à garder.")
        parser.add_argument("absorbee", type=int, help="Numéro de l'entreprise à absorber (supprimée).")
        parser.add_argument("--confirmer", action="store_true", help="Fusionne réellement.")

    def handle(self, *args, **options):
        try:
            gardee, absorbee = (Entreprise.objects.get(pk=options[c]) for c in ("gardee", "absorbee"))
            verifier_fusion(gardee, absorbee)
        except (Entreprise.DoesNotExist, FusionImpossible) as e:
            raise CommandError(str(e))
        resume = f"n° {absorbee.pk} {absorbee.nom} ({absorbee.sources.count()} source(s)) dans n° {gardee.pk} {gardee.nom}"
        if options["confirmer"]:
            fusionner(gardee, absorbee)
            self.stdout.write(self.style.SUCCESS(f"Fusion faite : {resume}."))
        else:
            self.stdout.write(f"Fusion prévue : {resume}. Relancez avec --confirmer.")
