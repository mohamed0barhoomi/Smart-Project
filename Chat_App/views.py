from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from Projet_App.models import Projet

from .generateur import repondre_au_chat
from .groq_client import ErreurLLM
from .transcription import contexte_whisper, transcrire_audio
from .jobs import executer_generation, generation_en_cours, lancer_en_arriere_plan
from .models import Generation, Message

# Ici on utilise des vues « fonctions » (comme listeExpeditions en cours),
# plus simples à lire pour une logique qui n'est pas un CRUD classique.


@login_required
def chat(request, projet_pk):
    projet = get_object_or_404(Projet, pk=projet_pk, proprietaire=request.user)

    if request.method == "POST":
        texte = request.POST.get("contenu", "").strip()
        if not texte:
            messages.error(request, "Le message est vide.")
            return redirect("chat", projet_pk=projet.pk)

        # 1) on enregistre le message de l'utilisateur (dicte=1 : saisi au micro)
        Message.objects.create(projet=projet, role="user", contenu=texte, dicte=request.POST.get("dicte") == "1")

        # 2) on demande une réponse à l'IA : texte + état de la description (prête ou non, éléments couverts)
        try:
            reponse = repondre_au_chat(projet)
            meta = reponse[2] if len(reponse) > 2 else None
            Message.objects.create(projet=projet, role="assistant", contenu=reponse[0], modele=reponse[1], meta=meta)
        except ErreurLLM as e:
            messages.error(request, f"L'assistant n'a pas pu répondre : {e}")

        projet.save()  # met à jour updated_at du projet
        # Redirection après un POST : évite de renvoyer le formulaire si on actualise la page
        return redirect("chat", projet_pk=projet.pk)

    # Dernier état évalué par l'assistant : liste « Pour une bonne analyse » cochée, bouton « Générer » mis en avant
    dernier = projet.messages.filter(role="assistant", meta__isnull=False).last()
    etat = dernier.meta if dernier else None
    return render(request, "chat/chat.html", {
        "projet": projet,
        "liste_messages": projet.messages.all(),
        "etat_description": etat,
        "nb_besoins": projet.besoins.count(),
        "nb_diagrammes": projet.diagrammes.count(),
        "onglet": "chat",
    })


@login_required
@require_POST   # cette vue n'accepte que les requêtes POST (bouton « Générer »)
def generer(request, projet_pk):
    """Lance la génération. Deux modes :
    - formulaire classique : on attend la fin puis on redirige (comportement historique) ;
    - async=1 (JavaScript) : on démarre en arrière-plan et on renvoie l'id pour suivre la progression."""
    projet = get_object_or_404(Projet, pk=projet_pk, proprietaire=request.user)
    asynchrone = request.POST.get("async") == "1"

    if not projet.messages.filter(role="user").exists():
        message = "Décrivez d'abord votre projet dans le chat."
        if asynchrone:
            return JsonResponse({"erreur": message}, status=400)
        messages.error(request, message)
        return redirect("chat", projet_pk=projet.pk)

    gen = generation_en_cours(projet)
    if gen is None:
        gen = Generation.objects.create(projet=projet, etape="analyse", message="Démarrage…")
        if asynchrone:
            lancer_en_arriere_plan(gen)
        else:
            executer_generation(gen.pk)

    if asynchrone:
        return JsonResponse({"id": gen.pk})
    gen.refresh_from_db()
    return _redirection_resultat(request, projet, gen)


def _redirection_resultat(request, projet, gen):
    """Messages flash + redirection selon l'issue de la génération (partagé par les deux modes)."""
    if gen.statut == "terminee":
        messages.success(request, f"Besoins et diagrammes générés (modèle : {gen.modele}).")
        for avertissement in gen.avertissements:
            messages.warning(request, avertissement)
        return redirect("projet_detail", pk=projet.pk)
    if gen.statut == "clarification":
        messages.warning(request, "Votre description est trop vague : répondez aux questions de l'assistant.")
    elif gen.statut == "en_cours":
        messages.info(request, "Une génération est déjà en cours pour ce projet.")
    else:
        messages.error(request, gen.message)
    return redirect("chat", projet_pk=projet.pk)


@login_required
def statut_generation(request, projet_pk, pk):
    """État d'une génération (interrogé en JavaScript pour la barre de progression)."""
    projet = get_object_or_404(Projet, pk=projet_pk, proprietaire=request.user)
    gen = get_object_or_404(Generation, pk=pk, projet=projet)
    if gen.statut == "en_cours":
        generation_en_cours(projet)          # marque les générations abandonnées
        gen.refresh_from_db()
    return JsonResponse({
        "statut": gen.statut, "etape": gen.etape, "pourcentage": gen.pourcentage, "message": gen.message,
        "modele": gen.modele, "secours": gen.secours, "avertissements": gen.avertissements,
        "suite": reverse("resultat_generation", args=[projet.pk, gen.pk]),
    })


@login_required
def resultat_generation(request, projet_pk, pk):
    """Fin d'une génération lancée en JavaScript : affiche les messages flash puis redirige."""
    projet = get_object_or_404(Projet, pk=projet_pk, proprietaire=request.user)
    gen = get_object_or_404(Generation, pk=pk, projet=projet)
    return _redirection_resultat(request, projet, gen)


@login_required
@require_POST
def vider_chat(request, projet_pk):
    projet = get_object_or_404(Projet, pk=projet_pk, proprietaire=request.user)
    projet.messages.all().delete()
    messages.success(request, "Conversation effacée.")
    return redirect("chat", projet_pk=projet.pk)


@login_required
@require_POST
def transcrire(request, projet_pk):
    """Dictée vocale : reçoit l'enregistrement du micro (champ « audio ») et renvoie {"texte": ..., "modele": ...}."""
    projet = get_object_or_404(Projet, pk=projet_pk, proprietaire=request.user)
    audio = request.FILES.get("audio")
    if audio is None or audio.size == 0:
        return JsonResponse({"erreur": "Aucun enregistrement reçu."}, status=400)
    if audio.size > settings.STT_TAILLE_MAX:
        return JsonResponse({"erreur": "Enregistrement trop long."}, status=400)
    type_mime = (audio.content_type or "").split(";")[0]
    if not (type_mime.startswith("audio/") or type_mime == "video/webm"):
        return JsonResponse({"erreur": "Format audio non pris en charge."}, status=400)
    try:
        texte, modele = transcrire_audio(audio, audio.name or "dictee.webm", type_mime, contexte_whisper(projet))
    except ErreurLLM as e:
        return JsonResponse({"erreur": str(e)}, status=502)
    return JsonResponse({"texte": texte, "modele": modele})
