from django.urls import path

from .views import chat, generer, resultat_generation, statut_generation, transcrire, vider_chat

# Précédées de  projets/<projet_pk>/chat/
urlpatterns = [
    path("", chat, name="chat"),
    path("generer/", generer, name="generer"),
    path("generer/statut/<int:pk>/", statut_generation, name="statut_generation"),
    path("generer/resultat/<int:pk>/", resultat_generation, name="resultat_generation"),
    path("vider/", vider_chat, name="vider_chat"),
    path("transcrire/", transcrire, name="transcrire"),   # dictée vocale (speech to text)
]
