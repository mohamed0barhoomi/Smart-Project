from django import forms

from .models import Reclamation

# L'estimation n'a plus de formulaire : elle est générée automatiquement par l'IA (voir taches.py).


class ReclamationForm(forms.ModelForm):
    class Meta:
        model = Reclamation
        fields = ["objet", "description"]
        labels = {"objet": "Objet de la réclamation"}
        widgets = {
            "objet": forms.TextInput(attrs={"placeholder": "Ex. : L'estimation ne se met pas à jour"}),
            "description": forms.Textarea(attrs={"rows": 7, "placeholder": "Décrivez le problème : ce que vous faisiez, "
                                                                           "ce qui s'est passé, ce que vous attendiez."}),
        }
