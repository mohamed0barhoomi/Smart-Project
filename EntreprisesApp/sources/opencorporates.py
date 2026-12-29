"""
OpenCorporates : désactivé sans clé (OPENCORPORATES_API_TOKEN dans .env).

La clé est gratuite pour les projets de données ouvertes acceptés par OpenCorporates, payante sinon. Licence ODbL :
citer OpenCorporates et partager la base dérivée aux mêmes conditions. Vérifiez que cela convient avant de l'activer.
"""
import os

from .base import Connecteur, OptionInvalide
from .http import lire_json

API = "https://api.opencorporates.com/v0.4"


class OpenCorporates(Connecteur):
    code = "opencorporates"
    licence = "ODbL, OpenCorporates"
    actualisable = False                                 # un appel par société : trop coûteux pour le quota
    TAILLE_PAGE = 100

    def verifier_options(self, options):
        super().verifier_options(options)
        if not os.getenv("OPENCORPORATES_API_TOKEN"):
            raise OptionInvalide("OpenCorporates est désactivé : ajoutez OPENCORPORATES_API_TOKEN dans .env.")
        if not options.get("pays"):
            raise OptionInvalide("OpenCorporates demande --pays.")

    def pages(self, options, curseur):
        numero = curseur.get("page", 1)
        while True:
            resultats = lire_json(f"{API}/companies/search", {
                "q": "", "jurisdiction_code": options["pays"].lower(), "per_page": self.TAILLE_PAGE, "page": numero,
                "inactive": "false", "api_token": os.environ["OPENCORPORATES_API_TOKEN"]})["results"]
            derniere = numero >= resultats["total_pages"]
            numero += 1
            yield self.page([c["company"] for c in resultats["companies"]], self._fiche, None if derniere else {"page": numero})
            if derniere:
                return

    def _fiche(self, brut, rejets):
        juridiction = brut["jurisdiction_code"]          # « tn », ou « us_ca » pour un État
        return self.fiche(
            rejets, identifiant_externe=f"{juridiction}/{brut['company_number']}", url=brut.get("opencorporates_url") or "",
            champs={"nom": brut["name"], "pays": juridiction[:2], "identifiant_legal": brut["company_number"],
                    "adresse": brut.get("registered_address_in_full")})
