"""
Importe des organisations réelles depuis une source.

    python manage.py importer_entreprises wikidata --pays TN
    python manage.py importer_entreprises wikidata --domaine recrutement --limite 40
    python manage.py importer_entreprises gleif --pays TN
    python manage.py importer_entreprises ror --pays TN
    python manage.py importer_entreprises startup_tunisia --domaine ia
    python manage.py importer_entreprises data_gov_tn --domaine informatique
    python manage.py importer_entreprises fichier --fichier entreprises.csv

    --simulation   montre le résultat sans rien enregistrer
    --reprendre    continue le dernier import interrompu de cette source, avec les mêmes options
    --enrichir     complète les entreprises existantes sans en créer (ex. : gleif, qui ne donne ni secteur ni site)
    --details      affiche les conflits, les doublons possibles et les fiches écartées
"""
from django.core.management.base import BaseCommand, CommandError

from EntreprisesApp.importation import ImportInterrompu, importer, simuler
from EntreprisesApp.normalisation import code_pays
from EntreprisesApp.sources import CONNECTEURS
from EntreprisesApp.sources.base import OptionInvalide
from EntreprisesApp.sources.http import SourceIndisponible, SourceRefusee


def resume(journal):
    return ", ".join(f"{n} {cle}" for cle, n in journal.compteurs.items() if n) or "rien à importer"


class Command(BaseCommand):
    help = "Importe des organisations réelles depuis une source de données."

    def add_arguments(self, parser):
        parser.add_argument("source", choices=sorted(CONNECTEURS))
        parser.add_argument("--pays", help="Code ISO ou nom du pays (ex. : TN).")
        parser.add_argument("--domaine", help="Domaine d'activité (la liste dépend de la source).")
        parser.add_argument("--fichier", help="Chemin du fichier CSV (source « fichier »).")
        parser.add_argument("--limite", type=int, help="Nombre maximal de fiches.")
        parser.add_argument("--simulation", action="store_true")
        parser.add_argument("--reprendre", action="store_true")
        parser.add_argument("--enrichir", action="store_true")
        parser.add_argument("--details", action="store_true")

    def handle(self, *args, source, **o):
        pays = code_pays(o["pays"])
        if o["pays"] and not pays:
            raise CommandError(f"Pays inconnu : {o['pays']}")
        if o["limite"] is not None and o["limite"] < 1:
            raise CommandError("--limite doit être supérieure à 0.")
        if o["reprendre"] and (o["simulation"] or o["pays"] or o["domaine"] or o["fichier"] or o["limite"] or o["enrichir"]):
            raise CommandError("--reprendre garde les options de l'import interrompu : n'en ajoutez pas d'autres.")
        options = {c: v for c, v in (("pays", pays), ("domaine", o["domaine"]), ("fichier", o["fichier"]), ("limite", o["limite"]),
                                    ("enrichir", o["enrichir"])) if v}
        try:
            if o["simulation"]:
                journal = simuler(source, options)
            else:
                journal = importer(source, options, o["reprendre"], lambda j: self.stdout.write(f"  … {resume(j)}"))
        except (OptionInvalide, SourceIndisponible, SourceRefusee) as e:
            raise CommandError(str(e))
        except ImportInterrompu as e:
            raise CommandError(f"Import interrompu : {e} Déjà enregistré : {resume(e.journal)}. "
                               f"Pour continuer : python manage.py importer_entreprises {source} --reprendre")
        if o["details"]:
            for message in journal.messages:
                self.stdout.write(f"  {message}")
        self.stdout.write(self.style.SUCCESS(f"{'Simulation (rien enregistré)' if o['simulation'] else 'Import terminé'} : {resume(journal)}."))
