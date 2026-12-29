"""Contrat commun des connecteurs."""
from dataclasses import dataclass, field

from ..fiches import Fiche, FicheInvalide


class OptionInvalide(ValueError):
    """Option manquante ou inconnue pour cette source."""


@dataclass
class Page:
    """Un lot de fiches. `curseur` permet de reprendre juste APRÈS ce lot ; None : c'était le dernier."""
    fiches: list
    curseur: dict | None = None
    rejets: list = field(default_factory=list)           # textes : pourquoi un enregistrement a été écarté


class Connecteur:
    code = ""
    licence = ""
    domaines = {}                                        # valeurs acceptées par --domaine
    actualisable = True

    def verifier_options(self, options):
        """Lève OptionInvalide si l'import ne peut pas être lancé avec ces options."""
        if options.get("domaine") and options["domaine"] not in self.domaines:
            connus = ", ".join(sorted(self.domaines)) or "aucun"
            raise OptionInvalide(f"Domaine inconnu pour cette source. Domaines acceptés : {connus}.")

    def pages(self, options, curseur):
        """Itère des Page, à partir de `curseur` ({} au début)."""
        raise NotImplementedError

    def actualiser(self, identifiants):
        """Page des fiches encore présentes dans la source, pour des identifiants déjà importés."""
        raise NotImplementedError

    def fiche(self, rejets, **donnees):
        """Construit une Fiche ; None (et un rejet) si elle est inutilisable."""
        try:
            return Fiche(source=self.code, **{"licence": self.licence, **donnees})
        except FicheInvalide as e:
            rejets.append(f"{donnees.get('identifiant_externe') or donnees['champs'].get('nom')} : {e}")

    def page(self, enregistrements, convertir, curseur=None):
        """Convertit une liste d'enregistrements bruts ; `convertir(brut, rejets)` rend une Fiche ou None."""
        rejets = []
        fiches = [f for f in (convertir(e, rejets) for e in enregistrements) if f]
        return Page(fiches, curseur, rejets)


def par_lots(liste, taille):
    return [liste[i:i + taille] for i in range(0, len(liste), taille)]


def seule(valeurs):
    """La valeur si elle est unique ; « » si la source en donne plusieurs : on ne choisit pas au hasard."""
    distinctes = set(valeurs)
    return distinctes.pop() if len(distinctes) == 1 else ""
