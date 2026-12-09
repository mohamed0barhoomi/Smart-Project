"""
Pipeline IA en 3 étapes :

    1. analyse du prompt   -> Analyse   (domaine, acteurs, entités, actions, contraintes)
    2. besoins             -> Besoins   (BF « Le système doit… », BNF ISO 25010 mesurables, MoSCoW)
    3. diagrammes          -> Diagrammes -> PlantUML, compilé avec plantuml.jar, corrigé jusqu'à 3 fois

Chaque étape produit un JSON validé par un schéma Pydantic. Un prompt trop vague arrête le pipeline avec
`ClarificationNecessaire` (questions à poser à l'utilisateur) au lieu de générer n'importe quoi.
Le module est indépendant des modèles Django : l'enregistrement en base se fait dans Chat_App/generateur.py.
"""
import json
import logging
from dataclasses import dataclass, field


from . import coherence, plantuml, rendu
from Chat_App.groq_client import definir_signal_attente

from .llm import appeler_structure
from .prompts import VERSION, analyse as p_analyse, besoins as p_besoins, correction, diagrammes as p_diagrammes
from .schemas import Analyse, Besoins, Diagrammes

logger = logging.getLogger(__name__)

TENTATIVES_DIAGRAMMES = 3


class PipelineError(Exception):
    """Le pipeline n'a pas pu produire un résultat fiable (le générateur historique prend alors le relais)."""


class ClarificationNecessaire(Exception):
    """Le prompt est trop vague : `questions` doit être posée à l'utilisateur."""

    def __init__(self, questions):
        super().__init__("Description insuffisante")
        self.questions = questions


@dataclass
class Resultat:
    analyse: Analyse
    besoins: Besoins
    diagrammes: Diagrammes
    plantuml_usecase: str
    plantuml_classes: str
    avertissements: list = field(default_factory=list)
    modeles: set = field(default_factory=set)
    version_prompts: str = VERSION


def _json(objet):
    return json.dumps(objet.model_dump(), ensure_ascii=False, separators=(",", ":"))


def generer(texte_projet, titre_systeme, progression=None):
    """Exécute le pipeline complet. `progression(etape, pourcentage, message)` est appelée à chaque étape."""
    def avancer(etape, pct, message):
        logger.info("[pipeline %s] %s", VERSION, message)
        if progression:
            progression(etape, pct, message)

    modeles, avertissements = set(), []
    etat = {"etape": "analyse", "pct": 10}

    def attente_quota(restant):
        # Limite de débit de l'API : le compte à rebours s'affiche dans la barre de progression
        if progression:
            progression(etat["etape"], etat["pct"], f"Limite de l'API atteinte, nouvel essai dans {restant} s…")
    definir_signal_attente(attente_quota)
    try:
        return _generer(texte_projet, titre_systeme, avancer, modeles, avertissements, etat)
    finally:
        definir_signal_attente(None)


def _generer(texte_projet, titre_systeme, avancer_brut, modeles, avertissements, etat):
    def avancer(etape, pct, message):
        etat["etape"], etat["pct"] = etape, pct
        avancer_brut(etape, pct, message)

    # --- 1. Analyse -----------------------------------------------------------------
    avancer("analyse", 10, "Analyse du projet…")
    analyse, modele = appeler_structure(p_analyse.construire_messages(texte_projet), Analyse)
    modeles.add(modele)
    if not analyse.suffisant:
        raise ClarificationNecessaire(analyse.questions_clarification)

    # --- 2. Besoins -----------------------------------------------------------------
    avancer("besoins", 35, "Génération des besoins…")
    besoins, modele = appeler_structure(p_besoins.construire_messages(_json(analyse)), Besoins)
    modeles.add(modele)

    # --- 3. Diagrammes (avec boucle d'auto-correction) -------------------------------
    avancer("diagrammes", 60, "Génération des diagrammes…")
    messages = p_diagrammes.construire_messages(_json(analyse), json.dumps(
        [{"id": b.id, "titre": b.titre, "acteurs": b.acteurs} for b in besoins.besoins_fonctionnels], ensure_ascii=False, separators=(",", ":")))
    acteurs_analyse = [a.nom for a in analyse.acteurs]
    entites_analyse = [e.nom for e in analyse.entites]
    diagrammes = code_uc = code_cl = None
    problemes_restants = []

    for essai in range(1, TENTATIVES_DIAGRAMMES + 1):
        diagrammes, modele = appeler_structure(messages, Diagrammes)
        modeles.add(modele)
        diagrammes, _corrections = coherence.normaliser(diagrammes)

        code_uc = rendu.usecase_vers_plantuml(diagrammes.usecase, titre_systeme)
        code_cl = rendu.classes_vers_plantuml(diagrammes.classes)
        erreurs = []
        for nom, code in (("cas d'utilisation", code_uc), ("classes", code_cl)):
            v = plantuml.verifier(code)
            if not v.valide:
                erreurs.append(f"Diagramme de {nom} : {plantuml.formater_erreur(v, code)}")
        incoherences = coherence.verifier(besoins, diagrammes, acteurs_analyse, entites_analyse)
        problemes_restants = incoherences

        if not erreurs and not incoherences:
            break
        logger.info("Diagrammes : essai %s/%s, %s erreur(s) PlantUML, %s incohérence(s)",
                    essai, TENTATIVES_DIAGRAMMES, len(erreurs), len(incoherences))
        if essai == TENTATIVES_DIAGRAMMES:
            if erreurs:   # un PlantUML non compilable n'est jamais enregistré
                raise PipelineError("PlantUML invalide après 3 tentatives : " + " | ".join(erreurs))
            break         # incohérences seules : on garde le résultat et on prévient l'utilisateur
        avancer("diagrammes", 60 + essai * 10, f"Correction des diagrammes (tentative {essai + 1}/{TENTATIVES_DIAGRAMMES})…")
        messages += [{"role": "assistant", "content": _json(diagrammes)}]
        if erreurs:
            messages.append({"role": "user", "content": correction.plantuml_invalide("\n".join(erreurs), code_uc + "\n\n" + code_cl)})
        else:
            messages.append({"role": "user", "content": correction.incoherences(incoherences)})

    avertissements += [f"Cohérence : {p}" for p in problemes_restants]
    if not plantuml.jar_disponible():
        avertissements.append("plantuml.jar introuvable : la syntaxe PlantUML n'a pas pu être vérifiée (voir README).")

    return Resultat(analyse, besoins, diagrammes, code_uc, code_cl, avertissements, modeles)
