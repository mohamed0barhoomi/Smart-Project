"""
Wikidata (licence CC0, sans clé). Bonne source pour le site web, le secteur et les produits ; données collaboratives.

Deux temps : la liste des identifiants, du plus connu au moins connu, puis le détail par lots de 50.
La liste est gardée dans le curseur : une reprise continue exactement où l'import s'est arrêté.
"""
from collections import defaultdict

from ..models import CapaciteEntreprise
from .base import Connecteur, OptionInvalide, par_lots, seule
from .http import lire_json

SPARQL = "https://query.wikidata.org/sparql"

# --domaine -> (valeurs de « nature » P31, valeurs de « secteur d'activité » P452)
DOMAINES = {
    "logiciel": (["Q1058914"], ["Q880371"]),
    "ia": ([], ["Q11660"]),
    "services_it": ([], ["Q11661", "Q1540863", "Q483639"]),
    "recrutement": (["Q261362", "Q580148"], ["Q899277", "Q3422540", "Q5467169", "Q1056396"]),
    "ecommerce": (["Q3390477"], ["Q484847"]),
    "education": ([], ["Q1068473"]),
    "sante": ([], ["Q31207", "Q46994", "Q5276090"]),
    "finance": (["Q22687"], ["Q16319025"]),
    "investissement": (["Q3487908", "Q5418962"], ["Q219409"]),
    "incubation": (["Q1132207", "Q4086495"], []),
}
_ENTREPRISE = {"Q4830453", "Q6881511", "Q783794", "Q891723", "Q1058914", "Q22687", "Q46970", "Q261362"}
# Premier type trouvé : « fonds » est plus précis que « entreprise »
_TYPES = [
    ("INVESTISSEUR", {"Q3487908", "Q5418962", "Q4201895"}),
    ("INCUBATEUR", {"Q1132207", "Q4086495"}),
    ("ENSEIGNEMENT", {"Q3918"}),
    ("ENTREPRISE", _ENTREPRISE),
]

_DETAIL = """SELECT ?c ?k ?v (LANG(?v) AS ?l) WHERE { VALUES ?c { %s }
  { ?c rdfs:label ?v. FILTER(LANG(?v) IN ("fr","en")) BIND("nom" AS ?k) }
  UNION { ?c skos:altLabel ?v. FILTER(LANG(?v) IN ("fr","en")) BIND("alias" AS ?k) }
  UNION { ?c schema:description ?v. FILTER(LANG(?v) IN ("fr","en")) BIND("description" AS ?k) }
  UNION { ?c wdt:P856 ?v. BIND("site" AS ?k) }
  UNION { ?c wdt:P31 ?v. BIND("type" AS ?k) }
  UNION { ?c wdt:P17/wdt:P297 ?v. BIND("pays" AS ?k) }
  UNION { ?c wdt:P159/wdt:P17/wdt:P297 ?v. BIND("pays_siege" AS ?k) }
  UNION { ?c wdt:P159/rdfs:label ?v. FILTER(LANG(?v) = "fr") BIND("ville" AS ?k) }
  UNION { ?c wdt:P452/rdfs:label ?v. FILTER(LANG(?v) = "fr") BIND("secteur" AS ?k) }
  UNION { ?c wdt:P1056/rdfs:label ?v. FILTER(LANG(?v) = "fr") BIND("produit" AS ?k) }
  UNION { ?c wdt:P1278 ?v. BIND("lei" AS ?k) }
  UNION { ?c wdt:P6782 ?v. BIND("ror" AS ?k) }
  UNION { ?c wdt:P576 ?v. BIND("fin" AS ?k) } }"""


def _qid(adresse):
    return adresse.rsplit("/", 1)[-1]


def _valeurs(qids):
    return " ".join(f"wd:{q}" for q in qids)


class Wikidata(Connecteur):
    code = "wikidata"
    licence = "CC0 1.0"
    domaines = DOMAINES
    TAILLE_LOT = 50
    LIMITE_DEFAUT = 200

    def verifier_options(self, options):
        super().verifier_options(options)
        if not (options.get("pays") or options.get("domaine")):
            raise OptionInvalide("Wikidata demande --pays ou --domaine : la base entière est trop vaste.")

    def _sparql(self, requete):
        reponse = lire_json(SPARQL, {"query": requete, "format": "json"}, delai=65)      # Wikidata coupe à 60 s
        return reponse["results"]["bindings"]

    def _requete_liste(self, options):
        natures, secteurs = DOMAINES[options["domaine"]] if options.get("domaine") else (sorted(_ENTREPRISE), [])
        blocs = [f"{{ VALUES ?t {{ {_valeurs(qids)} }} ?c wdt:{p} ?t. }}" for p, qids in (("P31", natures), ("P452", secteurs)) if qids]
        # Sans pays, on exige un site web : le nombre de résultats est grand et une fiche sans site sert peu
        lieu = f'?p wdt:P297 "{options["pays"]}". ?c wdt:P17 ?p.' if options.get("pays") else "?c wdt:P856 ?w."
        return (f"SELECT ?c (MAX(?n) AS ?s) WHERE {{ {' UNION '.join(blocs)} {lieu} ?c wikibase:sitelinks ?n. "
                f"FILTER NOT EXISTS {{ ?c wdt:P576 ?fin }} }} GROUP BY ?c ORDER BY DESC(?s) ?c "
                f"LIMIT {int(options.get('limite') or self.LIMITE_DEFAUT)}")

    def pages(self, options, curseur):
        restants = curseur.get("restants")
        if restants is None:
            restants = [_qid(b["c"]["value"]) for b in self._sparql(self._requete_liste(options))]
        while restants:
            lot, restants = restants[:self.TAILLE_LOT], restants[self.TAILLE_LOT:]
            page = self._detail(lot)
            page.curseur = {"restants": restants} if restants else None
            yield page

    def actualiser(self, identifiants):
        return self._detail(identifiants)

    def _detail(self, qids):
        donnees = {q: defaultdict(list) for q in qids}
        for b in self._sparql(_DETAIL % _valeurs(qids)):
            champs = donnees[_qid(b["c"]["value"])]
            champs[b["k"]["value"]].append(b["v"]["value"])
            champs[b["k"]["value"], b.get("l", {}).get("value", "")].append(b["v"]["value"])
        return self.page(donnees.items(), self._fiche)

    def _fiche(self, element, rejets):
        qid, d = element
        if d["fin"]:
            rejets.append(f"{qid} : organisation dissoute")
            return None
        en_francais = lambda k: (sorted(d[k, "fr"]) or sorted(d[k, "en"]) or [""])[0]
        pays = seule(d["pays_siege"]) or ("" if d["pays_siege"] else seule(d["pays"]))
        natures = {_qid(v) for v in d["type"]}
        nom = en_francais("nom")
        return self.fiche(
            rejets, identifiant_externe=qid, url=f"https://www.wikidata.org/wiki/{qid}",
            autres_noms=sorted({*d["nom"], *d["alias"]} - {nom}),
            capacites=[{"type": CapaciteEntreprise.PRODUIT, "libelle": p} for p in sorted(set(d["produit"]))],
            champs={"nom": nom, "description": en_francais("description"), "pays": pays, "ville": seule(d["ville"]),
                    "secteur": self._secteurs(d["secteur"]), "site_web": self._site(d["site"], pays),
                    "type_organisation": next((t for t, qids in _TYPES if natures & qids), ""),
                    "wikidata_id": qid, "lei": seule(d["lei"]), "ror_id": seule(d["ror"])})

    @staticmethod
    def _secteurs(valeurs):
        """Tous les secteurs qui tiennent dans le champ, sans en couper un au milieu."""
        gardes = []
        for v in sorted(set(valeurs)):
            if len(", ".join([*gardes, v])) <= 100:
                gardes.append(v)
        return ", ".join(gardes)

    @staticmethod
    def _site(adresses, pays):
        """Une organisation peut avoir plusieurs sites : la page d'accueil du pays du siège, sinon la plus courte."""
        def cle(adresse):
            hote, _, chemin = adresse.split("://", 1)[-1].partition("/")
            return bool(chemin), not hote.lower().endswith("." + pays.lower()) if pays else True, len(adresse), adresse
        return min(adresses, key=cle, default="")
