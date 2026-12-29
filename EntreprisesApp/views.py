from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from Projet_App.models import Projet
from UtilisateursApp.views import admin_requis, est_admin, paginer

from . import recommandation as reco
from .filtres_entreprise import EntrepriseRechercheForm
from .forms import EntrepriseForm
from .models import CapaciteEntreprise, Entreprise
from .qualite import identite, informations
from .views_projet import relation


@login_required
def listEntreprises(request):
    """Annuaire des organisations, avec recherche. Les recommandations, elles, dépendent d'un projet."""
    form = EntrepriseRechercheForm(request.GET)
    resultats = form.filtrer(Entreprise.objects.prefetch_related("capacites"))
    return render(request, 'entreprise/entreprise_list.html', {
        "liste": paginer(request, resultats),
        "form": form,
        "filtre_actif": bool(form.criteres()),
        "est_admin": est_admin(request.user),
        "nb_total": Entreprise.objects.count(),
    })


@login_required
def detailEntreprise(request, pk):
    """Fiche consultable par tout utilisateur connecté ; boutons Modifier/Supprimer pour l'admin seulement."""
    entreprise = get_object_or_404(Entreprise, pk=pk)
    capacites, sources = list(entreprise.capacites.select_related("source")), list(entreprise.sources.all())
    # Arrivée depuis les recommandations d'un projet : lien de retour, seulement vers un projet de l'utilisateur
    numero = request.GET.get("projet", "")
    projet = Projet.objects.filter(pk=numero, proprietaire=request.user).first() if numero.isdecimal() and len(numero) < 10 else None
    trouvees = [x for liste in reco.recommander(projet, Entreprise.objects.filter(pk=pk)).par_categorie.values() for x in liste] if projet else []
    demandee = request.GET.get("relation", "").upper()
    choisie = next((x for x in trouvees if x.categorie == demandee), None) or max(trouvees, key=lambda x: x.score, default=None)
    return render(request, 'entreprise/entreprise_detail.html', {
        "entreprise": entreprise,
        "reco": choisie,
        "relation": relation(choisie.categorie) if choisie else None,
        "derniere_lecture": max((s.date_collecte for s in sources), default=None),
        "projet_courant": projet,
        "capacites": sorted(capacites, key=lambda c: c.preuve == CapaciteEntreprise.DEDUITE),
        "declarees": [c for c in capacites if c.preuve != CapaciteEntreprise.DEDUITE],
        "deduites": [c for c in capacites if c.preuve == CapaciteEntreprise.DEDUITE],
        "identite": identite(entreprise),
        "informations": informations(entreprise, capacites, sources),
        "identifiants": [(nom, valeur, lien.format(valeur) if lien else "") for nom, valeur, lien in (
            ("LEI", entreprise.lei, "https://search.gleif.org/#/record/{}"), ("Wikidata", entreprise.wikidata_id, "https://www.wikidata.org/wiki/{}"),
            ("ROR", entreprise.ror_id, "https://ror.org/{}"), ("Registre du commerce", entreprise.identifiant_legal, "")) if valeur],
        "est_admin": est_admin(request.user),
    })


@admin_requis
def createEntreprise(request):
    form = EntrepriseForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        entreprise = form.save()
        messages.success(request, f"L'entreprise {entreprise.nom} a été ajoutée.")
        return redirect('entreprise:entreprise_list')
    return render(request, 'entreprise/entreprise_form.html', {"form": form})


@admin_requis
def updateEntreprise(request, pk):
    entreprise = get_object_or_404(Entreprise, pk=pk)
    form = EntrepriseForm(request.POST or None, instance=entreprise)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"L'entreprise {entreprise.nom} a été modifiée.")
        return redirect('entreprise:entreprise_list')
    return render(request, 'entreprise/entreprise_form.html', {"form": form, "object": entreprise})


@admin_requis
def deleteEntreprise(request, pk):
    entreprise = get_object_or_404(Entreprise, pk=pk)
    if request.method == "POST":
        nom = entreprise.nom
        entreprise.delete()
        messages.success(request, f"L'entreprise {nom} a été supprimée.")
        return redirect('entreprise:entreprise_list')
    return render(request, 'entreprise/entreprise_delete.html', {"entreprise": entreprise})
