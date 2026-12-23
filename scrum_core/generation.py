"""Génération de user stories à partir des besoins d'un projet SmartProjects.

1. L'utilisateur choisit un de SES projets (Projet_App) qui a des besoins.
2. L'IA regroupe les besoins fonctionnels en epics et écrit des stories au format
   « En tant que … je veux … afin de … », avec des critères d'acceptation Étant donné / Quand / Alors,
   une estimation Fibonacci et une priorité. Les besoins non fonctionnels deviennent des critères ou des notes.
3. L'aperçu est renvoyé tel quel à l'écran : rien n'est enregistré avant la validation (import_apply).
"""
import re

from django.db import transaction

from Chat_App.groq_client import appeler_llm

from .models import FIBONACCI, Epic, StoryStatus, UserStory, nettoyer_recit

MAX_BESOINS = 60
PRIORITE_VERS_SCORE = {"critique": 100, "haute": 75, "moyenne": 50, "basse": 25}


class ErreurGeneration(Exception):
    pass


def sources_disponibles(user):
    from Projet_App.models import Projet
    sources = []
    for projet in Projet.objects.filter(proprietaire=user).order_by("-updated_at" if hasattr(Projet, "updated_at") else "-id"):
        besoins = list(projet.besoins.values_list("type_besoin", flat=True))
        if besoins:
            sources.append({"id": projet.id, "nom": projet.nom,
                            "besoins_fonctionnels": besoins.count("F"),
                            "besoins_non_fonctionnels": besoins.count("NF")})
    return sources


CONSIGNE = """Tu es un Product Owner senior. À partir des besoins d'un projet, écris le Product Backlog en user stories.

Règles :
- Regroupe les stories en 2 à 6 epics (grands objectifs métier). Chaque besoin fonctionnel est couvert par au moins une story.
- Une story = UNE capacité utile pour UN rôle précis (jamais « utilisateur » si un rôle plus précis existe).
- "titre" : 3 à 8 mots, verbe à l'infinitif (ex. « Réserver un exemplaire »).
- "persona" : le rôle seul (ex. « étudiant »), "action" : ce qu'il veut faire, sans « je veux »,
  "benefit" : la valeur métier réelle, sans « afin de » (pas de « gagner du temps » générique).
- "criteres" : 2 à 4 critères d'acceptation testables, chacun en une phrase
  « Étant donné …, quand …, alors … ». Inclure un cas d'erreur ou un cas limite quand c'est pertinent.
- Les besoins non fonctionnels (performance, sécurité…) deviennent des critères des stories concernées, pas des stories.
- "points" : estimation relative Fibonacci (1, 2, 3, 5, 8, 13). Au-delà de 8, découpe la story.
- "priorite" : "critique", "haute", "moyenne" ou "basse" (reprends la priorité du besoin source).
- Stories INVEST : indépendantes, négociables, valorisables, estimables, petites, testables.
- Écris en français.

Réponds UNIQUEMENT par un objet JSON :
{"epics": [{"titre": "...", "description": "...", "stories": [
  {"titre": "...", "persona": "...", "action": "...", "benefit": "...",
   "criteres": ["Étant donné ..., quand ..., alors ..."], "points": 3, "priorite": "haute"}]}]}"""


def _texte_besoins(projet):
    lignes = [f"Projet : {projet.nom}", f"Description : {projet.description or '—'}", "", "Besoins fonctionnels :"]
    besoins = list(projet.besoins.all()[:MAX_BESOINS])
    for b in besoins:
        if b.type_besoin == "F":
            lignes.append(f"- [{b.get_priorite_display()}] {b.titre}" + (f" : {b.description}" if b.description else ""))
    nf = [b for b in besoins if b.type_besoin == "NF"]
    if nf:
        lignes += ["", "Besoins non fonctionnels :"]
        lignes += [f"- {b.titre}" + (f" : {b.description}" if b.description else "") for b in nf]
    return "\n".join(lignes)


def _points(valeur):
    try:
        v = int(float(valeur))
    except (TypeError, ValueError):
        return 0
    if v <= 0:
        return 0
    return min(FIBONACCI, key=lambda f: (abs(f - v), -f))   # valeur Fibonacci la plus proche (4 -> 5)


def _priorite(valeur):
    if isinstance(valeur, (int, float)):
        return max(1, min(100, int(valeur)))
    return PRIORITE_VERS_SCORE.get(str(valeur or "").strip().lower(), 50)


def _criteres(valeur):
    if isinstance(valeur, str):
        valeur = [l for l in valeur.splitlines()]
    lignes = []
    for c in valeur or []:
        c = re.sub(r"^\s*([-*•]|\d+[.)])\s*", "", str(c)).strip()
        if c:
            lignes.append(c)
    return "\n".join(lignes)


def normaliser_story(brut):
    """Une story de l'IA (ou de l'aperçu modifié) -> champs du modèle, nettoyés. None si incomplète."""
    if not isinstance(brut, dict):
        return None
    story = {
        "title": str(brut.get("title") or brut.get("titre") or "").strip()[:200],
        "persona": nettoyer_recit("persona", str(brut.get("persona") or ""))[:80] or "utilisateur",
        "action": nettoyer_recit("action", str(brut.get("action") or "")),
        "benefit": nettoyer_recit("benefit", str(brut.get("benefit") or brut.get("benefice") or "")),
        "acceptance_criteria": _criteres(brut.get("acceptance_criteria", brut.get("criteres"))),
        "story_points": _points(brut.get("story_points", brut.get("points"))),
        "priority": _priorite(brut.get("priority", brut.get("priorite"))),
    }
    if not (story["title"] and story["action"] and story["benefit"]):
        return None
    return story


def proposer_stories(user, source_id, projet_scrum):
    from Projet_App.models import Projet
    try:
        source = Projet.objects.get(pk=source_id, proprietaire=user)
    except (Projet.DoesNotExist, ValueError, TypeError):
        from django.http import Http404
        raise Http404("Projet introuvable.")
    if not source.besoins.filter(type_besoin="F").exists():
        raise ErreurGeneration("Ce projet n'a pas encore de besoins fonctionnels : générez-les d'abord depuis son chat.")

    donnees, modele = appeler_llm([
        {"role": "system", "content": CONSIGNE},
        {"role": "user", "content": _texte_besoins(source)},
    ], format_json=True)

    epics = []
    for e in (donnees or {}).get("epics") or []:
        if not isinstance(e, dict):
            continue
        stories = [s for s in (normaliser_story(x) for x in e.get("stories") or []) if s]
        if stories:
            epics.append({"title": str(e.get("titre") or e.get("title") or "Epic").strip()[:150],
                          "description": str(e.get("description") or "").strip(),
                          "stories": stories})
    if not epics:
        raise ErreurGeneration("L'IA n'a proposé aucune story exploitable. Réessayez.")
    existants = set(projet_scrum.stories.values_list("title", flat=True))
    for e in epics:
        for s in e["stories"]:
            s["deja_present"] = s["title"] in existants
    return {"source": source.nom, "modele": modele, "epics": epics}


def enregistrer_import(projet, epics):
    """Crée les epics (ou réutilise celles du même titre) et les stories, en fin de backlog."""
    creees = []
    with transaction.atomic():
        rang = (projet.stories.order_by("-order").values_list("order", flat=True).first() or 0)
        for e in epics:
            if not isinstance(e, dict):
                continue
            stories = [s for s in (normaliser_story(x) for x in e.get("stories") or []) if s]
            if not stories:
                continue
            titre = str(e.get("title") or e.get("titre") or "").strip()[:150]
            epic = None
            if titre:
                epic = projet.epics.filter(title__iexact=titre).first() or Epic.objects.create(
                    project=projet, title=titre, description=str(e.get("description") or "").strip())
            for s in stories:
                rang += 1
                st = UserStory.objects.create(project=projet, epic=epic, status=StoryStatus.BACKLOG, order=rang, **s)
                creees.append(st.id)
    return {"stories": creees, "count": len(creees)}
