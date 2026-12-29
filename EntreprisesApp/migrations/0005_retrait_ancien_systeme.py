"""Étape 3/3 : retire l'ancien système (compétences en texte libre, type d'opportunité, préférences des utilisateurs)."""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [("EntreprisesApp", "0004_reprise_des_donnees")]

    operations = [
        migrations.RemoveField("entreprise", "competences"),
        migrations.RemoveField("entreprise", "type_opportunite"),
        migrations.DeleteModel("ProfilRecommandation"),
    ]
