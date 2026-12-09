"""Filtres de recherche sur les besoins (utilisés par la liste d'un projet, la liste des projets et la recherche globale)."""
from django import forms
from django.db.models import Case, IntegerField, Q, Value, When

from Projet_App.filtres import FiltreDatesMixin, filtrer_par_dates, trier

from .models import Besoin

TRI_BESOINS = {
    "date": ("created_at", "pk"),
    "-date": ("-created_at", "-pk"),
    "nom": ("titre",),
    "-nom": ("-titre",),
    "modif": ("updated_at",),
    "-modif": ("-updated_at",),
    "cat": ("categorie", "titre"),
    "-cat": ("-categorie", "titre"),
    "prio": ("rang_priorite", "titre"),
    "-prio": ("-rang_priorite", "titre"),
    "moscow": ("rang_moscow", "titre"),
    "-moscow": ("-rang_moscow", "titre"),
}
TRI_CHOICES = [
    ("", "Ordre par défaut"),
    ("-date", "Plus récents"),
    ("date", "Plus anciens"),
    ("nom", "Nom A→Z"),
    ("-nom", "Nom Z→A"),
    ("-modif", "Dernière modification"),
    ("cat", "Catégorie"),
    ("prio", "Priorité (haute d'abord)"),
    ("-prio", "Priorité (basse d'abord)"),
    ("moscow", "MoSCoW (Must d'abord)"),
]


class BesoinFiltreForm(forms.Form):
    """Formulaire GET : un champ invalide est simplement ignoré (jamais d'erreur 500).
    Pas de filtre par date ici (liste des besoins d'un projet) ; la recherche globale ajoute les dates via BesoinFiltreDatesForm."""

    q = forms.CharField(required=False, max_length=200)
    type = forms.ChoiceField(choices=[("", "Tous"), *Besoin.TYPE_CHOICES], required=False)
    categorie = forms.ChoiceField(choices=[("", "Toutes"), *[c for c in Besoin.CATEGORIE_CHOICES if c[0]]], required=False)
    priorite = forms.ChoiceField(choices=[("", "Toutes"), *Besoin.PRIORITE_CHOICES], required=False)
    tri = forms.ChoiceField(choices=TRI_CHOICES, required=False)

    def donnees(self):
        """cleaned_data limité aux champs valides."""
        self.is_valid()
        return {k: v for k, v in self.cleaned_data.items() if v}

    def filtre_actif(self):
        d = self.donnees()
        return any(d.get(k) for k in ("q", "type", "categorie", "priorite"))


class BesoinFiltreDatesForm(FiltreDatesMixin, BesoinFiltreForm):
    """Même formulaire + plage de dates (recherche globale)."""

    def filtre_actif(self):
        d = self.donnees()
        return super().filtre_actif() or any(d.get(k) for k in ("periode", "du", "au"))


def filtrer_besoins(qs, form):
    """Applique les filtres du formulaire à un QuerySet de Besoin."""
    d = form.donnees()
    if d.get("type"):
        qs = qs.filter(type_besoin=d["type"])
    # la catégorie ne concerne que les non fonctionnels : ignorée sur l'onglet « Fonctionnels »
    if d.get("categorie") and d.get("type") != "F":
        qs = qs.filter(type_besoin="NF", categorie=d["categorie"])
    if d.get("priorite"):
        qs = qs.filter(priorite=d["priorite"])
    # Recherche plein texte : chaque mot doit apparaître dans le titre ou la description (ET logique)
    for mot in d.get("q", "").split():
        qs = qs.filter(Q(titre__icontains=mot) | Q(description__icontains=mot))
    if hasattr(form, "bornes_dates"):
        debut, fin = form.bornes_dates()
        qs = filtrer_par_dates(qs, "created_at", debut, fin)
    # rangs de tri « métier » (l'ordre alphabétique de « haute / moyenne / basse » n'aurait aucun sens)
    qs = qs.annotate(
        rang_priorite=Case(When(priorite="haute", then=Value(0)), When(priorite="moyenne", then=Value(1)), default=Value(2), output_field=IntegerField()),
        rang_moscow=Case(When(priorite_moscow="must", then=Value(0)), When(priorite_moscow="should", then=Value(1)),
                         When(priorite_moscow="could", then=Value(2)), When(priorite_moscow="wont", then=Value(3)),
                         default=Value(4), output_field=IntegerField()))
    return trier(qs, d.get("tri"), TRI_BESOINS)
