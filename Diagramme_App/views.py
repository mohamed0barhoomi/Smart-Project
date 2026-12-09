import base64
import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from ai import modele_diagramme, plantuml
from ai.amelioration import ameliorer
from ai.pipeline import PipelineError
from Chat_App.groq_client import ErreurLLM
from Projet_App.filtres import SuppressionAjaxMixin
from Projet_App.mixins import ProjetCourantMixin
from Projet_App.models import Projet

from . import amelioration_taches, services, tracabilite
from .forms import DiagrammeForm
from .models import Diagramme

# Modèles de départ proposés quand on crée un diagramme à la main
MODELE_USECASE = """@startuml
left to right direction
actor Utilisateur
rectangle "Système" {
  Utilisateur --> (Se connecter)
}
@enduml"""

MODELE_CLASSE = """@startuml
class Utilisateur {
  - id : int
  - nom : String
  + seConnecter()
}
@enduml"""


class DiagrammeMixin(ProjetCourantMixin):
    model = Diagramme
    onglet = "diagrammes"

    def get_success_url(self):
        return reverse("diagramme_detail", args=[self.projet.pk, self.object.pk])


class DiagrammeListView(DiagrammeMixin, ListView):
    template_name = "diagramme/diagramme_list.html"
    context_object_name = "diagrammes"


class DiagrammeDetailView(DiagrammeMixin, DetailView):
    template_name = "diagramme/diagramme_detail.html"
    context_object_name = "diagramme"


class EditeurContextMixin:
    """Données communes à la création et à la modification : l'écran est l'éditeur PlantUML."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["moteur"] = plantuml.moteur_local() if plantuml.jar_disponible() else "plantuml.com"
        pk_projet, diagramme = self.projet.pk, getattr(self, "object", None)
        type_d = diagramme.type_diagramme if diagramme else ("classe" if self.request.GET.get("type") == "classe" else "usecase")
        config = {"mode": "edition" if diagramme else "creation", "type": type_d,
                  "urls": {"apercu": reverse("diagramme_apercu", args=[pk_projet]),
                           "modele_code": reverse("diagramme_modele_code", args=[pk_projet]),
                           "code_modele": reverse("diagramme_code_modele", args=[pk_projet])}}
        # Modèle visuel : celui enregistré, sinon conversion du PlantUML (ancien diagramme). Si la conversion est
        # impossible, l'éditeur s'ouvre en mode code avec un message : aucune donnée n'est perdue.
        if diagramme:
            modele, erreur = diagramme.modele, ""
            if modele is None:
                modele, erreur = modele_diagramme.convertir_code(diagramme.code_plantuml, type_d)
        else:
            modele, erreur = modele_diagramme.vide(type_d), ""
        config.update(modele=modele, conversion_erreur=erreur, mode_initial="visuel" if modele is not None else "code")
        # besoins fonctionnels du projet, proposés dans le panneau Propriétés d'un cas d'utilisation (traçabilité)
        from Besoin_App.models import Besoin
        config["besoins_f"] = [{"id": pk, "code": f"BF-{rang:02d}", "titre": titre} for rang, (pk, titre) in enumerate(
            Besoin.objects.filter(projet=self.projet, type_besoin="F").order_by("pk").values_list("pk", "titre"), 1)]
        if diagramme:
            services.assurer_historique(diagramme)
            arg = [pk_projet, diagramme.pk]
            config["urls"].update({
                "sauvegarder": reverse("diagramme_sauvegarder", args=arg),
                "versions": reverse("diagramme_versions", args=arg),
                "restaurer": reverse("diagramme_restaurer", args=arg + [0]),
                "export": reverse("diagramme_export", args=arg + ["FMT"]),
                "ameliorer": reverse("diagramme_ameliorer", args=arg),
                "proposer": reverse("diagramme_proposer", args=arg),
                "proposition": reverse("diagramme_proposition", args=arg + ["TACHE"]),
            })
            context["nb_versions"] = diagramme.versions.count()
        context["config_editeur"] = config
        return context


class DiagrammeCreateView(EditeurContextMixin, DiagrammeMixin, CreateView):
    form_class = DiagrammeForm
    template_name = "diagramme/diagramme_form.html"

    def get_initial(self):
        type_diagramme = self.request.GET.get("type", "usecase")
        code = MODELE_CLASSE if type_diagramme == "classe" else MODELE_USECASE
        return {"type_diagramme": type_diagramme, "code_plantuml": code}

    def form_valid(self, form):
        form.instance.projet = self.projet
        form.instance.source = "manuel"
        messages.success(self.request, "Diagramme créé.")
        return super().form_valid(form)


class DiagrammeUpdateView(EditeurContextMixin, DiagrammeMixin, UpdateView):
    form_class = DiagrammeForm
    template_name = "diagramme/diagramme_form.html"

    def form_valid(self, form):
        # Enregistrement via le formulaire classique : on passe aussi par l'historique des versions
        diagramme = Diagramme.objects.get(pk=self.object.pk)
        diagramme.type_diagramme = form.cleaned_data["type_diagramme"]
        diagramme.save(update_fields=["type_diagramme"])
        services.enregistrer_version(diagramme, form.cleaned_data["code_plantuml"], "manuel",
                                     titre=form.cleaned_data["titre"], modele=form.modele)
        self.object = diagramme
        messages.success(self.request, "Diagramme enregistré.")
        return HttpResponseRedirect(self.get_success_url())


class DiagrammeDeleteView(SuppressionAjaxMixin, DiagrammeMixin, DeleteView):
    template_name = "diagramme/diagramme_confirm_delete.html"
    context_object_name = "diagramme"

    def get_success_url(self):
        return reverse("diagramme_list", args=[self.projet.pk])

    def form_valid(self, form):
        messages.success(self.request, "Diagramme supprimé.")
        return super().form_valid(form)



# ---------------------------------------------------------------------------
# API de l'éditeur (JSON) : aperçu, sauvegarde, versions, exports, IA
# ---------------------------------------------------------------------------

def _projet(request, projet_pk):
    return get_object_or_404(Projet, pk=projet_pk, proprietaire=request.user)


def _diagramme(request, projet_pk, pk):
    projet = _projet(request, projet_pk)
    return projet, get_object_or_404(Diagramme, pk=pk, projet=projet)


def _donnees(request):
    """Corps de la requête : JSON (fetch) ou formulaire classique."""
    if request.content_type == "application/json":
        try:
            return json.loads(request.body or b"{}")
        except ValueError:
            return {}
    return request.POST


def _code_valide(code):
    return isinstance(code, str) and code.strip().startswith("@startuml") and code.strip().endswith("@enduml")


def _erreur(message, status=400):
    return JsonResponse({"ok": False, "erreur": message}, status=status)


@login_required
@require_POST
def apercu(request, projet_pk):
    """Rend le code reçu en SVG (aperçu en direct). Réponse JSON : image (data URI) ou erreur + numéro de ligne."""
    _projet(request, projet_pk)
    rendu = plantuml.rendre(str(_donnees(request).get("code", "")), "svg")
    if not rendu.ok:
        return JsonResponse({"ok": False, "erreur": rendu.erreur, "ligne": rendu.ligne, "moteur": rendu.moteur})
    # data URI dans une balise <img> : les scripts éventuels d'un SVG ne sont jamais exécutés
    image = "data:image/svg+xml;base64," + base64.b64encode(rendu.contenu).decode()
    return JsonResponse({"ok": True, "image": image, "moteur": rendu.moteur})


def _etat(diagramme, version=None):
    modele, erreur = diagramme.modele, ""
    if modele is None:
        modele, erreur = modele_diagramme.convertir_code(diagramme.code_plantuml, diagramme.type_diagramme)
    return {"ok": True, "version": version.numero if version else None, "titre": diagramme.titre,
            "code": diagramme.code_plantuml, "enregistre_a": diagramme.updated_at.isoformat(),
            "nb_versions": diagramme.versions.count(), "modele": modele, "conversion_erreur": erreur}


def _type(valeur, defaut="usecase"):
    return valeur if valeur in ("classe", "usecase") else defaut


@login_required
@require_POST
def modele_vers_code(request, projet_pk):
    """Modèle visuel -> code PlantUML (onglet « Code »)."""
    _projet(request, projet_pk)
    donnees = _donnees(request)
    try:
        modele = modele_diagramme.valider(donnees.get("modele"), _type(donnees.get("type"), None))
    except modele_diagramme.ModeleInvalide as e:
        return _erreur(str(e))
    return JsonResponse({"ok": True, "code": modele_diagramme.vers_plantuml(modele)})


@login_required
@require_POST
def code_vers_modele(request, projet_pk):
    """Code PlantUML -> modèle visuel (retour de l'onglet « Code » vers le visuel). Garde les positions connues."""
    _projet(request, projet_pk)
    donnees = _donnees(request)
    code = donnees.get("code", "")
    if not _code_valide(code):
        return _erreur("Le code doit commencer par @startuml et finir par @enduml.")
    modele, erreur = modele_diagramme.convertir_code(code, _type(donnees.get("type")))
    if modele is None:
        return JsonResponse({"ok": False, "erreur": erreur})
    ancien = donnees.get("ancien")
    if isinstance(ancien, dict):
        modele = modele_diagramme.fusionner_positions(modele, ancien)
    return JsonResponse({"ok": True, "modele": modele})


@login_required
@require_POST
def sauvegarder(request, projet_pk, pk):
    """Enregistre le code (et le titre) : sauvegarde manuelle (Ctrl+S) ou automatique."""
    _, diagramme = _diagramme(request, projet_pk, pk)
    donnees = _donnees(request)
    code, titre = donnees.get("code", ""), str(donnees.get("titre") or diagramme.titre).strip()
    type_d = _type(donnees.get("type"), diagramme.type_diagramme)
    modele = donnees.get("modele")
    if modele is not None:
        # Éditeur visuel : le modèle est la source de vérité, le PlantUML en est déduit
        try:
            m = modele_diagramme.valider(modele, type_d)
        except modele_diagramme.ModeleInvalide as e:
            return _erreur(str(e))
        code, modele = modele_diagramme.vers_plantuml(m), m.model_dump(exclude_none=True)
    if not _code_valide(code):
        return _erreur("Le code doit commencer par @startuml et finir par @enduml.")
    if len(titre) < 3 or len(titre) > 150:
        return _erreur("Le titre doit contenir entre 3 et 150 caractères.")
    origine = "auto" if donnees.get("origine") == "auto" else "manuel"
    if type_d != diagramme.type_diagramme:
        diagramme.type_diagramme = type_d
        diagramme.save(update_fields=["type_diagramme"])
    version = services.enregistrer_version(diagramme, code, origine, titre=titre, modele=modele)
    diagramme.refresh_from_db()
    return JsonResponse(_etat(diagramme, version))


@login_required
@require_GET
def versions(request, projet_pk, pk):
    _, diagramme = _diagramme(request, projet_pk, pk)
    services.assurer_historique(diagramme)
    liste = [{
        "numero": v.numero, "titre": v.titre, "origine": v.origine, "origine_label": v.get_origine_display(),
        "commentaire": v.commentaire, "date": v.created_at.isoformat(), "code": v.code_plantuml,
        "courante": v.code_plantuml.strip() == diagramme.code_plantuml.strip(),
    } for v in diagramme.versions.all()[:100]]
    return JsonResponse({"ok": True, "versions": liste})


@login_required
@require_POST
def restaurer(request, projet_pk, pk, numero):
    _, diagramme = _diagramme(request, projet_pk, pk)
    services.assurer_historique(diagramme)
    if not diagramme.versions.filter(numero=numero).exists():
        return _erreur("Version introuvable.", 404)
    version = services.restaurer_version(diagramme, numero)
    diagramme.refresh_from_db()
    return JsonResponse(_etat(diagramme, version))


@login_required
@require_GET
def exporter(request, projet_pk, pk, fmt):
    """Export du diagramme enregistré : png, svg, pdf ou puml. ?inline=1 pour l'afficher dans une page."""
    _, diagramme = _diagramme(request, projet_pk, pk)
    nom = slugify(diagramme.titre) or "diagramme"
    disposition = "inline" if request.GET.get("inline") else "attachment"
    if fmt == "puml":
        reponse = HttpResponse(diagramme.code_plantuml, content_type="text/plain; charset=utf-8")
    elif fmt in plantuml.FORMATS:
        rendu = plantuml.rendre(diagramme.code_plantuml, fmt)
        if not rendu.ok:
            return HttpResponse(f"Export impossible : {rendu.erreur}", status=422, content_type="text/plain; charset=utf-8")
        reponse = HttpResponse(rendu.contenu, content_type=plantuml.FORMATS[fmt])
    else:
        return HttpResponse("Format inconnu (png, svg, pdf ou puml).", status=404, content_type="text/plain; charset=utf-8")
    reponse["Content-Disposition"] = f'{disposition}; filename="{nom}.{fmt}"'
    return reponse


@login_required
@require_POST
def ameliorer_ia(request, projet_pk, pk):
    """« Améliorer avec l'IA » : crée une NOUVELLE version, l'ancienne reste dans l'historique."""
    projet, diagramme = _diagramme(request, projet_pk, pk)
    donnees = _donnees(request)
    instruction = str(donnees.get("instruction", "")).strip()
    code, ancien_modele = donnees.get("code") or diagramme.code_plantuml, None
    if donnees.get("modele") is not None:
        try:
            m = modele_diagramme.valider(donnees["modele"], diagramme.type_diagramme)
        except modele_diagramme.ModeleInvalide as e:
            return _erreur(str(e))
        code, ancien_modele = modele_diagramme.vers_plantuml(m), m.model_dump(exclude_none=True)
    if len(instruction) < 5:
        return _erreur("Décrivez la modification souhaitée (au moins 5 caractères).")
    if not _code_valide(code):
        return _erreur("Le code doit commencer par @startuml et finir par @enduml.")

    # Ce que l'utilisateur voit dans l'éditeur est d'abord sauvegardé : on ne perd jamais ses modifications en cours
    services.enregistrer_version(diagramme, code, "auto", modele=ancien_modele)
    contexte, codes = amelioration_taches.contexte_besoins(projet)
    try:
        resultat = ameliorer(code, instruction, contexte)
    except ErreurLLM as e:
        return _erreur(f"L'IA n'a pas pu répondre : {e}", 503)
    except PipelineError as e:
        return _erreur(str(e), 422)
    except Exception as e:  # noqa: BLE001
        return _erreur(f"La réponse de l'IA n'a pas pu être traitée ({e}).", 502)

    # Le résultat de l'IA est reconverti en modèle visuel (positions des éléments déjà connus conservées).
    # Si la conversion est impossible, le diagramme reste valide en code et s'ouvrira en mode code.
    nouveau_modele, _erreur_conv = modele_diagramme.convertir_code(resultat.plantuml, diagramme.type_diagramme)
    if nouveau_modele is not None:
        nouveau_modele = modele_diagramme.fusionner_positions(nouveau_modele, ancien_modele or diagramme.modele)
        if diagramme.type_diagramme == "usecase":
            nouveau_modele = amelioration_taches.appliquer_liens(nouveau_modele, resultat.liens, codes)
    version = services.enregistrer_version(diagramme, resultat.plantuml, "ia", commentaire=instruction, modele=nouveau_modele)
    diagramme.refresh_from_db()
    etat = _etat(diagramme, version)
    etat["resume"] = resultat.resume
    return JsonResponse(etat)


# ------------------------------------------------------------------------------------ amélioration par l'IA (aperçu puis application)
@login_required
@require_POST
def proposer_amelioration(request, projet_pk, pk):
    """Démarre une proposition de l'IA (tâche de fond). Rien n'est enregistré : l'utilisateur valide l'aperçu ensuite."""
    projet, diagramme = _diagramme(request, projet_pk, pk)
    donnees = _donnees(request)
    instruction = str(donnees.get("instruction", "")).strip()
    code, ancien_modele = donnees.get("code") or diagramme.code_plantuml, None
    if donnees.get("modele") is not None:
        try:
            m = modele_diagramme.valider(donnees["modele"], diagramme.type_diagramme)
        except modele_diagramme.ModeleInvalide as e:
            return _erreur(str(e))
        code, ancien_modele = modele_diagramme.vers_plantuml(m), m.model_dump(exclude_none=True)
    if len(instruction) < 5:
        return _erreur("Décrivez la modification souhaitée (au moins 5 caractères).")
    if not _code_valide(code):
        return _erreur("Le code doit commencer par @startuml et finir par @enduml.")
    if ancien_modele is None:                                   # mode code : on compare quand même, si le code est convertible
        ancien_modele, _ = modele_diagramme.convertir_code(code, diagramme.type_diagramme)
    contexte, codes = amelioration_taches.contexte_besoins(projet)
    tache = amelioration_taches.proposer(request.user.pk, diagramme.pk, code, instruction, contexte, diagramme.type_diagramme, ancien_modele, codes)
    return JsonResponse({"ok": True, "tache": tache}, status=202)


def _tache(request, pk, tache):
    etat = amelioration_taches.lire(tache)
    if not etat or etat["utilisateur"] != request.user.pk or etat["diagramme"] != pk:
        return None
    return etat


@login_required
@require_GET
def etat_amelioration(request, projet_pk, pk, tache):
    """Progression d'une proposition (interrogée toutes les secondes par l'éditeur)."""
    _diagramme(request, projet_pk, pk)
    etat = _tache(request, pk, tache)
    if etat is None:
        return _erreur("Cette demande a expiré. Relancez-la.", 404)
    return JsonResponse({"ok": True, "statut": etat["statut"], "pourcentage": etat["pct"], "message": etat["message"],
                         "erreur": etat["erreur"], "proposition": etat["proposition"] if etat["statut"] == "terminee" else None})


@login_required
@require_POST
def annuler_amelioration(request, projet_pk, pk, tache):
    _diagramme(request, projet_pk, pk)
    if _tache(request, pk, tache) is not None:
        amelioration_taches.annuler(tache)
    return JsonResponse({"ok": True})


@login_required
@require_POST
def appliquer_amelioration(request, projet_pk, pk, tache):
    """Applique la proposition validée : nouvelle version « IA ». L'état visible dans l'éditeur au moment du clic est d'abord
    conservé dans l'historique, ce qui permet d'annuler l'amélioration (restauration de `version_precedente`)."""
    _, diagramme = _diagramme(request, projet_pk, pk)
    etat = _tache(request, pk, tache)
    if etat is None or etat["statut"] != "terminee" or not etat["proposition"]:
        return _erreur("Cette proposition n'est plus disponible. Relancez la demande.", 404)
    if etat["appliquee"]:
        return _erreur("Cette proposition a déjà été appliquée.", 409)
    donnees = _donnees(request)
    avant = donnees.get("avant")
    if avant is not None:
        try:
            m = modele_diagramme.valider(avant, diagramme.type_diagramme)
            services.enregistrer_version(diagramme, modele_diagramme.vers_plantuml(m), "auto", modele=m.model_dump(exclude_none=True))
        except modele_diagramme.ModeleInvalide:
            pass
    elif _code_valide(donnees.get("avant_code")):
        services.enregistrer_version(diagramme, donnees["avant_code"], "auto")
    services.assurer_historique(diagramme)
    precedente = diagramme.versions.first().numero
    p = etat["proposition"]
    version = services.enregistrer_version(diagramme, p["code"], "ia", commentaire=etat["instruction"], modele=p["modele"])
    diagramme.refresh_from_db()
    etat["appliquee"] = True
    cache.set(amelioration_taches._cle(tache), etat, amelioration_taches.DUREE)
    reponse = _etat(diagramme, version)
    reponse.update(resume=p["resume"], version_precedente=precedente)
    return JsonResponse(reponse)


# ------------------------------------------------------------------------------------ matrice de traçabilité
@login_required
@require_GET
def matrice_tracabilite(request, projet_pk):
    """Matrice BF x cas d'utilisation. ?format=csv ou ?format=pdf pour l'exporter."""
    projet = _projet(request, projet_pk)
    m = tracabilite.matrice(projet)
    fmt = request.GET.get("format", "")
    nom = slugify(projet.nom) or "projet"
    if fmt == "csv":
        r = HttpResponse(tracabilite.vers_csv(m), content_type="text/csv; charset=utf-8")
        r["Content-Disposition"] = f'attachment; filename="tracabilite-{nom}.csv"'
        return r
    if fmt == "pdf":
        rendu = tracabilite.vers_pdf(m, projet.nom)
        if not rendu.ok:
            return HttpResponse(f"Export impossible : {rendu.erreur}", status=422, content_type="text/plain; charset=utf-8")
        r = HttpResponse(rendu.contenu, content_type="application/pdf")
        r["Content-Disposition"] = f'attachment; filename="tracabilite-{nom}.pdf"'
        return r
    from django.shortcuts import render
    return render(request, "diagramme/matrice.html", {"projet": projet, "m": m, "onglet": "diagrammes"})
