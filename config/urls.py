from django.contrib import admin
from django.urls import include, path

from Projet_App.views import DashboardView, PaletteRechercheView, RechercheGlobaleView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("tableau-de-bord/", DashboardView.as_view(), name="dashboard"),
    path("recherche/", RechercheGlobaleView.as_view(), name="recherche"),
    path("recherche/palette/", PaletteRechercheView.as_view(), name="palette_recherche"),
    path("compte/", include("Compte_App.urls")),
    path("projets/", include("Projet_App.urls")),
    # Le chat, les besoins, les diagrammes et l'estimation appartiennent toujours à un projet,
    # donc leurs URLs commencent par projets/<id du projet>/...
    path("projets/<int:projet_pk>/chat/", include("Chat_App.urls")),
    path("projets/<int:projet_pk>/besoins/", include("Besoin_App.urls")),
    path("projets/<int:projet_pk>/diagrammes/", include("Diagramme_App.urls")),
    path("projets/<int:projet_pk>/estimation/", include("Estimation_App.urls")),
    path("aide/", include("Estimation_App.urls_aide")),   # bouton « Help » : réclamations
    # Abonnements : plans, souscription, paiements
    path("abonnements/", include("AbonnementsApp.urls")),
    path("entreprises/", include("EntreprisesApp.urls")),
    # Utilisateurs : accueil, connexion, tableau de bord, profil (page d'accueil du site : "")
    path("", include("UtilisateursApp.urls")),
]
