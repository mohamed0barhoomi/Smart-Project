"""
Fichier CSV préparé à la main (UTF-8, séparateur « , » ou « ; »).

Colonnes obligatoires : nom, source_url (la page où l'information a été lue : pas de ligne sans origine).
Facultatives : les champs de fiches.CHAMPS, licence, verifiee_le (AAAA-MM-JJ : date à laquelle une personne a lu
l'identité de l'organisation dans une source officielle ; vide : non vérifiée), et autres_noms, services, technologies, produits séparés par « | ».
"""
import csv
import hashlib
import io
from pathlib import Path

from .. import normalisation
from ..correspondance import normaliser_nom
from ..fiches import CHAMPS
from ..models import CapaciteEntreprise, Entreprise
from .base import Connecteur, OptionInvalide

_CAPACITES = {"services": CapaciteEntreprise.SERVICE, "technologies": CapaciteEntreprise.TECHNOLOGIE,
              "produits": CapaciteEntreprise.PRODUIT}
_COLONNES = {*CHAMPS, *_CAPACITES, "source_url", "licence", "verifiee_le", "autres_noms"}


def _liste(texte):
    return [x.strip() for x in (texte or "").split("|") if x.strip()]


class FichierCsv(Connecteur):
    code = "fichier"
    actualisable = False                                 # pour mettre à jour : réimporter le fichier
    TAILLE_PAGE = 100

    def verifier_options(self, options):
        super().verifier_options(options)
        if not options.get("fichier") or not Path(options["fichier"]).is_file():
            raise OptionInvalide("Indiquez un fichier CSV existant avec --fichier.")

    def _lire(self, chemin):
        octets = Path(chemin).read_bytes()
        try:
            texte = octets.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise OptionInvalide("Le fichier doit être enregistré en UTF-8.") from None
        entete = texte.split("\n", 1)[0]
        lecteur = csv.DictReader(io.StringIO(texte), delimiter=";" if entete.count(";") > entete.count(",") else ",")
        colonnes = set(lecteur.fieldnames or [])
        if not {"nom", "source_url"} <= colonnes or colonnes - _COLONNES:
            inconnues = ", ".join(sorted(colonnes - _COLONNES)) or "aucune"
            raise OptionInvalide(f"Colonnes obligatoires : nom, source_url. Colonnes inconnues : {inconnues}.")
        return hashlib.sha256(octets).hexdigest(), list(lecteur)

    def pages(self, options, curseur):
        empreinte, lignes = self._lire(options["fichier"])
        if curseur and curseur["empreinte"] != empreinte:
            raise OptionInvalide("Le fichier a changé depuis l'import interrompu : relancez sans --reprendre.")
        debut = curseur.get("position", 0)
        while debut < len(lignes):
            fin = debut + self.TAILLE_PAGE
            suite = {"position": fin, "empreinte": empreinte} if fin < len(lignes) else None
            yield self.page(list(enumerate(lignes[debut:fin], start=debut + 2)), self._fiche, suite)
            debut = fin

    def _fiche(self, element, rejets):
        numero, ligne = element
        if None in ligne or not normalisation.url(ligne["source_url"]):
            rejets.append(f"ligne {numero} : " + ("trop de colonnes" if None in ligne else "source_url absente ou invalide"))
            return None
        champs = {c: ligne[c] for c in CHAMPS if ligne.get(c)}
        pays = normalisation.code_pays(ligne.get("pays"))
        verifiee_le = (ligne.get("verifiee_le") or "").strip()
        return self.fiche(
            rejets, verifiee_le=verifiee_le, fiabilite=Entreprise.VERIFIEE if verifiee_le else Entreprise.NON_VERIFIEE, champs=champs, url=ligne["source_url"], licence=(ligne.get("licence") or "")[:100],
            identifiant_externe=f"{normaliser_nom(ligne['nom'])}|{pays}"[:255], autres_noms=_liste(ligne.get("autres_noms")),
            capacites=[{"type": t, "libelle": x} for colonne, t in _CAPACITES.items() for x in _liste(ligne.get(colonne))])
