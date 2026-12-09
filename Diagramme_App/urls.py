from django.urls import path

from .views import (DiagrammeCreateView, DiagrammeDeleteView, DiagrammeDetailView,
                    DiagrammeListView, DiagrammeUpdateView, ameliorer_ia, annuler_amelioration, apercu,
                    appliquer_amelioration, etat_amelioration, proposer_amelioration, code_vers_modele, exporter,
                    matrice_tracabilite, modele_vers_code, restaurer, sauvegarder, versions)

# Toutes ces URLs sont précédées de  projets/<projet_pk>/diagrammes/
urlpatterns = [
    path("", DiagrammeListView.as_view(), name="diagramme_list"),
    path("<int:pk>/", DiagrammeDetailView.as_view(), name="diagramme_detail"),
    path("ajouter/", DiagrammeCreateView.as_view(), name="diagramme_create"),
    path("tracabilite/", matrice_tracabilite, name="matrice_tracabilite"),
    path("modifier/<int:pk>/", DiagrammeUpdateView.as_view(), name="diagramme_update"),
    path("supprimer/<int:pk>/", DiagrammeDeleteView.as_view(), name="diagramme_delete"),
    # API de l'éditeur
    path("apercu/", apercu, name="diagramme_apercu"),
    path("modele/code/", modele_vers_code, name="diagramme_modele_code"),
    path("code/modele/", code_vers_modele, name="diagramme_code_modele"),
    path("<int:pk>/sauvegarder/", sauvegarder, name="diagramme_sauvegarder"),
    path("<int:pk>/versions/", versions, name="diagramme_versions"),
    path("<int:pk>/versions/<int:numero>/restaurer/", restaurer, name="diagramme_restaurer"),
    path("<int:pk>/export/<str:fmt>/", exporter, name="diagramme_export"),
    path("<int:pk>/ameliorer/", ameliorer_ia, name="diagramme_ameliorer"),     # direct (sans aperçu) : conservé tel quel
    path("<int:pk>/proposer/", proposer_amelioration, name="diagramme_proposer"),
    path("<int:pk>/proposer/<str:tache>/", etat_amelioration, name="diagramme_proposition"),
    path("<int:pk>/proposer/<str:tache>/annuler/", annuler_amelioration, name="diagramme_proposition_annuler"),
    path("<int:pk>/proposer/<str:tache>/appliquer/", appliquer_amelioration, name="diagramme_proposition_appliquer"),
]
