"""GLEIF, registre mondial des LEI (licence CC0, sans clé). Identité légale fiable, mais ni secteur ni site web."""
from ..models import Entreprise
from .base import Connecteur, OptionInvalide
from .http import lire_json

API = "https://api.gleif.org/api/v1/lei-records"


class Gleif(Connecteur):
    code = "gleif"
    licence = "CC0 1.0"
    TAILLE_PAGE = 100

    def verifier_options(self, options):
        super().verifier_options(options)
        if not options.get("pays"):
            raise OptionInvalide("GLEIF demande --pays : le registre contient des millions d'organisations.")

    def pages(self, options, curseur):
        numero = curseur.get("page", 1)
        while True:
            reponse = lire_json(API, {"filter[entity.legalAddress.country]": options["pays"], "sort": "lei",
                                      "page[size]": self.TAILLE_PAGE, "page[number]": numero})
            derniere = reponse["meta"]["pagination"]["lastPage"] <= numero
            numero += 1
            yield self.page(reponse["data"], self._fiche, None if derniere else {"page": numero})
            if derniere:
                return

    def actualiser(self, identifiants):
        reponse = lire_json(API, {"filter[lei]": ",".join(identifiants), "page[size]": len(identifiants)})
        return self.page(reponse["data"], self._fiche)

    def _fiche(self, brut, rejets):
        lei, entite = brut["id"], brut["attributes"]["entity"]
        # Entrepreneurs individuels : ce sont des personnes, leurs données ne sont pas collectées.
        # Fonds (FUND) : ce sont des produits financiers, pas des organisations à contacter.
        if entite.get("category") in ("SOLE_PROPRIETOR", "FUND") or entite.get("status") != "ACTIVE":
            rejets.append(f"{lei} : écarté ({entite.get('category')}, {entite.get('status')})")
            return None
        adresse, enregistrement = entite["legalAddress"], brut["attributes"].get("registration", {})
        # Identité entièrement recoupée avec le registre du pays, et LEI à jour de renouvellement
        sure = enregistrement.get("corroborationLevel") == "FULLY_CORROBORATED" and enregistrement.get("status") == "ISSUED"
        return self.fiche(
            rejets, fiabilite=Entreprise.VERIFIEE if sure else Entreprise.NON_VERIFIEE, identifiant_externe=lei, url=f"{API}/{lei}",
            autres_noms=[n["name"] for n in entite.get("otherNames") or []],
            champs={"nom": entite["legalName"]["name"], "lei": lei, "pays": adresse.get("country"), "ville": adresse.get("city"),
                    "adresse": ", ".join(filter(None, adresse.get("addressLines") or [])),
                    "identifiant_legal": entite.get("registeredAs")})
