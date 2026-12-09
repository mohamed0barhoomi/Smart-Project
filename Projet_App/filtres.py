"""
Outils partagés par la recherche et les filtres (projets, besoins, recherche globale).

Tout est calculé côté base de données : on construit un QuerySet filtré,
jamais de filtrage de grosses listes en Python ou en JavaScript.
"""
from datetime import datetime, time, timedelta

from django import forms
from django.core.paginator import Paginator
from django.utils import timezone

PERIODE_CHOICES = [
    ("", "Toutes les dates"),
    ("aujourdhui", "Aujourd'hui"),
    ("7j", "7 derniers jours"),
    ("mois", "Ce mois"),
]


class FiltreDatesMixin(forms.Form):
    """Champs « plage de dates » + raccourcis, réutilisés par les formulaires de filtre."""

    periode = forms.ChoiceField(choices=PERIODE_CHOICES, required=False)
    du = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    au = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))

    def clean(self):
        donnees = super().clean()
        du, au = donnees.get("du"), donnees.get("au")
        if du and au and du > au:
            self.add_error("au", "La date de fin précède la date de début.")
            donnees["du"] = donnees["au"] = None
        return donnees

    def bornes_dates(self):
        """Renvoie (debut, fin) : datetimes aware, bornes incluses côté début, exclues côté fin."""
        d = self.cleaned_data
        aujourdhui = timezone.localdate()
        du, au = d.get("du"), d.get("au")
        periode = d.get("periode")
        if periode == "aujourdhui":
            du, au = aujourdhui, aujourdhui
        elif periode == "7j":
            du, au = aujourdhui - timedelta(days=6), aujourdhui
        elif periode == "mois":
            du, au = aujourdhui.replace(day=1), aujourdhui
        debut = _minuit(du) if du else None
        fin = _minuit(au + timedelta(days=1)) if au else None
        return debut, fin


def _minuit(jour):
    return timezone.make_aware(datetime.combine(jour, time.min))


def filtrer_par_dates(qs, champ, debut, fin):
    if debut:
        qs = qs.filter(**{f"{champ}__gte": debut})
    if fin:
        qs = qs.filter(**{f"{champ}__lt": fin})
    return qs


def trier(qs, cle, autorises, defaut=None):
    """Applique un tri choisi parmi `autorises` (dict clé -> champs de tri). Ignore les clés inconnues."""
    champs = autorises.get(cle)
    if champs:
        return qs.order_by(*champs)
    return qs.order_by(*defaut) if defaut else qs


def paginer(request, qs, par_page=20):
    """Renvoie (page, paginator). Un numéro de page invalide donne la première/dernière page."""
    paginator = Paginator(qs, par_page)
    return paginator.get_page(request.GET.get("page")), paginator


class PaginationTolerante:
    """Mixin pour ListView : un numéro de page invalide ou hors limites affiche la dernière/première page
    au lieu d'une erreur 404 (utile quand on recharge une URL partagée après suppression d'éléments)."""

    def paginate_queryset(self, queryset, page_size):
        paginator = self.get_paginator(queryset, page_size)
        page = paginator.get_page(self.request.GET.get("page"))
        return paginator, page, page.object_list, page.has_other_pages()


# ---------------------------------------------------------------------------------------------------------------------
# Recherche instantanée : le navigateur (fetch) demande la même URL avec l'en-tête « X-Fragment: 1 » et ne reçoit que
# le fragment HTML des résultats. Sans JavaScript, le formulaire GET classique renvoie la page complète.
# ---------------------------------------------------------------------------------------------------------------------
def est_fragment(request):
    return request.headers.get("X-Fragment") == "1"


class FragmentMixin:
    """Vue (ListView / TemplateView) : renvoie `fragment_template_name` quand le navigateur demande seulement les résultats."""

    fragment_template_name = None

    def get_template_names(self):
        if est_fragment(self.request) and self.fragment_template_name:
            return [self.fragment_template_name]
        return super().get_template_names()

    def render_to_response(self, context, **kwargs):
        reponse = super().render_to_response(context, **kwargs)
        reponse["Vary"] = "X-Fragment"            # le même URL donne deux contenus : ne pas les mélanger dans un cache
        return reponse


def construire_chips(request, filtre, champs, garder=()):
    """Pastilles des filtres actifs (hors mot-clé principal) + lien « Tout effacer ».

    champs : liste de (nom du champ, libellé). Chaque pastille porte l'URL sans ce filtre (le lien marche sans JavaScript).
    garder : paramètres conservés par « Tout effacer » (ex. l'onglet de type)."""
    d = filtre.donnees()
    chips = []
    for nom, libelle in champs:
        valeur = d.get(nom)
        if not valeur:
            continue
        champ = filtre.fields[nom]
        if hasattr(champ, "choices"):
            affiche = dict(champ.choices).get(valeur, valeur)
        elif hasattr(valeur, "strftime"):
            affiche = valeur.strftime("%d/%m/%Y")
        else:
            affiche = valeur
        params = request.GET.copy()
        params.pop(nom, None)
        params.pop("page", None)
        texte = params.urlencode()
        chips.append({"nom": nom, "libelle": libelle, "valeur": affiche, "url": f"?{texte}" if texte else request.path})
    efface = {k: request.GET[k] for k in garder if request.GET.get(k)}
    from urllib.parse import urlencode
    url_effacer = f"?{urlencode(efface)}" if efface else request.path
    return chips, url_effacer


class TiroirFormMixin:
    """Création / modification dans un tiroir : avec « X-Fragment: 1 », la vue renvoie le formulaire seul
    et, en cas de succès, {"ok": true, "redirect": url} (les messages Django restent en session pour la page suivante).
    Sans l'en-tête, la page complète classique est servie (repli sans JavaScript)."""

    fragment_template_name = "partials/_tiroir_form.html"
    titre_tiroir = ""
    libelle_envoi = "Enregistrer"

    def get_template_names(self):
        if est_fragment(self.request):
            return [self.fragment_template_name]
        return super().get_template_names()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(titre_tiroir=self.titre_tiroir, libelle_envoi=self.libelle_envoi)
        return context

    def form_valid(self, form):
        reponse = super().form_valid(form)
        if est_fragment(self.request):
            from django.http import JsonResponse
            return JsonResponse({"ok": True, "redirect": reponse.url})
        return reponse


class SuppressionAjaxMixin:
    """Suppression demandée par fetch (le client propose « Annuler » avant d'envoyer) : réponse JSON, pas de redirection."""

    def form_valid(self, form):
        if self.request.headers.get("X-Requested-With") == "XMLHttpRequest":
            from django.http import JsonResponse
            self.object.delete()
            return JsonResponse({"ok": True})
        return super().form_valid(form)
