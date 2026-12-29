"""ROR, registre des organismes de recherche (licence CC0, sans clé) : universités, laboratoires, hôpitaux."""
from ..models import Entreprise
from .base import Connecteur, OptionInvalide, par_lots
from .http import lire_json

API = "https://api.ror.org/v2/organizations"
PREFIXE_ID = r"https\:\/\/ror.org\/"               # la recherche avancée exige ces échappements
_TYPES = [("education", "ENSEIGNEMENT"), ("facility", "RECHERCHE"), ("government", "PUBLIC"),
          ("nonprofit", "ASSOCIATION"), ("company", "ENTREPRISE")]
_SECTEURS = {"education": "Enseignement supérieur", "healthcare": "Santé", "facility": "Recherche"}


class Ror(Connecteur):
    code = "ror"
    licence = "CC0 1.0"
    domaines = {"enseignement": "education", "sante": "healthcare", "recherche": "facility", "public": "government",
                "association": "nonprofit", "entreprise": "company"}
    TAILLE_PAGE = 20                                     # imposée par l'API
    ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"        # caractères possibles dans un identifiant ROR

    def verifier_options(self, options):
        super().verifier_options(options)
        if not options.get("pays"):
            raise OptionInvalide("ROR demande --pays.")

    def _chercher(self, requete):
        reponse = lire_json(API, {"query.advanced": requete})
        return reponse["number_of_results"], reponse["items"]

    def pages(self, options, curseur):
        """La pagination de ROR répète des résultats et en oublie d'autres (25 sur 168 pour la Tunisie). On découpe donc
        la recherche par début d'identifiant, jusqu'à ce que chaque morceau tienne dans une seule page."""
        prefixes = curseur.get("prefixes", ["0"])        # tous les identifiants commencent par 0
        nature = f" AND types:{self.domaines[options['domaine']]}" if options.get("domaine") else ""
        while prefixes:
            prefixe, prefixes = prefixes[0], prefixes[1:]
            nombre, bruts = self._chercher(
                f"locations.geonames_details.country_code:{options['pays']}{nature} AND id:{PREFIXE_ID}{prefixe}*")
            if nombre > self.TAILLE_PAGE:
                prefixes = [prefixe + c for c in self.ALPHABET] + prefixes
            elif bruts:
                yield self.page(bruts, self._fiche, {"prefixes": prefixes} if prefixes else None)

    def actualiser(self, identifiants):
        bruts = []
        for lot in par_lots(identifiants, self.TAILLE_PAGE):
            bruts += self._chercher(" OR ".join(f"id:{PREFIXE_ID}{i}" for i in lot))[1]
        return self.page(bruts, self._fiche)

    def _fiche(self, brut, rejets):
        ror = brut["id"].rsplit("/", 1)[-1]
        if brut["status"] != "active":
            rejets.append(f"{ror} : organisation fermée ou retirée")
            return None
        noms, types = brut["names"], brut["types"]
        francais = [n["value"] for n in noms if n["lang"] == "fr" and "label" in n["types"]]
        nom = (francais or [n["value"] for n in noms if "ror_display" in n["types"]] or [""])[0]
        lieu = brut["locations"][0]["geonames_details"] if brut["locations"] else {}
        wikidata = next((x for x in brut["external_ids"] if x["type"] == "wikidata"), {"all": []})
        # Plusieurs éléments Wikidata sans préférence : on ne choisit pas
        qid = wikidata.get("preferred") or (wikidata["all"][0] if len(wikidata["all"]) == 1 else "")
        return self.fiche(
            rejets, identifiant_externe=ror, fiabilite=Entreprise.VERIFIEE, url=f"https://ror.org/{ror}",
            autres_noms=[n["value"] for n in noms if n["value"] != nom],
            champs={"nom": nom, "ror_id": ror, "wikidata_id": qid, "pays": lieu.get("country_code"), "ville": lieu.get("name"),
                    "site_web": next((x["value"] for x in brut["links"] if x["type"] == "website"), ""),
                    "type_organisation": next((t for r, t in _TYPES if r in types), ""),
                    "secteur": next((s for r, s in _SECTEURS.items() if r in types), "")})
