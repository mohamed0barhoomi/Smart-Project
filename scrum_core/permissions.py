"""Qui voit quoi dans le module Scrum.

- Un utilisateur ne voit que les projets Scrum dont il est membre (le créateur devient Product Owner).
- Le superutilisateur (administrateur de la plateforme) voit tout.
- Actions sensibles : modifier/supprimer un projet = Product Owner ; gérer l'équipe = Product Owner ou Scrum Master.
"""
from rest_framework.permissions import BasePermission

from .models import Project, ScrumRole


def projets_visibles(user):
    if not user or not user.is_authenticated:
        return Project.objects.none()
    if user.is_superuser:
        return Project.objects.all()
    return Project.objects.filter(members__user=user).distinct()


def role_dans(user, projet):
    """Rôle Scrum de l'utilisateur dans le projet (« PO », « SM », « DEV ») ou None."""
    if user.is_superuser:
        return ScrumRole.PRODUCT_OWNER
    membre = projet.members.filter(user=user).first()
    return membre.role if membre else None


def a_le_role(user, projet, *roles):
    return role_dans(user, projet) in roles


class EstMembre(BasePermission):
    message = "Vous n'êtes pas membre de ce projet."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)
