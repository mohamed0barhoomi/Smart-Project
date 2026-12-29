"""Clés de détection des doublons, et capacités recopiées dans leur source (elles sont désormais calculées depuis les sources)."""
from django.db import migrations, models

from EntreprisesApp import normalisation


def remplir(apps, schema_editor):
    Entreprise = apps.get_model("EntreprisesApp", "Entreprise")
    Capacite = apps.get_model("EntreprisesApp", "CapaciteEntreprise")
    for e in Entreprise.objects.all():
        Entreprise.objects.filter(pk=e.pk).update(cle_nom=normalisation.cle_nom(e.nom), domaine=normalisation.domaine(e.site_web))
    for c in Capacite.objects.exclude(source=None).select_related("source").order_by("pk"):
        source = apps.get_model("EntreprisesApp", "SourceEntreprise").objects.get(pk=c.source_id)
        source.champs.setdefault("capacites", []).append(
            {"type": c.type_capacite, "libelle": c.libelle, "preuve": c.preuve, "extrait": c.extrait})
        source.save()


def vider(apps, schema_editor):
    for source in apps.get_model("EntreprisesApp", "SourceEntreprise").objects.all():
        source.champs.pop("capacites", None)             # les lignes CapaciteEntreprise existent toujours
        source.champs.pop("capacites_exclues", None)
        source.save()


class Migration(migrations.Migration):

    dependencies = [("EntreprisesApp", "0005_retrait_ancien_systeme")]

    operations = [
        migrations.AddField("entreprise", "cle_nom", models.CharField(max_length=255, editable=False, db_index=True, default=""), preserve_default=False),
        migrations.AddField("entreprise", "domaine", models.CharField(max_length=255, editable=False, db_index=True, default=""), preserve_default=False),
        migrations.RunPython(remplir, vider),
    ]
