"""Filtres de la liste des projets : nom / description, date de création, tri. (Les anciens paramètres contenu/type/categorie sont ignorés.)"""
from django import forms
from django.db.models import Q

from .filtres import FiltreDatesMixin, filtrer_par_dates, trier

TRI_PROJETS = {
    "date": ("created_at",),
    "-date": ("-created_at",),
    "nom": ("nom",),
    "-nom": ("-nom",),
    "modif": ("updated_at",),
    "-modif": ("-updated_at",),
}
TRI_CHOICES = [
    ("", "Dernière modification"),
    ("-date", "Plus récents"),
    ("date", "Plus anciens"),
    ("nom", "Nom A→Z"),
    ("-nom", "Nom Z→A"),
]


class ProjetFiltreForm(FiltreDatesMixin, forms.Form):
    q = forms.CharField(required=False, max_length=200)                 # nom / description du projet
    tri = forms.ChoiceField(choices=TRI_CHOICES, required=False)

    def donnees(self):
        self.is_valid()
        return {k: v for k, v in self.cleaned_data.items() if v}

    def filtre_actif(self):
        d = self.donnees()
        return any(d.get(k) for k in ("q", "periode", "du", "au"))


def filtrer_projets(qs, form):
    d = form.donnees()
    for mot in d.get("q", "").split():
        qs = qs.filter(Q(nom__icontains=mot) | Q(description__icontains=mot))
    debut, fin = form.bornes_dates()
    qs = filtrer_par_dates(qs, "created_at", debut, fin)

    return trier(qs, d.get("tri"), TRI_PROJETS, defaut=("-updated_at",))

