from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def landing_page(request):
    """Dashboard principal du Module 4 : Gestion de Projet Agile Scrum."""
    return render(request, 'scrum/workspace.html', {'onglet': 'scrum'})


@login_required
def workspace(request):
    """Espace de travail Scrum (CRUD, Kanban, Burndown, Planning Poker, Décisionnel)."""
    return render(request, 'scrum/workspace.html', {'onglet': 'scrum'})


# Alias conservé pour compatibilité avec les anciennes routes
app_home = workspace
