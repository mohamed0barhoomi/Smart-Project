"""Étape 1/3 de la refonte : ajoute les nouveaux champs et tables, sans rien supprimer.

« localisation » est renommé en « ville » (données conservées). Les anciens champs reçoivent une valeur par défaut
pour que la refonte reste réversible.
"""
import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("EntreprisesApp", "0002_profilrecommandation")]

    operations = [
        migrations.AlterField("entreprise", "competences", models.TextField("compétences", blank=True, default="")),
        migrations.AlterField("entreprise", "type_opportunite", models.CharField("type d'opportunité", max_length=20, blank=True, default="")),
        migrations.RenameField("entreprise", "localisation", "ville"),
        migrations.AlterField("entreprise", "ville", models.CharField("ville", max_length=100, blank=True)),
        migrations.AlterField("entreprise", "nom", models.CharField("nom", max_length=255)),
        migrations.AlterField("entreprise", "secteur", models.CharField("secteur", max_length=100, blank=True)),
        migrations.AlterField("entreprise", "site_web", models.URLField("site web", max_length=500, blank=True)),
        migrations.AddField("entreprise", "nom_normalise", models.CharField(max_length=255, editable=False, db_index=True, default=""), preserve_default=False),
        migrations.AddField("entreprise", "autres_noms", models.JSONField("autres noms", default=list, blank=True)),
        migrations.AddField("entreprise", "type_organisation", models.CharField("type d'organisation", max_length=20, blank=True, default="", choices=[
            ("ENTREPRISE", "Entreprise"),
            ("ENSEIGNEMENT", "Établissement d'enseignement"),
            ("RECHERCHE", "Centre de recherche"),
            ("INVESTISSEUR", "Fonds ou société d'investissement"),
            ("INCUBATEUR", "Incubateur, accélérateur ou pépinière"),
            ("PUBLIC", "Organisme public"),
            ("ASSOCIATION", "Association ou ONG")]), preserve_default=False),
        migrations.AddField("entreprise", "effectif", models.CharField("effectif", max_length=50, blank=True, default="", help_text="Seulement si une source l'indique."), preserve_default=False),
        migrations.AddField("entreprise", "logo_url", models.URLField("logo", max_length=500, blank=True, default=""), preserve_default=False),
        migrations.AddField("entreprise", "pays", models.CharField("pays", max_length=2, blank=True, db_index=True, default="", validators=[
            django.core.validators.RegexValidator("^[A-Z]{2}$", "Code pays ISO à deux lettres (ex. : TN).")]), preserve_default=False),
        migrations.AddField("entreprise", "adresse", models.CharField("adresse", max_length=255, blank=True, default=""), preserve_default=False),
        migrations.AddField("entreprise", "lei", models.CharField("LEI", max_length=20, blank=True, default=""), preserve_default=False),
        migrations.AddField("entreprise", "wikidata_id", models.CharField("identifiant Wikidata", max_length=20, blank=True, default=""), preserve_default=False),
        migrations.AddField("entreprise", "ror_id", models.CharField("identifiant ROR", max_length=20, blank=True, default=""), preserve_default=False),
        migrations.AddField("entreprise", "identifiant_legal", models.CharField("identifiant légal", max_length=50, blank=True, default="", help_text="Numéro au registre du commerce du pays."), preserve_default=False),
        migrations.AddField("entreprise", "statut_verification", models.CharField("vérification", max_length=15, default="NON_VERIFIEE", choices=[
            ("NON_VERIFIEE", "Non vérifiée"), ("VERIFIEE", "Vérifiée")])),
        migrations.AddField("entreprise", "date_verification", models.DateTimeField("vérifiée le", null=True, blank=True)),
        migrations.AddField("entreprise", "date_modification", models.DateTimeField("modifiée le", auto_now=True)),
        migrations.CreateModel(
            name="SourceEntreprise",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("source", models.CharField("source", max_length=20, choices=[
                    ("wikidata", "Wikidata"),
                    ("gleif", "GLEIF (LEI)"),
                    ("ror", "ROR"),
                    ("data_gov_tn", "Données ouvertes tunisiennes (data.gov.tn)"),
                    ("opencorporates", "OpenCorporates"),
                    ("site_officiel", "Site officiel"),
                    ("fichier", "Fichier importé"),
                    ("saisie_manuelle", "Saisie par un administrateur")])),
                ("identifiant_externe", models.CharField("identifiant dans la source", max_length=255, blank=True)),
                ("url", models.URLField("adresse", max_length=500, blank=True)),
                ("licence", models.CharField("licence", max_length=100, blank=True)),
                ("champs", models.JSONField("champs fournis", default=dict, blank=True)),
                ("date_collecte", models.DateTimeField("collectée le")),
                ("entreprise", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="sources", to="EntreprisesApp.entreprise")),
            ],
            options={"verbose_name": "source", "ordering": ["source", "pk"]},
        ),
        migrations.CreateModel(
            name="CapaciteEntreprise",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("type_capacite", models.CharField("type", max_length=12, choices=[
                    ("SERVICE", "Service"), ("TECHNOLOGIE", "Technologie"), ("PRODUIT", "Produit")])),
                ("libelle", models.CharField("libellé", max_length=200)),
                ("libelle_normalise", models.CharField(max_length=200, editable=False, db_index=True)),
                ("preuve", models.CharField("niveau de preuve", max_length=10, default="DECLAREE", choices=[
                    ("VERIFIEE", "Vérifiée"), ("DECLAREE", "Déclarée, non vérifiée"), ("DEDUITE", "Déduite par l'IA")])),
                ("extrait", models.TextField("extrait de la source", blank=True)),
                ("date_ajout", models.DateTimeField("ajoutée le", auto_now_add=True)),
                ("entreprise", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="capacites", to="EntreprisesApp.entreprise")),
                ("source", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="capacites", to="EntreprisesApp.sourceentreprise")),
            ],
            options={"verbose_name": "capacité", "ordering": ["type_capacite", "libelle"]},
        ),
        migrations.AddIndex("entreprise", models.Index(fields=["type_organisation", "pays"], name="entreprise_type_pays_idx")),
        migrations.AddConstraint("entreprise", models.UniqueConstraint(
            fields=["nom", "pays"], name="entreprise_nom_pays_unique",
            violation_error_message="Une entreprise porte déjà ce nom dans ce pays.")),
        migrations.AddConstraint("entreprise", models.UniqueConstraint(
            fields=["lei"], condition=~models.Q(lei=""), name="entreprise_lei_unique")),
        migrations.AddConstraint("entreprise", models.UniqueConstraint(
            fields=["wikidata_id"], condition=~models.Q(wikidata_id=""), name="entreprise_wikidata_unique")),
        migrations.AddConstraint("entreprise", models.UniqueConstraint(
            fields=["ror_id"], condition=~models.Q(ror_id=""), name="entreprise_ror_unique")),
        migrations.AddConstraint("sourceentreprise", models.UniqueConstraint(
            fields=["entreprise", "source", "identifiant_externe"], name="source_entreprise_unique")),
        migrations.AddIndex("sourceentreprise", models.Index(fields=["source", "identifiant_externe"], name="source_identifiant_idx")),
        migrations.AddConstraint("capaciteentreprise", models.UniqueConstraint(
            fields=["entreprise", "type_capacite", "libelle_normalise"], name="capacite_unique")),
    ]
