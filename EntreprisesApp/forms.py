from django import forms

from .models import Entreprise, ProfilRecommandation


class EntrepriseForm(forms.ModelForm):
    class Meta:
        model = Entreprise
        fields = ["nom", "secteur", "competences", "localisation", "type_opportunite", "description", "site_web"]
        widgets = {
            "competences": forms.Textarea(attrs={"rows": 2}),
            "description": forms.Textarea(attrs={"rows": 4}),
            "site_web": forms.URLInput(attrs={"placeholder": "https://exemple.com"}),
        }

    def clean_nom(self):
        # unique=True sur le modèle vérifie déjà le doublon, en excluant l'entreprise modifiée.
        return self.cleaned_data["nom"].strip()

class ProfilRecommandationForm(forms.ModelForm):
    """Page « Mes préférences » : tous les champs sont facultatifs."""

    class Meta:
        model = ProfilRecommandation
        fields = ["competences", "secteur_prefere", "localisation_preferee", "type_opportunite_prefere"]
        widgets = {
            "competences": forms.Textarea(attrs={"rows": 2, "placeholder": "Python, Django, SQL"}),
            "secteur_prefere": forms.TextInput(attrs={"placeholder": "Ex. : Informatique"}),
            "localisation_preferee": forms.TextInput(attrs={"placeholder": "Ex. : Tunis"}),
        }

    def clean_competences(self):
        # Même format que Entreprise.competences : « A, B, C » sans éléments vides.
        brut = self.cleaned_data.get("competences", "")
        return ", ".join(c.strip() for c in brut.replace(";", ",").split(",") if c.strip())
