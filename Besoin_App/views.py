import json

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.views import View
from django.db.models import Count, Q
from django.urls import reverse
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from Projet_App.filtres import FragmentMixin, PaginationTolerante, SuppressionAjaxMixin, TiroirFormMixin, construire_chips
from Projet_App.mixins import ProjetCourantMixin

from .filtres import BesoinFiltreForm, filtrer_besoins
from .forms import BesoinForm
from .models import Besoin


class BesoinMixin(ProjetCourantMixin):
    model = Besoin
    onglet = "besoins"

    def get_success_url(self):
        return reverse("besoin_list", args=[self.projet.pk])


class BesoinListView(FragmentMixin, PaginationTolerante, BesoinMixin, ListView):
    template_name = "besoin/besoin_list.html"
    fragment_template_name = "besoin/_besoins_resultats.html"
    context_object_name = "besoins"
    paginate_by = 20

    def get_queryset(self):
        qs = super().get_queryset()
        # Filtres combinables dans l'URL : ?q=...&type=NF&categorie=securite&tri=-date
        self.filtre = BesoinFiltreForm(self.request.GET)
        return filtrer_besoins(qs, self.filtre)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["filtre"] = self.filtre
        context["filtre_type"] = self.filtre.donnees().get("type", "")
        context["filtre_actif"] = self.filtre.filtre_actif()
        # l'onglet « type » est conservé par « Tout effacer » : c'est une navigation, pas un filtre secondaire
        champs_chips = [("priorite", "Priorité")] if context["filtre_type"] == "F" else [("categorie", "Catégorie"), ("priorite", "Priorité")]
        context["chips"], context["url_effacer"] = construire_chips(
            self.request, self.filtre, champs_chips,
            garder=("type",))
        tous = Besoin.objects.filter(projet=self.projet)
        # Un seul aller-retour SQL pour les trois compteurs
        compteurs = tous.aggregate(
            total=Count("pk"),
            f=Count("pk", filter=Q(type_besoin="F")),
            nf=Count("pk", filter=Q(type_besoin="NF")),
        )
        context["nb_total"], context["nb_f"], context["nb_nf"] = compteurs["total"], compteurs["f"], compteurs["nf"]
        # Listes de choix pour l'édition inline (sérialisées en JSON dans des attributs data-choix)
        context["choix_priorite"] = json.dumps(Besoin.PRIORITE_CHOICES)
        context["choix_moscow"] = json.dumps(Besoin.MOSCOW_CHOICES)
        context["choix_categorie"] = json.dumps([c for c in Besoin.CATEGORIE_CHOICES if c[0]])
        return context


class BesoinDetailView(BesoinMixin, DetailView):
    template_name = "besoin/besoin_detail.html"
    context_object_name = "besoin"


class BesoinCreateView(TiroirFormMixin, BesoinMixin, CreateView):
    titre_tiroir = "Nouveau besoin"

    form_class = BesoinForm
    template_name = "besoin/besoin_form.html"

    def get_initial(self):
        # Pré-remplir le type si on vient de ?type=NF
        return {"type_besoin": self.request.GET.get("type", "F")}

    def form_valid(self, form):
        form.instance.projet = self.projet
        form.instance.source = "manuel"
        messages.success(self.request, "Besoin ajouté.")
        return super().form_valid(form)


class BesoinUpdateView(TiroirFormMixin, BesoinMixin, UpdateView):
    @property
    def titre_tiroir(self):
        return f"Modifier {self.object.code}"

    form_class = BesoinForm
    template_name = "besoin/besoin_form.html"

    def form_valid(self, form):
        messages.success(self.request, "Besoin modifié.")
        return super().form_valid(form)


class BesoinDeleteView(SuppressionAjaxMixin, BesoinMixin, DeleteView):
    template_name = "besoin/besoin_confirm_delete.html"
    context_object_name = "besoin"

    def form_valid(self, form):
        messages.success(self.request, "Besoin supprimé.")
        return super().form_valid(form)


class BesoinEditionInlineView(BesoinMixin, View):
    """Modification rapide d'UN champ d'un besoin depuis la liste (POST JSON {champ, valeur}).
    Les règles du formulaire complet s'appliquent (titre >= 5 caractères, catégorie obligatoire pour un BNF...)."""

    CHAMPS = ("titre", "description", "priorite", "priorite_moscow", "categorie")

    def post(self, request, *args, **kwargs):
        besoin = get_object_or_404(Besoin, pk=kwargs["pk"], projet=self.projet)
        try:
            donnees = json.loads(request.body or b"{}")
            champ, valeur = donnees["champ"], donnees["valeur"]
        except (ValueError, KeyError, TypeError):
            return JsonResponse({"ok": False, "erreur": "Requête invalide."}, status=400)
        if champ not in self.CHAMPS or not isinstance(valeur, str):
            return JsonResponse({"ok": False, "erreur": "Champ non modifiable."}, status=400)
        valeur = valeur.strip()
        if champ == "categorie" and besoin.type_besoin == "F":
            return JsonResponse({"ok": False, "erreur": "Un besoin fonctionnel n'a pas de catégorie."}, status=400)
        if champ == "categorie" and not valeur:
            return JsonResponse({"ok": False, "erreur": "Choisissez une catégorie pour un besoin non fonctionnel."}, status=400)
        setattr(besoin, champ, valeur)
        try:
            besoin.full_clean(exclude=["projet"])
        except ValidationError as e:
            erreurs = e.message_dict.get(champ) or sum(e.message_dict.values(), [])
            return JsonResponse({"ok": False, "erreur": " ".join(erreurs)}, status=400)
        besoin.save(update_fields=[champ, "updated_at"])
        html = render_to_string("besoin/_valeur.html", {"besoin": besoin, "champ": champ}).strip()
        return JsonResponse({"ok": True, "champ": champ, "valeur": valeur, "html": html})
