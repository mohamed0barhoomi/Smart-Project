from django.urls import path

from .views import BesoinCreateView, BesoinEditionInlineView, BesoinDeleteView, BesoinDetailView, BesoinListView, BesoinUpdateView

# Toutes ces URLs sont précédées de  projets/<projet_pk>/besoins/  (voir config/urls.py)
urlpatterns = [
    path("", BesoinListView.as_view(), name="besoin_list"),
    path("<int:pk>/", BesoinDetailView.as_view(), name="besoin_detail"),
    path("ajouter/", BesoinCreateView.as_view(), name="besoin_create"),
    path("modifier/<int:pk>/", BesoinUpdateView.as_view(), name="besoin_update"),
    path("<int:pk>/inline/", BesoinEditionInlineView.as_view(), name="besoin_inline"),
    path("supprimer/<int:pk>/", BesoinDeleteView.as_view(), name="besoin_delete"),
]
