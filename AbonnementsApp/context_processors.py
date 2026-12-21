"""Variable {{ essai }} disponible dans tous les templates (carte « Essai gratuit » du menu latéral)."""
from django.utils.functional import SimpleLazyObject

from .essai import etat_essai


def essai(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    # Calculé seulement si un template l'utilise
    return {"essai": SimpleLazyObject(lambda: etat_essai(user))}
