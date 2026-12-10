"""
Déclencheur A : lance l'estimation automatique dès que la génération IA d'un projet (Chat_App) vient de se terminer.

Pourquoi un middleware : la fin de génération est enregistrée par Chat_App/jobs.py avec `.update()`, qui n'émet aucun
signal Django. Plutôt que de modifier le code de l'équipe, on observe les deux réponses qui concluent une génération :
    - vue `generer` (mode synchrone, formulaire sans JavaScript) ;
    - vue `resultat_generation` (mode asynchrone : page appelée par le navigateur à la fin de la barre de progression).
Si la dernière génération du projet est « terminee », l'estimation est lancée en tâche de fond (si elle n'est pas à jour).

Garanties : n'agit que sur ces deux vues, jamais sans clé Groq (rien à appeler), et n'interrompt jamais la réponse.
"""
import logging

from django.conf import settings

logger = logging.getLogger(__name__)

VUES_FIN_DE_GENERATION = {"generer", "resultat_generation"}


class DeclencheurEstimationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        reponse = self.get_response(request)
        try:
            self._declencher(request)
        except Exception:  # noqa: BLE001 - l'estimation ne doit jamais casser une page de l'équipe
            logger.exception("Déclenchement automatique de l'estimation impossible")
        return reponse

    def _declencher(self, request):
        match = getattr(request, "resolver_match", None)
        if (match is None or match.url_name not in VUES_FIN_DE_GENERATION or not settings.GROQ_API_KEY
                or not request.user.is_authenticated or request.POST.get("async") == "1"):
            return
        from Chat_App.models import Generation
        from Projet_App.models import Projet

        from . import taches

        projet = Projet.objects.filter(pk=match.kwargs.get("projet_pk"), proprietaire=request.user).first()
        if projet is None:
            return
        gen = Generation.objects.filter(projet=projet).first()                   # la plus récente
        # Pas de contrôle de date : jobs.py met à jour Generation par .update() (updated_at inchangé). assurer() est
        # idempotent grâce à l'empreinte : si l'estimation est déjà à jour, rien n'est relancé.
        if gen and gen.statut == "terminee":
            taches.assurer(projet, "generation")
