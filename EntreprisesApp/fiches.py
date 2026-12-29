"""Fiche : une organisation telle qu'une source la décrit. C'est le format commun rendu par tous les connecteurs."""
from dataclasses import dataclass, field
from datetime import date

from . import normalisation as n
from .models import CapaciteEntreprise, Entreprise, SourceEntreprise

# Champs d'Entreprise qu'une source peut fournir, avec leur mise en forme
_MISE_EN_FORME = {
    "nom": n.espaces, "secteur": n.espaces, "adresse": n.espaces, "effectif": n.espaces, "identifiant_legal": n.espaces,
    "description": lambda t: str(t or "").strip(), "ville": n.ville, "pays": n.code_pays, "site_web": n.url, "logo_url": n.url,
    "lei": n.lei, "wikidata_id": n.wikidata_id, "ror_id": n.ror_id, "type_organisation": n.espaces,
}
CHAMPS = tuple(_MISE_EN_FORME)
IDENTIFIANTS = ("lei", "wikidata_id", "ror_id")


class FicheInvalide(ValueError):
    """La fiche ne peut pas être importée (pas de nom, source inconnue...)."""


@dataclass
class Fiche:
    source: str                                        # code de SourceEntreprise.SOURCES
    champs: dict                                       # {"nom": ..., "ville": ...}
    identifiant_externe: str = ""
    url: str = ""                                      # page de la source, consultable
    licence: str = ""
    autres_noms: list = field(default_factory=list)
    capacites: list = field(default_factory=list)      # [{"type", "libelle", "preuve", "extrait"}]
    avertissements: list = field(default_factory=list)
    fiabilite: str = Entreprise.NON_VERIFIEE           # ce que la source prouve sur l'identité
    verifiee_le: str = ""                              # AAAA-MM-JJ ; vide : le jour de la collecte

    def __post_init__(self):
        if self.source not in dict(SourceEntreprise.SOURCES):
            raise FicheInvalide(f"Source inconnue : {self.source!r}")
        inconnus = set(self.champs) - set(CHAMPS)
        if inconnus:
            raise FicheInvalide(f"Champs inconnus : {', '.join(sorted(inconnus))}")
        if self.fiabilite not in dict(Entreprise.STATUTS_VERIFICATION):
            raise FicheInvalide(f"Fiabilité inconnue : {self.fiabilite!r}")
        if self.verifiee_le:
            try:
                date.fromisoformat(self.verifiee_le)
            except ValueError:
                raise FicheInvalide(f"Date de vérification invalide : {self.verifiee_le!r}") from None
        propres = {}
        for champ, brut in self.champs.items():
            valeur = _MISE_EN_FORME[champ](brut)
            maximum = Entreprise._meta.get_field(champ).max_length
            if champ == "type_organisation" and valeur not in dict(Entreprise.TYPES_ORGANISATION):
                valeur = ""
            if maximum and len(valeur) > maximum:       # tronquer créerait une valeur que la source n'a pas donnée
                valeur = ""
            if valeur:
                propres[champ] = valeur
            elif str(brut or "").strip():
                self.avertissements.append(f"{champ} ignoré, valeur invalide : {str(brut)[:80]!r}")
        self.champs = propres
        if not n.cle_nom(propres.get("nom")):
            raise FicheInvalide("Nom absent ou invalide")
        self.identifiant_externe = n.espaces(self.identifiant_externe)
        self.url = n.url(self.url)
        self.autres_noms = [nom for nom in dict.fromkeys(map(n.espaces, self.autres_noms)) if nom and nom != propres["nom"]]
        self.capacites = self._capacites_propres()

    def _capacites_propres(self):
        propres = []
        for c in self.capacites:
            c = {"type": c["type"], "libelle": n.espaces(c["libelle"]), "extrait": str(c.get("extrait") or "").strip(),
                 "preuve": c.get("preuve", CapaciteEntreprise.DECLAREE)}
            if c["type"] not in dict(CapaciteEntreprise.TYPES) or c["preuve"] not in dict(CapaciteEntreprise.PREUVES):
                raise FicheInvalide(f"Capacité invalide : {c}")
            if CapaciteEntreprise.cle(c["libelle"]) and len(c["libelle"]) <= 200:
                propres.append(c)
            else:
                self.avertissements.append(f"capacité ignorée : {c['libelle'][:80]!r}")
        return propres

    def insuffisance(self):
        """Pourquoi cette fiche ne suffit pas à identifier une organisation nouvelle (« » si elle suffit)."""
        if not self.get("pays"):
            return "pays inconnu"
        if not (self.get("site_web") or self.get("lei") or self.get("ror_id") or self.get("identifiant_legal")
                or (self.get("ville") and self.get("adresse"))):
            return "ni site web, ni identifiant officiel, ni adresse"
        return ""

    def get(self, champ):
        return self.champs.get(champ, "")
