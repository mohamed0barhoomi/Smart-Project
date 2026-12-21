import json

from django import forms

from ai import modele_diagramme

from .models import Diagramme


class DiagrammeForm(forms.ModelForm):
    # Modèle JSON de l'éditeur visuel (champ caché, facultatif) : le code PlantUML est alors généré à partir de lui.
    modele_json = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Diagramme
        fields = ["type_diagramme", "titre", "code_plantuml"]
        widgets = {
            # id="editeur" : utilisé par le petit script d'aperçu en direct dans le template
            "code_plantuml": forms.Textarea(attrs={"rows": 18, "id": "editeur", "spellcheck": "false"}),
            "titre": forms.TextInput(attrs={"placeholder": "Diagramme sans titre"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["code_plantuml"].required = False      # vérifié dans clean() : peut venir du modèle visuel
        self.modele = None

    def clean(self):
        donnees = super().clean()
        brut = (donnees.get("modele_json") or "").strip()
        if brut:
            try:
                type_d = donnees.get("type_diagramme") or "classe"
                self.modele = modele_diagramme.valider(json.loads(brut), "classe" if type_d == "classe" else "usecase")
                donnees["code_plantuml"] = modele_diagramme.vers_plantuml(self.modele)
                self.modele = self.modele.model_dump(exclude_none=True)
            except (ValueError, modele_diagramme.ModeleInvalide) as e:
                self.add_error(None, f"Modèle du diagramme invalide : {e}")
        elif "code_plantuml" not in self.errors and not donnees.get("code_plantuml"):
            self.add_error("code_plantuml", "Ce champ est obligatoire.")
        return donnees

    def save(self, commit=True):
        self.instance.modele = self.modele
        return super().save(commit)

    def clean_code_plantuml(self):
        code = (self.cleaned_data.get("code_plantuml") or "").strip()
        if not code:
            return code
        # Un code PlantUML valide commence par @startuml et finit par @enduml
        if not code.startswith("@startuml"):
            raise forms.ValidationError("Le code doit commencer par @startuml.")
        if not code.endswith("@enduml"):
            raise forms.ValidationError("Le code doit se terminer par @enduml.")
        return code
