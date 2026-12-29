"""Étape 2/3 : reprend les données existantes dans le nouveau modèle, sans rien inventer.

- chaque compétence en texte libre devient une technologie « Déclarée, non vérifiée » ;
- chaque entreprise reçoit une source « Saisie par un administrateur », SAUF les entreprises fictives « [DÉMO] » :
  sans source, elles ne peuvent pas passer pour des données réelles (voir la commande purger_entreprises_demo).
Le type d'opportunité (stage, emploi...) n'a pas d'équivalent : il n'est pas repris.
"""
from django.db import migrations

# Fonctions de normalisation seulement (aucun modèle) : mêmes clés que celles calculées par l'application
from EntreprisesApp.correspondance import canonique, decouper, normaliser, normaliser_nom


def _cle(libelle):
    simple = normaliser_nom(libelle)
    return canonique(normaliser(libelle)) if simple.isascii() else simple


def reprendre(apps, schema_editor):
    Entreprise = apps.get_model("EntreprisesApp", "Entreprise")
    Source = apps.get_model("EntreprisesApp", "SourceEntreprise")
    Capacite = apps.get_model("EntreprisesApp", "CapaciteEntreprise")
    for e in Entreprise.objects.all():
        Entreprise.objects.filter(pk=e.pk).update(nom_normalise=normaliser_nom(e.nom))
        source = None
        if not e.description.startswith("[DÉMO]"):
            champs = {c: getattr(e, c) for c in ("nom", "secteur", "ville", "description", "site_web") if getattr(e, c)}
            source = Source.objects.create(entreprise=e, source="saisie_manuelle", champs=champs, date_collecte=e.date_creation)
        for libelle in decouper(e.competences):
            Capacite.objects.get_or_create(
                entreprise=e, type_capacite="TECHNOLOGIE", libelle_normalise=_cle(libelle)[:200],
                defaults={"libelle": libelle[:200], "preuve": "DECLAREE", "source": source})


def restaurer(apps, schema_editor):
    Entreprise = apps.get_model("EntreprisesApp", "Entreprise")
    Capacite = apps.get_model("EntreprisesApp", "CapaciteEntreprise")
    for e in Entreprise.objects.all():
        libelles = Capacite.objects.filter(entreprise=e, type_capacite="TECHNOLOGIE").order_by("pk").values_list("libelle", flat=True)
        Entreprise.objects.filter(pk=e.pk).update(competences=", ".join(libelles))


class Migration(migrations.Migration):

    dependencies = [("EntreprisesApp", "0003_organisations_et_provenance")]

    operations = [migrations.RunPython(reprendre, restaurer)]
