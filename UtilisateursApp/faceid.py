"""
Connexion par Face ID (US-30) avec la webcam.

1. Enregistrement (page « Mon profil ») : face-api.js détecte le visage dans le navigateur
   et le transforme en une « empreinte » de 128 nombres. On enregistre seulement ces nombres
   (pas de photo) dans le modèle VisageUtilisateur.
2. Connexion : on calcule l'empreinte du visage devant la caméra et on cherche
   l'utilisateur dont l'empreinte est la plus proche (distance euclidienne).
   Si la distance est sous le SEUIL, c'est la même personne : on la connecte.
"""
import json
import math

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import VisageUtilisateur

SEUIL = 0.5          # face-api.js : < 0.6 = même personne ; 0.5 est plus strict
TAILLE = 128


def _lire_descripteur(request):
    """Renvoie la liste de 128 nombres envoyée par le navigateur, ou None si elle est invalide."""
    try:
        descripteur = json.loads(request.body)["descripteur"]
        if len(descripteur) == TAILLE and all(isinstance(x, (int, float)) for x in descripteur):
            return [float(x) for x in descripteur]
    except (ValueError, KeyError, TypeError):
        pass
    return None


def distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


@login_required
@require_POST
def enregistrerVisage(request):
    descripteur = _lire_descripteur(request)
    if descripteur is None:
        return JsonResponse({"ok": False, "erreur": "Visage non détecté, réessayez."}, status=400)
    VisageUtilisateur.objects.update_or_create(user=request.user, defaults={"descripteur": descripteur})
    messages.success(request, "Face ID est activé : vous pouvez vous connecter avec votre visage.")
    return JsonResponse({"ok": True})


@login_required
@require_POST
def supprimerVisage(request):
    VisageUtilisateur.objects.filter(user=request.user).delete()
    messages.success(request, "Face ID est désactivé pour votre compte.")
    return redirect("utilisateur:profil")


@require_POST
def connexionVisage(request):
    descripteur = _lire_descripteur(request)
    if descripteur is None:
        return JsonResponse({"ok": False, "erreur": "Visage non détecté, réessayez."}, status=400)

    meilleur, meilleure_distance = None, SEUIL
    for visage in VisageUtilisateur.objects.select_related("user").filter(user__is_active=True):
        d = distance(descripteur, visage.descripteur)
        if d < meilleure_distance:
            meilleur, meilleure_distance = visage, d

    if meilleur is None:
        return JsonResponse({"ok": False, "erreur": "Visage non reconnu. Activez Face ID dans votre profil "
                                                    "ou connectez-vous avec votre mot de passe."}, status=401)
    meilleur.last_used = timezone.now()
    meilleur.save(update_fields=["last_used"])
    login(request, meilleur.user, backend="django.contrib.auth.backends.ModelBackend")
    return JsonResponse({"ok": True, "redirection": reverse("utilisateur:dashboard")})
