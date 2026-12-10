"""
Estimation automatique d'un projet par l'IA (Groq, via ai.llm.appeler_structure : JSON validé par Pydantic,
relance en cas d'erreur de schéma, fallback entre modèles, attente du quota).

Partage des rôles :
    IA      analyse les données réelles du projet et PROPOSE : hypothèses de paramètres (taux journalier en TND, équipe,
            disponibilité, marge de risque), charge en jours-homme par catégorie, niveau de risque, résumé, hypothèses,
            risques, recommandations.
    Python  fait l'arithmétique (totaux, coût, délai) et vérifie la cohérence avec un ordre de grandeur indépendant
            (méthode Use Case Points, calcul.reference_ucp) : écart > ×3 -> l'IA est invitée à corriger une fois,
            sinon l'écart est signalé dans les avertissements.
Ce n'est pas un modèle d'apprentissage automatique entraîné : c'est une analyse par un modèle de langage, avec hypothèses.
"""
import json
import logging
import math
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ai.llm import appeler_structure
from ai.schemas import sans_accents

logger = logging.getLogger(__name__)

VERSION_PROMPT = "estimation-ia-1.0"
ECART_MAX = Decimal("3")          # charge IA / référence UCP hors de [1/3 ; 3] -> correction demandée

_NIVEAUX = {"faible": "faible", "low": "faible", "bas": "faible", "basse": "faible",
            "moyen": "moyen", "moyenne": "moyen", "medium": "moyen", "modere": "moyen", "moderee": "moyen",
            "eleve": "eleve", "elevee": "eleve", "high": "eleve", "haut": "eleve", "haute": "eleve", "fort": "eleve", "critique": "eleve"}


def _niveau(v):
    return _NIVEAUX.get(sans_accents(str(v)).strip().lower(), v)


class _Base(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class Parametres(_Base):
    taux_journalier_tnd: float = Field(ge=20, le=5000)
    taille_equipe: int = Field(ge=1, le=30)
    disponibilite_pct: int = Field(default=100, ge=10, le=100)
    jours_par_semaine: int = Field(default=5, ge=1, le=7)
    marge_risque_pct: float = Field(ge=0, le=60)
    justification: str = Field(min_length=10, max_length=600)


class Poste(_Base):
    categorie: str = Field(min_length=3, max_length=60)
    charge_jh: float = Field(gt=0, le=20000)
    justification: str = Field(default="", max_length=400)


class Risque(_Base):
    risque: str = Field(min_length=3, max_length=300)
    impact: Literal["faible", "moyen", "eleve"] = "moyen"
    mitigation: str = Field(default="", max_length=300)

    @field_validator("impact", mode="before")
    @classmethod
    def _impact(cls, v):
        return _niveau(v)


class EstimationIA(_Base):
    parametres: Parametres
    postes: list[Poste] = Field(min_length=2, max_length=6)
    niveau_risque: Literal["faible", "moyen", "eleve"]
    justification_risque: str = Field(min_length=10, max_length=600)
    resume: str = Field(min_length=80, max_length=2500)
    hypotheses: list[str] = Field(min_length=1, max_length=10)
    risques: list[Risque] = Field(min_length=1, max_length=8)
    recommandations: list[str] = Field(min_length=1, max_length=8)

    @field_validator("niveau_risque", mode="before")
    @classmethod
    def _niveau_risque(cls, v):
        return _niveau(v)

    @field_validator("hypotheses", "recommandations", mode="before")
    @classmethod
    def _textes(cls, v):
        if isinstance(v, str):
            return [v]
        return [(x.get("texte") or next(iter(x.values()), "")) if isinstance(x, dict) else x for x in (v or [])]


CONSIGNE = """Tu es un chef de projet logiciel senior, expert en estimation de projets en Tunisie.
On te fournit les données RÉELLES d'un projet saisies dans l'outil SmartProjects (description, besoins fonctionnels et non
fonctionnels avec priorité MoSCoW, acteurs, cas d'utilisation, classes, limites des données). Analyse-les et estime le projet.

RÈGLES
- Réponds UNIQUEMENT par un objet JSON valide, sans texte autour ni bloc ```.
- Écris en français, de façon précise et professionnelle.
- Estime la charge à partir du nombre, de la nature et de la complexité des besoins (les besoins « Won't » sont déjà exclus).
- Les données ne contiennent NI taux journalier, NI taille d'équipe, NI marge : propose-les comme HYPOTHÈSES réalistes pour le
  marché tunisien (devise TND) et justifie-les. Ne les présente jamais comme des informations fournies par l'utilisateur.
- "postes" : 3 à 6 catégories de travail (par exemple : Analyse et conception, Développement, Tests et recette,
  Déploiement et formation, Gestion de projet), charge en jours-homme SANS la marge de risque, chacune justifiée.
- Ne calcule PAS de total, de coût ni de délai : l'application les calcule à partir de tes hypothèses et de tes postes.
- Le résumé (5 à 8 phrases) décrit le projet, son périmètre, sa complexité et la démarche ; il ne cite AUCUN montant,
  AUCUNE charge et AUCUN délai chiffrés (ils sont affichés à côté).
- Tiens compte des « limites_des_donnees » : mentionne-les dans les hypothèses et ajuste la marge de risque en conséquence.
- Ne prétends pas être un modèle statistique entraîné : c'est une estimation par analyse, avec hypothèses.

Format attendu :
{
  "parametres": {"taux_journalier_tnd": 0, "taille_equipe": 0, "disponibilite_pct": 100, "jours_par_semaine": 5,
                 "marge_risque_pct": 0, "justification": "pourquoi ces hypothèses"},
  "postes": [{"categorie": "Développement", "charge_jh": 0, "justification": "..."}],
  "niveau_risque": "faible|moyen|eleve",
  "justification_risque": "...",
  "resume": "...",
  "hypotheses": ["..."],
  "risques": [{"risque": "...", "impact": "faible|moyen|eleve", "mitigation": "action concrète"}],
  "recommandations": ["..."]
}
3 à 6 hypothèses, 3 à 5 risques, 3 à 5 recommandations."""


def construire_messages(contexte):
    return [
        {"role": "system", "content": CONSIGNE},
        {"role": "user", "content": "Données du projet :\n" + json.dumps(contexte, ensure_ascii=False, separators=(",", ":"))},
    ]


def _q(v, pas="0.01"):
    return Decimal(str(v)).quantize(Decimal(pas), rounding=ROUND_HALF_UP)


def chiffrer(e):
    """Arithmétique (Python) à partir des hypothèses et des postes de l'IA."""
    p = e.parametres
    taux = _q(p.taux_journalier_tnd, "0.001")
    charge_base = sum((_q(x.charge_jh) for x in e.postes), Decimal("0"))
    marge_pct = _q(p.marge_risque_pct)
    charge = charge_base * (1 + marge_pct / 100)
    capacite = Decimal(p.taille_equipe) * p.jours_par_semaine * Decimal(p.disponibilite_pct) / 100
    semaines = charge / capacite
    cout_total = charge * taux
    postes = [{"libelle": x.categorie, "charge_jh": str(_q(x.charge_jh)), "montant": str(_q(_q(x.charge_jh) * taux, "0.001")),
               "justification": x.justification} for x in e.postes]
    marge_montant = (charge - charge_base) * taux
    if marge_montant:
        postes.append({"libelle": "Imprévus (marge de risque)", "charge_jh": str(_q(charge - charge_base)), "montant": str(_q(marge_montant, "0.001")),
                       "justification": f"{marge_pct.normalize()} % de la charge, hypothèse de l'IA.", "marge": True})
    for i, x in enumerate(postes):
        x["code"] = "marge" if x.get("marge") else str(i + 1)
        x["pct"] = float(_q(100 * Decimal(x["montant"]) / cout_total, "0.1")) if cout_total else 0.0
    return {
        "taux_journalier": taux, "taille_equipe": p.taille_equipe, "disponibilite": p.disponibilite_pct,
        "jours_par_semaine": p.jours_par_semaine, "marge_risque": marge_pct,
        "charge_brute_jh": _q(charge_base), "charge_jh": _q(charge),
        "cout_hors_marge": _q(charge_base * taux, "0.001"), "cout_total": _q(cout_total, "0.001"),
        "duree_semaines": _q(semaines), "jours_ouvres": _q(semaines * p.jours_par_semaine),
        "jours_calendaires": math.ceil(semaines * 7), "postes": postes,
    }


@dataclass
class Resultat:
    estimation: EstimationIA
    chiffres: dict
    modeles: set
    avertissements: list = field(default_factory=list)


def _ecart(charge, reference):
    if not reference or not reference["charge_jh"]:
        return None
    ratio = charge / reference["charge_jh"]
    return ratio if (ratio > ECART_MAX or ratio < 1 / ECART_MAX) else None


def estimer(contexte, reference=None):
    """Appelle l'IA et renvoie un Resultat. Lève ErreurLLM (API) ou ValidationError (réponse inexploitable)."""
    messages = construire_messages(contexte)
    estimation, modele = appeler_structure(messages, EstimationIA)
    modeles, avertissements = {modele}, []
    chiffres = chiffrer(estimation)

    ratio = _ecart(chiffres["charge_brute_jh"], reference)
    if ratio is not None:
        logger.info("Estimation IA : charge %s JH hors de l'ordre de grandeur UCP %s JH, correction demandée",
                    chiffres["charge_brute_jh"], reference["charge_jh"])
        messages += [
            {"role": "assistant", "content": json.dumps(estimation.model_dump(), ensure_ascii=False)},
            {"role": "user", "content": (
                f"Ta charge totale ({chiffres['charge_brute_jh']} jours-homme hors marge) s'écarte fortement de l'ordre de grandeur "
                f"obtenu par la méthode Use Case Points ({reference['charge_jh']} jours-homme). Réexamine les besoins : corrige les "
                "charges si tu les as sur- ou sous-estimées, ou garde-les si tu peux le justifier dans les hypothèses. "
                "Renvoie le JSON COMPLET au même format.")},
        ]
        estimation, modele = appeler_structure(messages, EstimationIA)
        modeles.add(modele)
        chiffres = chiffrer(estimation)
        ratio = _ecart(chiffres["charge_brute_jh"], reference)
        if ratio is not None:
            avertissements.append(
                f"La charge proposée par l'IA ({chiffres['charge_brute_jh']} JH) s'écarte de plus d'un facteur 3 de l'ordre de grandeur "
                f"de la méthode Use Case Points ({reference['charge_jh']} JH) : à vérifier.")
    return Resultat(estimation, chiffres, modeles, avertissements)
