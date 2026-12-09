"""
« Améliorer avec l'IA » : propositions calculées en arrière-plan, appliquées seulement après validation.

    1. proposer()   démarre une tâche (thread) : l'IA modifie le diagramme, le résultat est converti en modèle visuel,
                    comparé à l'état actuel (éléments ajoutés / modifiés / supprimés). RIEN n'est enregistré.
    2. etat()       permet à l'éditeur de suivre la progression (barre + compte à rebours du quota Groq).
    3. L'utilisateur voit l'aperçu des changements, puis « Appliquer » (vue `appliquer_amelioration`) ou « Annuler ».

L'état des tâches est dans le cache Django (une heure) : la tâche ne touche jamais la base de données.
"""
import logging
import re
import threading
import uuid

from django.conf import settings
from django.core.cache import cache
from pydantic import ValidationError

from ai import modele_diagramme
from ai.amelioration import ameliorer
from ai.pipeline import PipelineError
from ai.schemas import sans_accents
from Chat_App.groq_client import ErreurLLM, definir_signal_attente

logger = logging.getLogger(__name__)
DUREE = 3600


def _cle(tache):
    return f"amelioration-ia:{tache}"


def lire(tache):
    return cache.get(_cle(tache))


def _ecrire(tache, **champs):
    etat = cache.get(_cle(tache)) or {}
    if etat.get("statut") == "annulee":                 # l'utilisateur a annulé : on ne ressuscite pas la tâche
        return
    etat.update(champs)
    cache.set(_cle(tache), etat, DUREE)


def creer(utilisateur_id, diagramme_id, instruction):
    tache = uuid.uuid4().hex
    cache.set(_cle(tache), {"utilisateur": utilisateur_id, "diagramme": diagramme_id, "instruction": instruction, "statut": "en_cours",
                            "pct": 5, "message": "Préparation de la demande…", "proposition": None, "erreur": "", "appliquee": False}, DUREE)
    return tache


def annuler(tache):
    etat = cache.get(_cle(tache))
    if etat:
        etat.update(statut="annulee", message="Annulé.")
        cache.set(_cle(tache), etat, DUREE)


def contexte_besoins(projet, maximum=40):
    """Besoins fonctionnels du projet pour l'IA : texte « - BF-01 : titre » et dictionnaire {« BF-01 » : pk}."""
    from Besoin_App.models import Besoin
    lignes, codes = [], {}
    for rang, (pk, titre) in enumerate(Besoin.objects.filter(projet=projet, type_besoin="F").order_by("pk").values_list("pk", "titre"), 1):
        code = f"BF-{rang:02d}"
        codes[code] = pk
        if rang <= maximum:
            lignes.append(f"- {code} : {titre}")
    return "\n".join(lignes), codes


def _code(texte):
    """« bf1 », « BF-1 », « BF‑01 » -> « BF-01 »."""
    m = re.search(r"(\d+)", str(texte))
    return f"BF-{int(m.group(1)):02d}" if m else ""


def _cle(nom):
    return re.sub(r"\s+", " ", sans_accents(nom).strip().lower())


def appliquer_liens(modele, liens, codes):
    """Reporte sur le modèle les liens cas -> besoins renvoyés par l'IA (codes « BF-01 » traduits en pk). Les cas sont retrouvés par leur nom."""
    if not modele or not liens:
        return modele
    cas = {_cle(e.get("nom", "")): e for e in modele.get("elements", []) if e.get("kind") == "usecase"}
    for nom, besoins in liens:
        element = cas.get(_cle(nom))
        if not element:
            continue
        for code in besoins:
            pk = codes.get(_code(code))
            if pk and pk not in element.setdefault("besoins", []):
                element["besoins"].append(pk)
    return modele


def _executer(tache, code, instruction, contexte, type_diagramme, ancien_modele, codes=None):
    def progression(pct, message):
        _ecrire(tache, pct=pct, message=message)

    def attente_quota(restant):
        _ecrire(tache, message=f"Limite de l'API atteinte, nouvel essai dans {restant} s…")
    definir_signal_attente(attente_quota)
    try:
        resultat = ameliorer(code, instruction, contexte, progression=progression)
        progression(90, "Préparation de l'aperçu des changements…")
        nouveau, erreur_conv = modele_diagramme.convertir_code(resultat.plantuml, type_diagramme)
        diff = None
        if nouveau is not None:
            nouveau = modele_diagramme.fusionner_positions(nouveau, ancien_modele)
            if type_diagramme == "usecase":
                nouveau = appliquer_liens(nouveau, resultat.liens, codes or {})
            if ancien_modele is not None:
                diff = modele_diagramme.comparer(ancien_modele, nouveau)
        _ecrire(tache, statut="terminee", pct=100, message="Proposition prête.", proposition={
            "code": resultat.plantuml, "modele": nouveau, "conversion_erreur": erreur_conv, "diff": diff, "resume": resultat.resume})
    except ErreurLLM as e:
        _ecrire(tache, statut="erreur", erreur=f"L'IA n'a pas pu répondre : {e}")
    except PipelineError as e:
        _ecrire(tache, statut="erreur", erreur=str(e))
    except ValidationError:
        _ecrire(tache, statut="erreur", erreur="L'IA a renvoyé une réponse inexploitable. Réessayez ou reformulez votre demande.")
    except Exception as e:  # noqa: BLE001 - dernier filet : jamais d'échec silencieux
        logger.exception("Erreur inattendue pendant l'amélioration d'un diagramme")
        _ecrire(tache, statut="erreur", erreur=f"La réponse de l'IA n'a pas pu être traitée ({e}). Réessayez.")
    finally:
        definir_signal_attente(None)


def proposer(utilisateur_id, diagramme_id, code, instruction, contexte, type_diagramme, ancien_modele, codes=None):
    """Démarre la tâche et renvoie son identifiant. En tests (IA_TACHES_SYNCHRONES) elle s'exécute avant de rendre la main."""
    tache = creer(utilisateur_id, diagramme_id, instruction)
    args = (tache, code, instruction, contexte, type_diagramme, ancien_modele, codes)
    if getattr(settings, "IA_TACHES_SYNCHRONES", False):
        _executer(*args)
    else:
        threading.Thread(target=_executer, args=args, daemon=True).start()
    return tache
