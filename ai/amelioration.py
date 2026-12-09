"""
Amélioration d'un diagramme existant par l'IA.

Même garde-fous que le pipeline de génération : réponse JSON validée (Pydantic), code PlantUML compilé avec
plantuml.jar, et jusqu'à 3 tentatives de correction en renvoyant l'erreur au LLM. Un code non compilable
n'est jamais renvoyé : on lève PipelineError.
"""
import logging
from dataclasses import dataclass, field

from . import plantuml
from .llm import appeler_structure
from .pipeline import PipelineError
from .prompts import amelioration as p_amelioration, correction
from .schemas import DiagrammeAmeliore

logger = logging.getLogger(__name__)

TENTATIVES = 3


@dataclass
class ResultatAmelioration:
    plantuml: str
    resume: str
    modeles: set = field(default_factory=set)
    liens: list = field(default_factory=list)       # [(nom du cas, [codes de besoins])] renvoyés par l'IA


def _normaliser(code):
    return "\n".join(ligne.rstrip() for ligne in code.strip().splitlines())


def ameliorer(code, instruction, contexte="", progression=None):
    """Renvoie un ResultatAmelioration. Lève ErreurLLM (API) ou PipelineError (PlantUML invalide / aucun changement).
    `progression(pourcentage, message)` (facultatif) est appelée à chaque étape."""
    def avancer(pct, message):
        if progression:
            progression(pct, message)

    messages = p_amelioration.construire_messages(code, instruction, contexte)
    modeles, derniere_erreur = set(), ""
    for essai in range(1, TENTATIVES + 1):
        avancer(25 if essai == 1 else 60, "L'IA modifie le diagramme…" if essai == 1 else f"L'IA corrige le PlantUML (essai {essai}/{TENTATIVES})…")
        reponse, modele = appeler_structure(messages, DiagrammeAmeliore)
        modeles.add(modele)
        avancer(75, "Vérification du PlantUML…")
        v = plantuml.verifier(reponse.plantuml)
        if v.valide:
            if _normaliser(reponse.plantuml) == _normaliser(code):
                raise PipelineError("L'IA n'a apporté aucune modification : reformulez votre instruction.")
            return ResultatAmelioration(reponse.plantuml, reponse.resume, modeles, [(l.cas, l.besoins) for l in reponse.liens])
        derniere_erreur = plantuml.formater_erreur(v, reponse.plantuml)
        logger.info("Amélioration : PlantUML invalide (essai %s/%s) : %s", essai, TENTATIVES, derniere_erreur)
        messages += [
            {"role": "assistant", "content": '{"plantuml": ' + _json(reponse.plantuml) + '}'},
            {"role": "user", "content": correction.plantuml_invalide(derniere_erreur, reponse.plantuml)
                .replace("Corrige ton JSON (noms, types, relations)", "Corrige le code")
                .replace("renvoie le JSON COMPLET des deux diagrammes", 'renvoie le JSON {"plantuml": "...", "resume": "..."}')},
        ]
    raise PipelineError(f"L'IA n'a pas produit un PlantUML valide après {TENTATIVES} tentatives ({derniere_erreur}).")


def _json(texte):
    import json
    return json.dumps(texte, ensure_ascii=False)
