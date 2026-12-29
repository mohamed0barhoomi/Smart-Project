"""
Signale que le site d'une organisation ne lui appartient plus : le lien public est désactivé, rien n'est supprimé.

    python manage.py signaler_site 188 --motif "Domaine racheté le 08/05/2026"
    python manage.py signaler_site 188 --retirer
"""
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from EntreprisesApp.models import Entreprise


class Command(BaseCommand):
    help = "Désactive le lien vers un site repris par un tiers, sans supprimer l'adresse ni l'organisation."

    def add_arguments(self, parser):
        parser.add_argument("entreprise", type=int)
        parser.add_argument("--motif", default="")
        parser.add_argument("--retirer", action="store_true", help="Rétablir le lien")

    def handle(self, *args, **options):
        entreprise = Entreprise.objects.filter(pk=options["entreprise"]).first()
        if entreprise is None:
            raise CommandError(f"L'organisation {options['entreprise']} n'existe pas.")
        if options["retirer"]:
            entreprise.domaine_suspect, entreprise.motif_suspect, entreprise.date_suspect = "", "", None
        else:
            if not entreprise.domaine:
                raise CommandError(f"{entreprise} n'a pas de site web.")
            if not options["motif"].strip():
                raise CommandError("Indiquez un motif : il est affiché sur la fiche.")
            entreprise.domaine_suspect, entreprise.motif_suspect = entreprise.domaine, options["motif"].strip()
            entreprise.date_suspect = timezone.localdate()
        entreprise.save(update_fields=["domaine_suspect", "motif_suspect", "date_suspect", "date_modification"])
        self.stdout.write(self.style.SUCCESS(f"{entreprise} : lien {'rétabli' if options['retirer'] else 'désactivé'} ({entreprise.site_web})"))
