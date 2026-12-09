"""Appel du LLM avec sortie structurée : JSON -> validation Pydantic -> relance avec le message d'erreur."""
import json
import logging

from pydantic import ValidationError

from Chat_App.groq_client import appeler_llm

from .prompts import correction

logger = logging.getLogger(__name__)

TENTATIVES_SCHEMA = 3


def resumer_erreurs(e: ValidationError):
    """Erreurs Pydantic en texte court : « chemin.du.champ : message »."""
    lignes = []
    for err in e.errors()[:12]:
        chemin = ".".join(str(p) for p in err["loc"]) or "(racine)"
        lignes.append(f"- {chemin} : {err['msg']}")
    return "\n".join(lignes)


def appeler_structure(messages, schema, tentatives=TENTATIVES_SCHEMA):
    """Renvoie (objet validé, nom du modèle). Si le JSON ne respecte pas le schéma, l'erreur est renvoyée
    au LLM pour correction (max `tentatives` appels). Lève ErreurLLM (API) ou ValidationError (3 échecs)."""
    messages = list(messages)
    for essai in range(1, tentatives + 1):
        donnees, modele = appeler_llm(messages, format_json=True)
        try:
            return schema.model_validate(donnees), modele
        except ValidationError as e:
            logger.warning("Schéma %s invalide (essai %s/%s) : %s", schema.__name__, essai, tentatives, resumer_erreurs(e))
            if essai == tentatives:
                raise
            messages += [
                {"role": "assistant", "content": json.dumps(donnees, ensure_ascii=False)},
                {"role": "user", "content": correction.schema_invalide(resumer_erreurs(e))},
            ]
