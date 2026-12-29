from django.urls import path

from .views import (createEntreprise, deleteEntreprise, detailEntreprise,
                    listEntreprises, updateEntreprise)
from .views_projet import brouillonMessage, choisirProjet, planAction, recommandationsProjet, recommandationsRelation

app_name = "entreprise"

urlpatterns = [
    path('', listEntreprises, name='entreprise_list'),
    # Recommandations : toujours pour un projet de l'utilisateur
    path('recommandations/', choisirProjet, name='recommandations_projets'),
    path('recommandations/<int:projet_pk>/', recommandationsProjet, name='recommandations'),
    path('recommandations/<int:projet_pk>/plan/', planAction, name='plan_action'),
    path('recommandations/<int:projet_pk>/message/<int:entreprise_pk>/', brouillonMessage, name='brouillon_message'),
    path('recommandations/<int:projet_pk>/<slug:relation_code>/', recommandationsRelation, name='recommandations_relation'),
    path('ajouter/', createEntreprise, name='entreprise_create'),
    path('<int:pk>/', detailEntreprise, name='entreprise_detail'),
    path('<int:pk>/modifier/', updateEntreprise, name='entreprise_update'),
    path('<int:pk>/supprimer/', deleteEntreprise, name='entreprise_delete'),
]
