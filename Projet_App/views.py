from django import forms
from django.contrib import messages
from django.db.models import Count, Q
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, ListView, TemplateView, UpdateView

from AbonnementsApp.essai import etat_essai
from Estimation_App.models import Estimation

from Besoin_App.filtres import BesoinFiltreDatesForm, filtrer_besoins
from Besoin_App.models import Besoin
from Diagramme_App.models import Diagramme

from . import apercu
from .etapes import etape_suivante, etapes_projet
from .filtres import FragmentMixin, PaginationTolerante, SuppressionAjaxMixin, TiroirFormMixin, construire_chips, est_fragment, paginer
from .filtres_projet import ProjetFiltreForm, filtrer_projets
from .forms import ProjetForm
from .models import Projet

# LoginRequiredMixin : si l'utilisateur n'est pas connecté, il est redirigé
# vers la page de connexion (settings.LOGIN_URL). Il se place toujours en
# premier dans la liste des classes parentes.


class MesProjetsMixin(LoginRequiredMixin):
    """Mixin = petit morceau de code réutilisé par plusieurs vues.
    Ici : chaque utilisateur ne voit QUE ses propres projets."""

    model = Projet

    def get_queryset(self):
        return Projet.objects.filter(proprietaire=self.request.user)


CHAMPS_CHIPS_PROJETS = [("periode", "Période"), ("du", "Du"), ("au", "Au")]
CHAMPS_CHIPS_RECHERCHE = [("projet", "Projet"), ("type", "Type"), ("categorie", "Catégorie"), ("priorite", "Priorité"),
                          ("periode", "Période"), ("du", "Du"), ("au", "Au")]


class ProjetListView(FragmentMixin, PaginationTolerante, MesProjetsMixin, ListView):
    template_name = "projet/projet_list.html"
    fragment_template_name = "projet/_projets_resultats.html"
    context_object_name = "projets"
    paginate_by = 12

    def get_queryset(self):
        # Filtres combinables : /projets/?q=biblio&periode=7j&tri=nom
        self.filtre = ProjetFiltreForm(self.request.GET)
        # annotate : les compteurs sont calculés en SQL (pas de requête par projet dans le template)
        qs = super().get_queryset().annotate(
            nb_besoins=Count("besoins", distinct=True), nb_diagrammes=Count("diagrammes", distinct=True))
        return filtrer_projets(qs, self.filtre)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["filtre"] = self.filtre
        context["filtre_actif"] = self.filtre.filtre_actif()
        context["chips"], context["url_effacer"] = construire_chips(self.request, self.filtre, CHAMPS_CHIPS_PROJETS)
        return context


class ProjetDetailView(MesProjetsMixin, DetailView):
    template_name = "projet/projet_detail.html"
    context_object_name = "projet"

    def get_context_data(self, **kwargs):
        # On ajoute des informations en plus dans le template
        context = super().get_context_data(**kwargs)
        projet = self.object
        context.update(apercu.calculer(projet))
        # None si l'IA n'a pas encore produit d'estimation pour ce projet (Estimation_App)
        context["estimation"] = Estimation.objects.filter(projet=projet, etat="terminee").first()   # la plus récente
        context["onglet"] = "apercu"
        return context


class ProjetFormMixin:
    """Partagé par la création et la modification."""

    form_class = ProjetForm
    template_name = "projet/projet_form.html"

    def get_form_kwargs(self):
        # On envoie l'utilisateur au formulaire (voir ProjetForm.__init__)
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs


class ProjetCreateView(TiroirFormMixin, LoginRequiredMixin, ProjetFormMixin, CreateView):
    titre_tiroir = "Nouveau projet"
    libelle_envoi = "Créer et ouvrir le chat"

    model = Projet

    def dispatch(self, request, *args, **kwargs):
        # Essai gratuit : au-delà de 5 projets sans abonnement payé, on propose l'offre Pro
        if request.user.is_authenticated:
            essai = etat_essai(request.user)
            if essai["atteinte"]:
                if est_fragment(request):
                    return render(request, "abonnement/_limite_essai.html", {"essai": essai})
                messages.warning(request, f"Vous avez utilisé vos {essai['limite']} projets gratuits. "
                                          "Passez à l'offre Pro pour créer des projets illimités.")
                return redirect("abonnement:offres")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        # Le propriétaire n'est pas dans le formulaire : on le remplit ici.
        form.instance.proprietaire = self.request.user
        messages.success(self.request, "Projet créé. Décrivez-le maintenant dans le chat.")
        return super().form_valid(form)

    def get_success_url(self):
        # Après création, on envoie directement l'utilisateur vers le chat
        return reverse_lazy("chat", args=[self.object.pk])


class ProjetUpdateView(TiroirFormMixin, MesProjetsMixin, ProjetFormMixin, UpdateView):
    @property
    def titre_tiroir(self):
        return f"Modifier « {self.object.nom} »"

    def form_valid(self, form):
        messages.success(self.request, "Projet mis à jour.")
        return super().form_valid(form)


class ProjetDeleteView(SuppressionAjaxMixin, MesProjetsMixin, DeleteView):
    template_name = "projet/projet_confirm_delete.html"
    success_url = reverse_lazy("projet_list")

    def form_valid(self, form):
        messages.success(self.request, f"Le projet « {self.object.nom} » a été supprimé.")
        return super().form_valid(form)


class DashboardView(LoginRequiredMixin, TemplateView):
    """Page d'accueil : projets récents + statistiques globales de l'utilisateur."""

    template_name = "projet/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        projets = Projet.objects.filter(proprietaire=user)
        besoins = Besoin.objects.filter(projet__proprietaire=user)
        repartition = dict(besoins.values_list("type_besoin").annotate(n=Count("pk")))
        context["stats"] = {
            "projets": projets.count(),
            "diagrammes": Diagramme.objects.filter(projet__proprietaire=user).count(),
            "bf": repartition.get("F", 0),
            "bnf": repartition.get("NF", 0),
        }
        recents = list(projets.annotate(
            nb_besoins=Count("besoins", distinct=True), nb_diagrammes=Count("diagrammes", distinct=True),
        ).order_by("-updated_at")[:6])
        # Étapes de chaque projet (barres de progression) ; le plus récent alimente le bloc « Reprendre »
        for p in recents:
            p.etapes = etapes_projet(p)
            p.suivante = etape_suivante(p.etapes)
        context["projets_recents"] = recents
        context["reprendre"] = recents[0] if recents else None
        # Répartition des BNF par catégorie (barres du tableau de bord)
        libelles = dict(Besoin.CATEGORIE_CHOICES)
        cats = (besoins.filter(type_besoin="NF").exclude(categorie="").values_list("categorie")
                .annotate(n=Count("pk")).order_by("-n"))
        maxi = max([n for _, n in cats], default=1)
        context["categories"] = [{"code": c, "libelle": libelles.get(c, c), "n": n, "pct": round(100 * n / maxi)} for c, n in cats]
        return context


class RechercheForm(BesoinFiltreDatesForm):
    projet = forms.CharField(required=False, max_length=120)      # filtre sur le nom du projet

    def filtre_actif(self):
        return super().filtre_actif() or bool(self.donnees().get("projet"))


class RechercheGlobaleView(FragmentMixin, LoginRequiredMixin, TemplateView):
    """Recherche transversale : projets, besoins (tous filtres) et diagrammes de l'utilisateur."""

    template_name = "projet/recherche.html"
    fragment_template_name = "projet/_recherche_resultats.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        filtre = RechercheForm(self.request.GET)
        d = filtre.donnees()
        mot_cle = d.get("q", "")

        besoins = Besoin.objects.filter(projet__proprietaire=user).select_related("projet")
        if d.get("projet"):
            for mot in d["projet"].split():
                besoins = besoins.filter(projet__nom__icontains=mot)
        # Sans critère, on n'affiche pas tous les besoins : on invite à chercher
        besoins = filtrer_besoins(besoins, filtre) if filtre.filtre_actif() else besoins.none()
        page, _ = paginer(self.request, besoins, 20)

        projets = diagrammes = []
        if mot_cle:
            projets = Projet.objects.filter(proprietaire=user)
            diagrammes = Diagramme.objects.filter(projet__proprietaire=user).select_related("projet")
            for mot in mot_cle.split():
                projets = projets.filter(Q(nom__icontains=mot) | Q(description__icontains=mot))
                diagrammes = diagrammes.filter(titre__icontains=mot)
            projets, diagrammes = projets[:10], diagrammes[:10]

        chips, url_effacer = construire_chips(self.request, filtre, CHAMPS_CHIPS_RECHERCHE)
        context.update(filtre=filtre, filtre_actif=filtre.filtre_actif(), page_obj=page, besoins=page.object_list,
                       projets=projets, diagrammes=diagrammes, chips=chips, url_effacer=url_effacer)
        return context


class PaletteRechercheView(LoginRequiredMixin, View):
    """Résultats de la palette de commandes (Ctrl+K) : quelques projets, besoins et diagrammes de l'utilisateur (JSON)."""

    def get(self, request):
        q = request.GET.get("q", "").strip()[:100]
        if len(q) < 2:
            return JsonResponse({"resultats": []})
        user, mots = request.user, q.split()
        projets = Projet.objects.filter(proprietaire=user)
        besoins = Besoin.objects.filter(projet__proprietaire=user).select_related("projet")
        diagrammes = Diagramme.objects.filter(projet__proprietaire=user).select_related("projet")
        for mot in mots:
            projets = projets.filter(Q(nom__icontains=mot) | Q(description__icontains=mot))
            besoins = besoins.filter(Q(titre__icontains=mot) | Q(description__icontains=mot))
            diagrammes = diagrammes.filter(titre__icontains=mot)
        resultats = (
            [{"groupe": "Projets", "titre": p.nom, "sous_titre": "", "url": reverse("projet_detail", args=[p.pk])} for p in projets[:5]]
            + [{"groupe": "Besoins", "titre": b.titre, "sous_titre": f"{b.code} · {b.projet.nom}",
                "url": reverse("besoin_detail", args=[b.projet_id, b.pk])} for b in besoins[:5]]
            + [{"groupe": "Diagrammes", "titre": d.titre, "sous_titre": f"{d.get_type_diagramme_display()} · {d.projet.nom}",
                "url": reverse("diagramme_detail", args=[d.projet_id, d.pk])} for d in diagrammes[:5]])
        return JsonResponse({"resultats": resultats})
