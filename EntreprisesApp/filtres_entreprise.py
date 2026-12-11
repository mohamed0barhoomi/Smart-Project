"""
Formulaire de recherche multicritère des entreprises (US 14, 17 et 18).

Tous les critères sont facultatifs : un champ vide est ignoré. Les valeurs saisies servent
de FILTRES ; elles servent aussi de référence au score de pertinence (voir scoring.py),
à la place de la préférence du profil pour le même critère.
"""
from django import forms

from .models import Entreprise
from .scoring import decouper_competences


class EntrepriseRechercheForm(forms.Form):
    # 14.6 Compétences
    competences = forms.CharField(
        label="Compétences", required=False, max_length=500,
        widget=forms.TextInput(attrs={"placeholder": "Ex. : Python, Django, SQL"}),
        help_text="Séparées par des virgules. Synonymes et compétences proches sont reconnus.",
    )
    # 14.3 Secteur
    secteur = forms.CharField(
        label="Secteur", required=False, max_length=100,
        widget=forms.TextInput(attrs={"placeholder": "Ex. : Informatique", "list": "liste-secteurs"}),
    )
    # 14.4 Localisation
    localisation = forms.CharField(
        label="Localisation", required=False, max_length=100,
        widget=forms.TextInput(attrs={"placeholder": "Ex. : Tunis", "list": "liste-localisations"}),
    )
    # 14.5 Type d'opportunité
    type_opportunite = forms.ChoiceField(
        label="Type d'opportunité", required=False,
        choices=[("", "Tous les types")] + Entreprise.TYPES_OPPORTUNITE,
    )
    # 17.1 Score minimum (curseur)
    score_min = forms.IntegerField(
        label="Score minimum", required=False, min_value=0, max_value=100, initial=0,
        widget=forms.NumberInput(attrs={"type": "range", "min": 0, "max": 100, "step": 5}),
    )

    CRITERES = ("competences", "secteur", "localisation", "type_opportunite")

    def clean_competences(self):
        return ", ".join(decouper_competences(self.cleaned_data.get("competences", "")))

    def clean_secteur(self):
        return self.cleaned_data.get("secteur", "").strip()

    def clean_localisation(self):
        return self.cleaned_data.get("localisation", "").strip()

    def criteres(self):
        """Critères valides et non vides : {nom: valeur} (les champs invalides sont ignorés)."""
        donnees = getattr(self, "cleaned_data", {})
        return {cle: donnees[cle] for cle in self.CRITERES if donnees.get(cle)}

    def liste_competences(self):
        return decouper_competences(self.criteres().get("competences", ""))

    def score_minimum(self):
        return getattr(self, "cleaned_data", {}).get("score_min") or 0
