from django.urls import path

from .views import (EstimationDetailView, EstimationExportView, EstimationHistoriqueView, EstimationPageView,
                    EstimationRelancerView, EstimationStatutView, EstimationValiderView)

# Toutes ces URLs sont précédées de  projets/<projet_pk>/estimation/  (voir config/urls.py)
urlpatterns = [
    path("", EstimationPageView.as_view(), name="estimation_accueil"),
    path("relancer/", EstimationRelancerView.as_view(), name="estimation_relancer"),
    path("historique/", EstimationHistoriqueView.as_view(), name="estimation_historique"),
    path("<int:pk>/", EstimationDetailView.as_view(), name="estimation_detail"),
    path("<int:pk>/statut/", EstimationStatutView.as_view(), name="estimation_statut"),
    path("<int:pk>/valider/", EstimationValiderView.as_view(), name="estimation_valider"),
    path("<int:pk>/export/", EstimationExportView.as_view(), name="estimation_export"),
]
