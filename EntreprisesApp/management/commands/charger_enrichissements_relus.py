"""
Reprend dans une base neuve les enrichissements déjà relus (voir EntreprisesApp/enrichissements_relus.py).

    python manage.py charger_enrichissements_relus             les ajoute ; n'écrase rien, relancer n'écrit rien
    python manage.py charger_enrichissements_relus --exporter  met à jour le fichier du dépôt à partir de cette base
"""
import json

from django.core.management.base import BaseCommand

from EntreprisesApp import enrichissements_relus as relus


class Command(BaseCommand):
    help = "Charge (ou exporte) les capacités, présentations et adresses déjà relues."

    def add_arguments(self, parser):
        parser.add_argument("--exporter", action="store_true", help="Écrire le fichier à partir de la base, sans rien changer en base")

    def handle(self, *args, **options):
        if options["exporter"]:
            organisations = relus.exporter()
            relus.FICHIER.write_text(json.dumps(organisations, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            self.stdout.write(self.style.SUCCESS(f"{len(organisations)} organisation(s), {sum(len(o['sources']) for o in organisations)} source(s) dans {relus.FICHIER.name}"))
            return
        r = relus.charger()
        if r["absentes"]:
            self.stdout.write(self.style.WARNING(f"{len(r['absentes'])} organisation(s) introuvable(s) : {', '.join(r['absentes'][:20])}"))
        self.stdout.write(self.style.SUCCESS(f"{r['ajoutees']} source(s) ajoutée(s), {r['deja']} déjà en base, {r['ignorees']} ignorée(s), {r['corrigees']} description(s) corrigée(s), {r['signales']} site(s) signalé(s)"))
