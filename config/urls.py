from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from Projet_App.views import DashboardView, PaletteRechercheView, RechercheGlobaleView

urlpatterns = [
    path("admin/", admin.site.urls),
    # La page d'accueil redirige vers le tableau de bord
    path("", RedirectView.as_view(pattern_name="dashboard"), name="accueil"),
    path("tableau-de-bord/", DashboardView.as_view(), name="dashboard"),
    path("recherche/", RechercheGlobaleView.as_view(), name="recherche"),
    path("recherche/palette/", PaletteRechercheView.as_view(), name="palette_recherche"),
    path("compte/", include("Compte_App.urls")),
    path("projets/", include("Projet_App.urls")),
    # Le chat, les besoins et les diagrammes appartiennent toujours à un projet,
    # donc leurs URLs commencent par projets/<id du projet>/...
    path("projets/<int:projet_pk>/chat/", include("Chat_App.urls")),
    path("projets/<int:projet_pk>/besoins/", include("Besoin_App.urls")),
    path("projets/<int:projet_pk>/diagrammes/", include("Diagramme_App.urls")),
    path("projets/<int:projet_pk>/estimation/", include("Estimation_App.urls")),
    path("aide/", include("Estimation_App.urls_aide")),   # bouton « Help » : réclamations
]
