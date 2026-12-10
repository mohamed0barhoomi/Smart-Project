"""
Répare une base qui contient l'ANCIENNE version d'Estimation_App (résumé / coût / délai, une estimation par projet).

Pourquoi : l'ancienne et la nouvelle version ont toutes les deux une migration « 0001_initial ». Une base qui a appliqué
l'ancienne croit déjà avoir la nouvelle, et `migrate` échoue ensuite sur 0002_generation_automatique.

Ce que fait la commande (seulement si l'ancienne table est détectée) :
    1. supprime les tables d'Estimation_App (les anciennes estimations sont perdues : elles sont régénérées
       automatiquement par la nouvelle version à la prochaine visite de la page Estimation) ;
    2. efface l'historique des migrations d'Estimation_App ;
    3. relance `migrate Estimation_App`.
Sur une base déjà à jour, ou neuve, elle ne fait rien.

Usage :  python manage.py reparer_estimation
"""
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connection, transaction

TABLE_ESTIMATION = "Estimation_App_estimation"
TABLE_RECLAMATION = "Estimation_App_reclamation"


class Command(BaseCommand):
    help = "Remplace l'ancienne table d'estimation par la nouvelle (Use Case Points) si besoin."

    def handle(self, *args, **options):
        tables = connection.introspection.table_names()
        if TABLE_ESTIMATION not in tables:
            self.stdout.write("Aucune table d'estimation : rien à réparer. Lancez simplement `migrate`.")
            return
        with connection.cursor() as curseur:
            colonnes = {c.name for c in connection.introspection.get_table_description(curseur, TABLE_ESTIMATION)}
        if "taux_journalier" in colonnes or "cout" not in colonnes:
            self.stdout.write(self.style.SUCCESS("La table d'estimation est déjà la nouvelle version : rien à faire."))
            return

        with connection.cursor() as curseur:
            nb = curseur.execute(f'SELECT COUNT(*) FROM "{TABLE_ESTIMATION}"').fetchone()[0]
        with transaction.atomic():
            with connection.cursor() as curseur:
                for table in (TABLE_RECLAMATION, TABLE_ESTIMATION):
                    if table in tables:
                        curseur.execute(f'DROP TABLE "{table}"')
                curseur.execute("DELETE FROM django_migrations WHERE app = %s", ["Estimation_App"])
        self.stdout.write(f"Ancienne table supprimée ({nb} ancienne(s) estimation(s)). Application des migrations...")
        call_command("migrate", "Estimation_App", verbosity=1)
        self.stdout.write(self.style.SUCCESS("Estimation_App est à jour."))
