from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from UtilisateursApp.views import admin_requis, est_admin, paginer

from .filtres_entreprise import EntrepriseRechercheForm
from .forms import EntrepriseForm, ProfilRecommandationForm
from .models import Entreprise, ProfilRecommandation
from .scoring import Reference, classer, decouper_competences, entreprise_a_une_competence, texte_correspond


def preferences_du_profil(user):
    """18.1 Compétences et préférences enregistrées par l'utilisateur ({} si aucun profil)."""
    profil = ProfilRecommandation.objects.filter(user=user).first()
    if profil is None:
        return {}
    valeurs = {
        "competences": ", ".join(profil.liste_competences()),
        "secteur": profil.secteur_prefere.strip(),
        "localisation": profil.localisation_preferee.strip(),
        "type_opportunite": profil.type_opportunite_prefere,
    }
    return {cle: v for cle, v in valeurs.items() if v}


def filtrer(entreprises, criteres, competences):
    """14.7 Combine (ET) tous les critères saisis ; un critère vide est ignoré."""
    if criteres.get("type_opportunite"):                                          # 14.5
        entreprises = entreprises.filter(type_opportunite=criteres["type_opportunite"])
    resultats = list(entreprises)
    if criteres.get("secteur"):                                                   # 14.3
        resultats = [e for e in resultats if texte_correspond(criteres["secteur"], e.secteur)]
    if criteres.get("localisation"):                                              # 14.4
        resultats = [e for e in resultats if texte_correspond(criteres["localisation"], e.localisation)]
    if competences:                                                               # 14.6
        resultats = [e for e in resultats if entreprise_a_une_competence(e, competences)]
    return resultats


@login_required
def listEntreprises(request):
    """Liste des entreprises avec recherche multicritère et score de pertinence.

    Trois situations :
    - première visite (aucun paramètre) : le formulaire est pré-rempli avec les préférences du
      profil (18.2), qui servent au score mais NE filtrent PAS la liste ;
    - recherche envoyée (?recherche=1&…) : les critères saisis filtrent la liste ;
    - réinitialisation (?reinitialiser=1) : formulaire vide, toutes les entreprises (18.3).
    Dans tous les cas le score compare chaque entreprise à la valeur saisie pour un critère,
    sinon à la préférence du profil.
    """
    preferences = preferences_du_profil(request.user)
    # Recherche explicite : formulaire envoyé (recherche=1) ou critère présent dans l'adresse
    # (lien partagé, retour arrière du navigateur…) ; sinon les critères seraient ignorés en silence.
    recherche_envoyee = "recherche" in request.GET or any(
        request.GET.get(cle, "").strip() for cle in EntrepriseRechercheForm.CRITERES + ("score_min",))
    reinitialise = "reinitialiser" in request.GET and not recherche_envoyee

    if recherche_envoyee:
        form = EntrepriseRechercheForm(request.GET)
        form.is_valid()                                   # les champs invalides sont ignorés
        criteres, competences, score_min = form.criteres(), form.liste_competences(), form.score_minimum()
    else:
        form = EntrepriseRechercheForm(initial={} if reinitialise else preferences)
        criteres, competences, score_min = {}, [], 0

    # 15 : référence du score = critère saisi, sinon préférence du profil
    reference = Reference(
        competences=competences or decouper_competences(preferences.get("competences", "")),
        secteur=criteres.get("secteur") or preferences.get("secteur", ""),
        localisation=criteres.get("localisation") or preferences.get("localisation", ""),
        type_opportunite=criteres.get("type_opportunite") or preferences.get("type_opportunite", ""),
    )

    nb_total = Entreprise.objects.count()
    resultats = classer(filtrer(Entreprise.objects.all(), criteres, competences), reference)   # 15.5
    nb_correspondances = len(resultats)

    score_ignore = False
    if score_min:                                                                 # 17.2
        if reference.est_vide():
            score_ignore = True                         # aucun score calculable : on ne filtre pas
        else:
            resultats = [e for e in resultats if e.score is not None and e.score >= score_min]

    # Résumé des filtres réellement appliqués (affiché au-dessus des résultats)
    filtres_appliques = []
    if criteres.get("competences"):
        filtres_appliques.append(("Compétences", criteres["competences"]))
    if criteres.get("secteur"):
        filtres_appliques.append(("Secteur", criteres["secteur"]))
    if criteres.get("localisation"):
        filtres_appliques.append(("Localisation", criteres["localisation"]))
    if criteres.get("type_opportunite"):
        filtres_appliques.append(("Opportunité", dict(Entreprise.TYPES_OPPORTUNITE)[criteres["type_opportunite"]]))
    if score_min and not score_ignore:
        filtres_appliques.append(("Score minimum", f"{score_min} %"))

    return render(request, 'entreprise/entreprise_list.html', {
        "filtres_appliques": filtres_appliques,
        "liste": paginer(request, resultats),
        "form": form,
        "est_admin": est_admin(request.user),
        "nb_total": nb_total,
        "nb_correspondances": nb_correspondances,
        "recherche_envoyee": recherche_envoyee,
        "prerempli": not recherche_envoyee and not reinitialise and bool(preferences),
        "a_un_profil": bool(preferences),
        "reference_vide": reference.est_vide(),
        "score_min": score_min,
        "score_ignore": score_ignore,
        "secteurs": Entreprise.objects.order_by("secteur").values_list("secteur", flat=True).distinct(),
        "localisations": Entreprise.objects.order_by("localisation").values_list("localisation", flat=True).distinct(),
    })


@login_required
def preferencesRecommandation(request):
    """Page « Mes préférences » : compétences et préférences utilisées pour le score (US 18)."""
    profil = ProfilRecommandation.objects.filter(user=request.user).first() or ProfilRecommandation(user=request.user)
    form = ProfilRecommandationForm(request.POST or None, instance=profil)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Vos préférences de recommandation ont été enregistrées.")
        return redirect('entreprise:entreprise_list')
    return render(request, 'entreprise/preferences_form.html', {"form": form})


@login_required
def detailEntreprise(request, pk):
    """Fiche consultable par tout utilisateur connecté ; boutons Modifier/Supprimer pour l'admin seulement."""
    entreprise = get_object_or_404(Entreprise, pk=pk)
    return render(request, 'entreprise/entreprise_detail.html', {
        "entreprise": entreprise,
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