"""
data.gov.tn : entreprises du Programme de Mise à Niveau (ministère tunisien de l'Industrie).

Environ 6 600 entreprises nommées, avec un code de secteur et le gouvernorat. Fichier ancien : il prouve qu'une
entreprise a existé, pas qu'elle est encore active. Les téléphones du fichier ne sont pas importés.
Licence ouverte tunisienne : citer le producteur. Le portail ne donne pas la date réelle des données (seulement celle de
leur mise en ligne) : les fiches sont donc marquées « Données anciennes, à confirmer ».
"""
import csv
import io

from ..correspondance import normaliser_nom
from ..models import Entreprise
from .base import Connecteur, Page
from .http import SourceRefusee, lire_json, lire_octets

CATALOGUE = "https://catalog.data.gov.tn"
JEU = "tn-les-entreprises-partenaires-du-pmn"

# Seulement les codes dont le sens est sûr ; les autres (IS, S.DIV, S.MEI) laissent le secteur vide
SECTEURS = {
    "S.INF": "Services informatiques",
    "S.ECA": "Études et conseil",
    "S.FOR": "Formation",
    "ITH": "Textile et habillement",
    "IME": "Industries mécaniques et électriques",
    "IAA": "Agroalimentaire",
    "ICH": "Chimie",
    "ICC": "Cuir et chaussure",
    "IMCCV": "Matériaux de construction, céramique et verre",
    "ID": "Industries diverses",
}


class DataGovTn(Connecteur):
    code = "data_gov_tn"
    licence = "Licence ouverte tunisienne, ministère de l'Industrie, données non datées"
    domaines = {"informatique": "S.INF", "conseil": "S.ECA", "formation": "S.FOR", "textile": "ITH", "mecanique": "IME",
                "agroalimentaire": "IAA", "chimie": "ICH", "cuir": "ICC", "materiaux": "IMCCV", "industries_diverses": "ID"}
    TAILLE_PAGE = 100

    def _lignes(self):
        jeu = lire_json(f"{CATALOGUE}/api/3/action/package_show", {"id": JEU})["result"]
        ressource = next((r for r in jeu["resources"] if r["format"].upper() == "CSV"), None)
        if ressource is None:
            raise SourceRefusee("Le fichier CSV des entreprises n'est plus publié sur data.gov.tn.")
        texte = lire_octets(ressource["url"]).decode("cp1252", errors="replace")
        lignes = csv.DictReader(io.StringIO(texte), delimiter=";")
        if not {"ENTREPRISE", "CODE_SEC", "VILLE_SIEGE", "ADRESSE"} <= set(lignes.fieldnames or []):
            raise SourceRefusee("Le format du fichier de data.gov.tn a changé.")
        uniques = {}                                     # le fichier répète certaines entreprises
        for ligne in lignes:
            ligne = {k: (v or "").strip() for k, v in ligne.items() if isinstance(k, str) and not isinstance(v, list)}
            if ligne["VILLE_SIEGE"].upper() == "AUCUN":
                ligne["VILLE_SIEGE"] = ""
            cle = f"{normaliser_nom(ligne['ENTREPRISE'])}|{normaliser_nom(ligne['VILLE_SIEGE'])}"[:255]
            uniques.setdefault(cle, ligne)
        return uniques

    def pages(self, options, curseur):
        code = self.domaines.get(options.get("domaine"))
        lignes = [(cle, x) for cle, x in self._lignes().items() if code is None or x["CODE_SEC"] == code]
        debut = curseur.get("position", 0)
        while debut < len(lignes):
            fin = debut + self.TAILLE_PAGE
            yield self.page(lignes[debut:fin], self._fiche, {"position": fin} if fin < len(lignes) else None)
            debut = fin

    def actualiser(self, identifiants):
        lignes = self._lignes()
        return self.page([(i, lignes[i]) for i in identifiants if i in lignes], self._fiche) if identifiants else Page([])

    def _fiche(self, element, rejets):
        cle, ligne = element
        return self.fiche(
            rejets, identifiant_externe=cle, fiabilite=Entreprise.ANCIENNE, url=f"{CATALOGUE}/dataset/{JEU}",
            champs={"nom": ligne["ENTREPRISE"], "pays": "TN", "ville": ligne["VILLE_SIEGE"], "adresse": ligne["ADRESSE"],
                    "secteur": SECTEURS.get(ligne["CODE_SEC"], ""), "type_organisation": "ENTREPRISE"})
