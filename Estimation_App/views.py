import csv
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, TemplateView

from Projet_App.filtres import TiroirFormMixin
from Projet_App.mixins import ProjetCourantMixin
from Projet_App.models import Projet

from . import taches
from .forms import ReclamationForm
from .models import Estimation, Reclamation
from .templatetags.estimation_ui import formater_nombre

NIVEAUX_RISQUE = {
    "faible": {"libelle": "Faible", "classe": "ok", "icone": "check"},
    "moyen": {"libelle": "Moyen", "classe": "attention", "icone": "triangle-alert"},
    "eleve": {"libelle": "Élevé", "classe": "critique", "icone": "triangle-alert"},
}
LIBELLES_IMPACT = {"faible": "Faible", "moyen": "Moyen", "eleve": "Élevé"}


class EstimationMixin(ProjetCourantMixin):
    model = Estimation
    onglet = "estimation"


# ------------------------------------------------------------------------------------------------------
# Page Estimation : aucun formulaire, l'estimation est générée automatiquement
# ------------------------------------------------------------------------------------------------------
class EstimationPageView(EstimationMixin, TemplateView):
    """Dashboard EstimaPro du projet. Déclencheur B : à l'ouverture, si les données ont changé (empreinte) ou si aucune
    estimation n'existe, une génération est lancée en tâche de fond ; la dernière estimation reste affichée pendant ce temps."""

    template_name = "estimation/estimation_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        s = taches.situation(self.projet)
        if not s["en_cours"]:
            lancee = taches.assurer(self.projet, "page", s)
            if lancee is not None:
                s = taches.situation(self.projet) if lancee.etat != "en_cours" else dict(s, en_cours=lancee)
        affichee = s["derniere"]
        context.update(situation=s, evaluation=s["evaluation"], en_cours=s["en_cours"], erreur=s["erreur"],
                       estimation=affichee, obsolete=bool(affichee and not s["a_jour"]), page_courante=True)
        if affichee:
            context.update(contexte_affichage(affichee))
        return context


class EstimationDetailView(EstimationMixin, DetailView):
    """Une estimation de l'historique (lecture seule, aucun déclenchement)."""

    template_name = "estimation/estimation_detail.html"
    context_object_name = "estimation"

    def get_queryset(self):
        return super().get_queryset().filter(etat="terminee")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        derniere = Estimation.objects.filter(projet=self.projet, etat="terminee").first()
        context.update(contexte_affichage(self.object), page_courante=False, est_la_derniere=derniere == self.object)
        return context


class EstimationHistoriqueView(EstimationMixin, ListView):
    template_name = "estimation/estimation_historique.html"
    context_object_name = "estimations"
    paginate_by = 20


class EstimationStatutView(EstimationMixin, View):
    """Progression d'une génération (interrogée en JavaScript pour l'indicateur de chargement)."""

    def get(self, request, *args, **kwargs):
        e = get_object_or_404(Estimation, pk=kwargs["pk"], projet=self.projet)
        if e.etat == "en_cours":
            taches._marquer_abandons(self.projet)
            e.refresh_from_db()
        return JsonResponse({"etat": e.etat, "pourcentage": e.pourcentage, "message": e.message,
                             "erreur": e.erreur_ia if e.etat == "erreur" else ""})


class EstimationRelancerView(EstimationMixin, View):
    """« Réessayer » après une erreur Groq (ou relancer une analyse) : jamais deux générations simultanées."""

    def post(self, request, *args, **kwargs):
        s = taches.situation(self.projet)
        if not s["evaluation"]["suffisant"]:
            messages.error(request, "Les données du projet sont insuffisantes pour lancer l'analyse.")
        elif s["a_jour"] and not s["en_cours"]:
            messages.info(request, "L'estimation est déjà à jour : les données du projet n'ont pas changé.")
        else:
            taches.assurer(self.projet, "relance", s)
        return redirect("estimation_accueil", projet_pk=self.projet.pk)


class _ActionEstimation(EstimationMixin, View):
    def objet(self, pk):
        return get_object_or_404(Estimation, pk=pk, projet=self.projet, etat="terminee")


class EstimationValiderView(_ActionEstimation):
    def post(self, request, *args, **kwargs):
        estimation = self.objet(kwargs["pk"])
        if estimation.statut != "validee":
            estimation.statut, estimation.validee_le = "validee", timezone.now()
            estimation.save(update_fields=["statut", "validee_le"])
            messages.success(request, f"{estimation.libelle} validée.")
        suite = request.POST.get("suite", "")
        if not (suite.startswith("/") and url_has_allowed_host_and_scheme(suite, allowed_hosts={request.get_host()})):
            suite = estimation.get_absolute_url()
        return redirect(suite)


class EstimationExportView(_ActionEstimation):
    """Rapport CSV (séparateur « ; », UTF-8 avec BOM : s'ouvre directement dans Excel)."""

    def get(self, request, *args, **kwargs):
        e = self.objet(kwargs["pk"])
        d = e.detail
        reponse = HttpResponse(content_type="text/csv; charset=utf-8")
        reponse["Content-Disposition"] = f'attachment; filename="estimation-{e.projet_id}-{e.pk}.csv"'
        reponse.write("﻿")
        w = csv.writer(reponse, delimiter=";")
        w.writerow(["Rapport d'estimation", e.projet.nom])
        w.writerow(["Estimation", e.libelle])
        w.writerow(["Date", timezone.localtime(e.created_at).strftime("%d/%m/%Y %H:%M")])
        w.writerow(["Statut", e.get_statut_display()])
        w.writerow(["Méthode", e.get_origine_display() + (f" ({e.modele_ia})" if e.modele_ia else "")])
        w.writerow([])
        w.writerow(["Résultats"])
        for libelle, valeur in [("Coût total (TND)", formater_nombre(e.cout_total, 3)), ("Coût hors marge (TND)", formater_nombre(e.cout_hors_marge, 3)),
                                ("Charge avec marge (jours-homme)", formater_nombre(e.charge_jh)), ("Charge hors marge (jours-homme)", formater_nombre(e.charge_brute_jh)),
                                ("Délai (semaines)", formater_nombre(e.duree_semaines)), ("Délai (jours ouvrés)", formater_nombre(jours_ouvres(e), 1)),
                                ("Niveau de risque", NIVEAUX_RISQUE.get(d.get("niveau_risque"), {}).get("libelle", "")),
                                ("Complétude des données (%)", d.get("completude"))]:
            w.writerow([libelle, valeur])
        w.writerow([])
        w.writerow(["Hypothèses de paramètres" + (" (proposées par l'IA)" if e.origine == "ia" else " (saisies)")])
        for libelle, valeur in [("Taux journalier (TND/JH)", formater_nombre(e.taux_journalier, 3)), ("Taille de l'équipe", e.taille_equipe),
                                ("Disponibilité (%)", e.disponibilite), ("Jours ouvrés par semaine", e.jours_par_semaine),
                                ("Marge de risque (%)", formater_nombre(e.marge_risque))]:
            w.writerow([libelle, valeur])
        if d.get("justification_parametres"):
            w.writerow(["Justification", d["justification_parametres"]])
        w.writerow([])
        w.writerow(["Répartition du coût", "Charge (JH)", "Montant (TND)", "Part (%)", "Justification"])
        for r in d.get("repartition", []):
            w.writerow([r["libelle"], formater_nombre(r.get("charge_jh", ""), 2), formater_nombre(r["montant"], 3), r["pct"], r.get("justification", "")])
        if e.resume_ia:
            w.writerow([])
            w.writerow(["Résumé", e.resume_ia])
        for titre, liste in (("Hypothèse", e.hypotheses), ("Recommandation", e.recommandations)):
            for texte in liste:
                w.writerow([titre, texte])
        for r in e.risques:
            w.writerow(["Risque", r.get("risque", ""), LIBELLES_IMPACT.get(r.get("impact"), ""), r.get("mitigation", "")])
        w.writerow([])
        w.writerow(["Limites et avertissements"])
        for a in d.get("limites", []) + d.get("avertissements", []):
            w.writerow([a])
        return reponse


def jours_ouvres(e):
    return Decimal(e.detail.get("jours_ouvres") or e.duree_semaines * e.jours_par_semaine)


def contexte_affichage(e):
    """Données prêtes à afficher pour le dashboard d'une estimation (cartes, graphiques, détails)."""
    d = e.detail
    jours_calendaires = d.get("jours_calendaires") or int(-(-float(e.duree_semaines) * 7 // 1))

    historique = list(Estimation.objects.filter(projet_id=e.projet_id, etat="terminee", created_at__lte=e.created_at)
                      .order_by("-created_at", "-pk").values_list("libelle", "cout_total")[:10])[::-1]
    sparkline = _sparkline([(libelle, float(cout)) for libelle, cout in historique])

    # Anneau : cercle de circonférence 100 (r = 15.9155), départ en haut, 1 unité d'espace entre segments
    repartition = d.get("repartition", [])
    segments, cumul = [], 0.0
    for r in repartition:
        longueur = max(r["pct"] - (1 if len(repartition) > 1 else 0), 0.01)
        segments.append(r | {"dash": f"{longueur:.2f} {100 - longueur:.2f}", "offset": f"{25 - cumul:.2f}"})
        cumul += r["pct"]

    reference = d.get("reference_ucp")
    ratio = None
    if reference and Decimal(reference.get("charge_jh") or 0):
        ratio = e.charge_brute_jh / Decimal(reference["charge_jh"])
    return {
        "niveau": NIVEAUX_RISQUE.get(d.get("niveau_risque"), NIVEAUX_RISQUE["moyen"]),
        "jours_ouvres": jours_ouvres(e),
        "fin_estimee": timezone.localtime(e.created_at).date() + timedelta(days=jours_calendaires),
        "sparkline": sparkline,
        "segments": segments,
        "reference": reference,
        "ratio_reference": ratio,
        "libelles_impact": LIBELLES_IMPACT,
        "texte_partage": _texte_partage(e),
    }


def _sparkline(points, largeur=120, hauteur=40, marge=4):
    """Coordonnées SVG d'une courbe (coût de chaque estimation). Une seule estimation -> un point au centre."""
    if not points:
        return None
    valeurs = [v for _, v in points]
    bas, haut = min(valeurs), max(valeurs)
    etendue = (haut - bas) or 1
    n = len(points)
    coords = []
    for i, (libelle, v) in enumerate(points):
        x = largeur / 2 if n == 1 else marge + i * (largeur - 2 * marge) / (n - 1)
        y = hauteur / 2 if haut == bas else hauteur - marge - (v - bas) / etendue * (hauteur - 2 * marge)
        # Chaînes (et non float) : la localisation française écrirait « 4,0 », invalide en SVG
        coords.append({"x": f"{x:.1f}", "y": f"{y:.1f}", "libelle": libelle, "valeur": formater_nombre(v, 0)})
    ligne = " ".join(f"{c['x']},{c['y']}" for c in coords)
    aire = f"{coords[0]['x']},{hauteur} {ligne} {coords[-1]['x']},{hauteur}"
    return {"points": coords, "ligne": ligne, "aire": aire, "largeur": largeur, "hauteur": hauteur, "n": n}


def _texte_partage(e):
    hypothese = " (hypothèses de l'IA)" if e.origine == "ia" else ""
    return (f"Estimation « {e.libelle} » – projet {e.projet.nom}\n"
            f"Coût : {formater_nombre(e.cout_total, 0)} TND, dont marge de risque {formater_nombre(e.marge_risque, 0)} %{hypothese}\n"
            f"Charge : {formater_nombre(e.charge_jh, 1)} jours-homme\n"
            f"Délai : {formater_nombre(e.duree_semaines, 1)} semaines avec {e.taille_equipe} personne(s){hypothese}\n"
            f"{e.get_origine_display()}")


# ------------------------------------------------------------------------------------------------------
# Réclamations (bouton « Help » des pages Estimation)
# ------------------------------------------------------------------------------------------------------
def _page_origine(request):
    """URL interne d'où vient l'utilisateur (paramètre ?depuis=), sinon chaîne vide. Les URL externes sont refusées."""
    url = request.GET.get("depuis", "")
    if url.startswith("/") and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}):
        return url[:255]
    return ""


class ReclamationCreateView(TiroirFormMixin, LoginRequiredMixin, CreateView):
    """Formulaire de réclamation : tiroir latéral avec JavaScript, sinon page complète."""

    model = Reclamation
    form_class = ReclamationForm
    template_name = "estimation/reclamation_form.html"
    titre_tiroir = "Help · Envoyer une réclamation"
    libelle_envoi = "Envoyer"

    def projet_courant(self):
        pk = self.request.GET.get("projet", "")
        if pk.isdigit():
            return Projet.objects.filter(pk=pk, proprietaire=self.request.user).first()
        return None

    def form_valid(self, form):
        form.instance.utilisateur = self.request.user
        form.instance.projet = self.projet_courant()
        form.instance.page_origine = _page_origine(self.request)
        messages.success(self.request, "Votre réclamation a été envoyée à l'administrateur. Merci !")
        return super().form_valid(form)

    def get_success_url(self):
        return _page_origine(self.request) or reverse("reclamation_list")


class ReclamationListView(LoginRequiredMixin, ListView):
    """L'utilisateur suit ses réclamations : statut et réponse de l'administrateur."""

    template_name = "estimation/reclamation_list.html"
    context_object_name = "reclamations"
    paginate_by = 20

    def get_queryset(self):
        return Reclamation.objects.filter(utilisateur=self.request.user).select_related("projet")
