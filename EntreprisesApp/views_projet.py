"""
Pages liées à un projet : choix du projet, organisations recommandées, plan d'action écrit par l'IA.
Chaque page est réservée au propriétaire du projet. Rien n'est envoyé à l'IA sans un clic sur le bouton prévu.
"""
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.http import require_GET, require_POST

from Projet_App.models import Projet

from . import corrections as corr, plan_action, profil_projet as pp, recommandation as reco
from .filtres_entreprise import RecommandationFiltreForm

VISIBLES = 10                                              # organisations montrées d'emblée sur la page d'une relation
RELATIONS = {                                              # relation -> (icône, question de la carte, explication de la page)
    reco.CLIENT: ("users", "Qui pourrait en avoir besoin ?", "Organisations qui appartiennent au public visé par votre projet."),
    reco.PARTENAIRE: ("handshake", "Avec qui collaborer ?", "Organisations qui apportent ce que votre projet n'a pas : un accès à un public ou une fonction complémentaire."),
    reco.PRESTATAIRE: ("code", "Qui pourrait le réaliser ?", "Organisations qui vendent ou réalisent ce dont votre projet a besoin."),
    reco.INVESTISSEUR: ("landmark", "Qui pourrait le soutenir ?", "Organisations qui financent ou accompagnent ce type de projet, à ce stade."),
    reco.CONCURRENT: ("target", "Qui propose déjà la même chose ?", "Organisations dont le produit fait la même chose, sur le même marché."),
}


def _projet(request, projet_pk):
    return get_object_or_404(Projet, pk=projet_pk, proprietaire=request.user)


@login_required
@require_GET
def choisirProjet(request):
    """Une recommandation concerne toujours un projet : on commence par le choisir."""
    projets = Projet.objects.filter(proprietaire=request.user).annotate(nb_besoins=Count("besoins"))
    return render(request, "entreprise/recommandations_projets.html", {"projets": projets})


def relation(code):
    icone, question, explication = RELATIONS[code]
    return {"code": code.lower(), "titre": reco.CATEGORIES[code], "icone": icone, "question": question, "explication": explication}


@login_required
@require_GET
def recommandationsProjet(request, projet_pk):
    """Vue d'ensemble : ce que nous avons compris du projet et une carte par relation."""
    projet = _projet(request, projet_pk)
    profil = pp.obtenir(projet)
    resultat = reco.recommander(projet) if profil.suffisant else None
    relations = []
    for code, liste in (resultat.par_categorie if resultat else {}).items():
        solides = sum(x.force != reco.FAIBLE for x in liste)
        relations.append({**relation(code), "solides": solides, "faibles": len(liste) - solides, "generalistes": len(resultat.generalistes) if code == reco.INVESTISSEUR else 0})
    # « projet_courant » et non « projet » : le menu latéral ouvrirait sinon deux rubriques à la fois
    return render(request, "entreprise/recommandations.html", {
        "projet_courant": projet, "profil": profil, "relations": relations, "non_reconnus": pp.non_reconnus(pp.collecter(projet)),
        "nb_solides": sum(r["solides"] for r in relations), "nb_total": sum(r["solides"] + r["faibles"] for r in relations),
        "competences": corr.presenter(profil, "competences"), "besoins": corr.presenter(profil, "besoins")})


@login_required
@require_GET
def recommandationsRelation(request, projet_pk, relation_code):
    """Les organisations d'une seule relation, avec filtres et tri."""
    projet, code = _projet(request, projet_pk), relation_code.upper()
    if code not in RELATIONS or relation_code != relation_code.lower():
        raise Http404
    if not pp.obtenir(projet).suffisant:
        return redirect("entreprise:recommandations", projet.pk)       # cette page explique ce qui manque
    resultat = reco.recommander(projet)
    toutes, generalistes = resultat.par_categorie[code], resultat.generalistes if code == reco.INVESTISSEUR else []
    filtre = RecommandationFiltreForm(request.GET, [*(x.entreprise for x in toutes), *generalistes])
    liste = filtre.appliquer(toutes)
    solides = [x for x in liste if x.force != reco.FAIBLE]
    return render(request, "entreprise/recommandations_relation.html", {
        "projet_courant": projet, "relation": relation(code), "filtre": filtre, "nombre": len(solides), "premieres": solides[:VISIBLES], "suivantes": solides[VISIBLES:],
        "faibles": [x for x in liste if x.force == reco.FAIBLE], "generalistes": [e for e in generalistes if filtre.garde(e)]})


@login_required
@require_POST
def planAction(request, projet_pk):
    """Trois étapes écrites par l'IA, seulement après un clic. Une panne rend un message court : la page reste en place."""
    projet = _projet(request, projet_pk)
    try:
        etapes = plan_action.proposer(projet, pp.obtenir(projet), request.user)
    except plan_action.PlanImpossible as erreur:
        return JsonResponse({"erreur": str(erreur)}, status=503)
    return JsonResponse({"html": render_to_string("entreprise/_plan_action.html", {"etapes": etapes, "projet_courant": projet}, request)})


@login_required
@require_POST
def brouillonMessage(request, projet_pk, entreprise_pk):
    """Brouillon écrit par l'IA pour une organisation. Rien n'est enregistré ni envoyé à l'organisation."""
    projet = _projet(request, projet_pk)
    try:
        return JsonResponse(plan_action.rediger(projet, pp.obtenir(projet), request.user, entreprise_pk, request.POST.get("relation", "").upper(), bool(request.POST.get("autre"))))
    except plan_action.PlanImpossible as erreur:
        return JsonResponse({"erreur": str(erreur)}, status=503)
