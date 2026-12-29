from django import forms
from django.db import transaction
from django.utils import timezone

from .correspondance import decouper, normaliser_nom
from .fiches import CHAMPS
from .fusion import recalculer
from .models import CapaciteEntreprise, Entreprise, SourceEntreprise
from .pays import PAYS


class EntrepriseForm(forms.ModelForm):
    """Saisie par un administrateur. Seul le nom est obligatoire : ce qui est inconnu reste vide.

    La provenance est enregistrée comme pour un import : une source « Saisie par un administrateur » garde les valeurs
    saisies. Les services et technologies ajoutés ici sont « Déclarés, non vérifiés » ; ceux qui viennent d'une autre
    source et restent dans la liste conservent leur origine."""

    CAPACITES = {"services": CapaciteEntreprise.SERVICE, "technologies": CapaciteEntreprise.TECHNOLOGIE}

    pays = forms.ChoiceField(label="Pays", required=False,
                             choices=[("", "Non renseigné")] + sorted(PAYS.items(), key=lambda p: normaliser_nom(p[1])))
    services = forms.CharField(label="Services proposés", required=False, help_text="Séparés par des virgules.",
                               widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Développement web, Conseil"}))
    technologies = forms.CharField(label="Technologies maîtrisées", required=False, help_text="Séparées par des virgules.",
                                   widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Python, Django, SQL"}))
    source_url = forms.URLField(label="Page consultée", required=False, max_length=500, assume_scheme="https",
                                help_text="Adresse de la page où ces informations ont été trouvées.",
                                widget=forms.URLInput(attrs={"placeholder": "https://exemple.com/a-propos"}))

    class Meta:
        model = Entreprise
        fields = ["nom", "type_organisation", "secteur", "pays", "ville", "adresse", "site_web", "effectif",
                  "description", "statut_verification"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "site_web": forms.URLInput(attrs={"placeholder": "https://exemple.com"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["type_organisation"].choices = [("", "Non renseigné")] + Entreprise.TYPES_ORGANISATION
        if self.instance.pk:
            for champ, type_ in self.CAPACITES.items():
                self.initial[champ] = ", ".join(c.libelle for c in self.instance.capacites.all() if c.type_capacite == type_)
            source = self._source_manuelle()
            self.initial["source_url"] = source.url if source else ""

    def _source_manuelle(self):
        return self.instance.sources.filter(source=SourceEntreprise.SAISIE_MANUELLE).first()

    def _clean_liste(self, champ):
        libelles = decouper(self.cleaned_data.get(champ, ""))
        if any(len(libelle) > 200 for libelle in libelles):
            raise forms.ValidationError("Chaque élément est limité à 200 caractères : séparez-les par des virgules.")
        return libelles

    def clean_services(self):
        return self._clean_liste("services")

    def clean_technologies(self):
        return self._clean_liste("technologies")

    def clean(self):
        donnees = super().clean()
        if donnees.get("statut_verification") == Entreprise.VERIFIEE and not donnees.get("source_url"):
            self.add_error("source_url", "Indiquez la page consultée pour marquer cette fiche comme vérifiée.")
        # Même nom à la casse et aux accents près, dans le même pays
        nom = donnees.get("nom")
        if nom and "pays" in donnees:
            homonymes = Entreprise.objects.filter(nom_normalise=normaliser_nom(nom), pays=donnees["pays"])
            if homonymes.exclude(pk=self.instance.pk).exists():
                self.add_error("nom", "Une entreprise porte déjà ce nom dans ce pays.")
        return donnees

    @transaction.atomic
    def save(self, commit=True):
        if not commit:
            raise ValueError("EntrepriseForm enregistre aussi la source et les capacités : commit=False est impossible.")
        statut = self.cleaned_data["statut_verification"]
        entreprise = super().save()

        source = self._source_manuelle()
        if source is None or self.changed_data:
            source = source or SourceEntreprise(entreprise=entreprise, source=SourceEntreprise.SAISIE_MANUELLE, champs={})
            # Seulement ce que l'administrateur a saisi : le reste vient des autres sources
            source.champs = {**source.champs, **{c: self.cleaned_data[c] for c in self.changed_data if c in CHAMPS},
                             **self._capacites_saisies(source.champs)}
            if "statut_verification" in self.changed_data or ("source_url" in self.changed_data and statut == Entreprise.VERIFIEE):
                source.champs.update(fiabilite=statut, verifiee_le=timezone.localdate().isoformat())
            source.url = self.cleaned_data["source_url"]
            source.date_collecte = timezone.now()
            source.save()

        recalculer(entreprise)
        return entreprise

    def _capacites_saisies(self, champs):
        """Traduit les listes du formulaire : ajouts, retraits, et exclusion de ce qu'une autre source propose à tort."""
        cle = CapaciteEntreprise.cle
        saisies = {(c["type"], cle(c["libelle"])): c for c in champs.get("capacites", [])}
        exclues = {tuple(x) for x in champs.get("capacites_exclues", [])}
        for champ, type_ in self.CAPACITES.items():
            voulues = {(type_, cle(libelle)): libelle for libelle in self.cleaned_data[champ]}
            existantes = set(self.instance.capacites.filter(type_capacite=type_).values_list("type_capacite", "libelle_normalise"))
            for retiree in existantes - set(voulues):
                saisies.pop(retiree, None)
                exclues.add(retiree)
            for k, libelle in voulues.items():
                exclues.discard(k)
                if k not in existantes:
                    saisies[k] = {"type": type_, "libelle": libelle, "preuve": CapaciteEntreprise.DECLAREE, "extrait": ""}
        return {"capacites": list(saisies.values()), "capacites_exclues": sorted(map(list, exclues))}
