from django.urls import path

from .views import ReclamationCreateView, ReclamationListView

# Précédées de  aide/  (voir config/urls.py) : le bouton « Help » est accessible depuis toutes les pages
urlpatterns = [
    path("reclamation/", ReclamationCreateView.as_view(), name="reclamation_create"),
    path("reclamations/", ReclamationListView.as_view(), name="reclamation_list"),
]
