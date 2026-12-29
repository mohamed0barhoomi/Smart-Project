"""
Affiche le profil d'un projet : ce dont il a besoin, avec la phrase qui le prouve.

    python manage.py profil_projet 3          un projet
    python manage.py profil_projet            tous les projets
    python manage.py profil_projet 3 --ia     demande aussi des compléments à l'IA (le texte du projet est envoyé à Groq)
"""
from django.core.management.base import BaseCommand, CommandError

from EntreprisesApp import profil_ia, profil_projet
from Projet_App.models import Projet


class Command(BaseCommand):
    help = "Affiche les domaines, compétences et technologies lus dans un projet, avec leurs preuves."

    def add_arguments(self, parser):
        parser.add_argument("projet", nargs="?", type=int, help="Numéro du projet (tous par défaut)")
        parser.add_argument("--ia", action="store_true", help="Demander aussi des compléments à l'IA (envoie le texte du projet à Groq)")

    def handle(self, *args, **options):
        if options["ia"] and not options["projet"]:
            raise CommandError("--ia s'utilise sur un seul projet : indiquez son numéro.")
        projets = Projet.objects.order_by("pk")
        if options["projet"]:
            projets = projets.filter(pk=options["projet"])
            if not projets:
                raise CommandError(f"Le projet {options['projet']} n'existe pas.")
        for projet in projets:
            self.stdout.write(self.style.MIGRATE_HEADING(f"\n{projet.pk}. {projet.nom}"))
            if options["ia"]:
                profil, message = profil_ia.enrichir(projet)
                self.stdout.write(message)
            else:
                profil = profil_projet.obtenir(projet)
            self._afficher(profil)

    def _afficher(self, profil):
        self.stdout.write(self.style.SUCCESS("Profil exploitable") if profil.suffisant
                          else self.style.WARNING("Projet trop vague pour recommander des organisations"))
        for titre, elements in (("Domaines", profil.domaines), ("Compétences", profil.competences),
                                ("Technologies", profil.technologies), ("Besoins", profil.besoins), ("Publics", profil.publics)):
            self.stdout.write(f"{titre} : {len(elements) or 'aucun élément reconnu'}")
            for e in elements:
                marque = " *" if e.get("essentielle") else ""
                origine = f" [{e['origine']}]" if "origine" in e else ""
                preuve = e["preuves"][0]
                self.stdout.write(f"  - {e['libelle']}{marque}{origine}{f" (poids {e['poids']})" if 'poids' in e else ''} — {preuve['lieu']} : « {preuve['extrait'][:110]} »")
        for texte in profil_projet.manques(profil):
            self.stdout.write(self.style.WARNING(f"  ! {texte}"))
