"""
Startup Tunisia, portail officiel du Startup Act : startups labellisées et structures qui les accompagnent.

Le label est donné par l'État à des sociétés de droit tunisien : le pays est donc certain. En revanche beaucoup de
startups ont fermé depuis. On ne garde que celles dont le site répond encore et mentionne leur nom.
Les fondateurs, e-mails et téléphones publiés par le portail ne sont PAS importés (données personnelles).
Licence : le portail publie ces données sans indiquer de conditions de réutilisation.
"""
import html
import re
from collections import Counter

from .. import normalisation
from ..models import Entreprise
from .base import Connecteur, OptionInvalide, Page
from .http import SourceRefusee, lire_json, lire_octets
from .sites import problemes

API = "https://startups.smartcapital.tn/"
PORTAIL = "https://startup.gov.tn/en/database"
STRUCTURES = "https://startup.gov.tn/en/sso-partners"

# --domaine -> (secteur du portail, secteur affiché)
SECTEURS = {
    "logiciel": ("Business Software and services", "Logiciels et services aux entreprises"),
    "commerce": ("Commerce and shopping", "Commerce en ligne"),
    "sante": ("HealthTech", "Santé numérique"),
    "education": ("EdTech", "Éducation numérique"),
    "publicite": ("Ad Tech and Creative Tech", "Publicité et création numériques"),
    "finance": ("Fintech", "Technologies financières"),
    "agriculture": ("Agritech", "Technologies agricoles"),
    "mobilite": ("Mobility", "Mobilité"),
    "consommation": ("Consumer products and services", "Produits et services grand public"),
    "industrie": ("Advanced Manufacturing & Robotics", "Industrie avancée et robotique"),
    "environnement": ("Environment", "Environnement"),
    "tourisme": ("TravelTech", "Tourisme numérique"),
    "alimentation": ("FoodTech & New Food", "Technologies alimentaires"),
    "bien_etre": ("Wellness", "Bien-être"),
    "communication": ("Communication services", "Services de communication"),
    "securite": ("Security", "Sécurité"),
    "immobilier": ("Real Estate Tech", "Immobilier numérique"),
    "social": ("Social Business", "Entrepreneuriat social"),
}
_LIBELLES = dict(SECTEURS.values())
# « AI » en majuscules seulement : « ai » est aussi un mot français
_IA = re.compile(r"\b(?:IA|AI)\b|(?i:intelligence artificielle|artificial intelligence|machine learning|deep learning)")


def _texte(balises):
    return normalisation.espaces(html.unescape(re.sub(r"<[^>]+>", " ", balises)))


class StartupTunisia(Connecteur):
    code = "startup_tunisia"
    licence = "Portail public Startup Tunisia, conditions de réutilisation non précisées"
    domaines = {**SECTEURS, "ia": None, "accompagnement": None}
    actualisable = False                                 # pas d'identifiant stable : relancer un import
    TAILLE_PAGE = 48

    def pages(self, options, curseur):
        """Options propres à cette source : domaine, et par_secteur (nombre maximal de startups par secteur)."""
        if options.get("domaine") == "accompagnement":
            yield from self._structures()
            return
        lignes = self._startups(options.get("domaine"))
        debut, gardees = curseur.get("position", 0), Counter(curseur.get("gardees", {}))
        maximum = options.get("par_secteur")
        while debut < len(lignes):
            lot = []
            while debut < len(lignes) and len(lot) < self.TAILLE_PAGE:
                if not maximum or gardees[lignes[debut]["sector"]] < maximum:
                    lot.append(lignes[debut])
                debut += 1
            page = self._page(lot, gardees, maximum)
            page.curseur = {"position": debut, "gardees": dict(gardees)} if debut < len(lignes) else None
            yield page

    def _startups(self, domaine):
        lignes = lire_json(API, {"lang": "en"})
        if not isinstance(lignes, list) or not lignes or not {"name", "sector", "website", "label"} <= set(lignes[0]):
            raise SourceRefusee("Le format de la base Startup Tunisia a changé.")
        if domaine == "ia":
            lignes = [x for x in lignes if _IA.search(f"{x['name']} {x.get('desc') or ''}")]
        elif domaine:
            lignes = [x for x in lignes if x["sector"] == SECTEURS[domaine][0]]
        # Les labels les plus récents d'abord (« 05/2021 »), puis le nom : un ordre stable permet la reprise
        return sorted(lignes, key=lambda x: (-int((x["label"] or "0/0")[-4:] or 0), -int((x["label"] or "0/0")[:2].strip("/") or 0), x["name"]))

    def _page(self, lignes, gardees, maximum):
        rejets, candidates = [], []
        for x in lignes:
            complet = normalisation.espaces(html.unescape(x["name"]))
            nom = re.split(r"\s+:\s+", complet)[0]       # « WattyGo : fournisseur de… » : le nom, puis un slogan
            site = normalisation.url(re.sub(r"\s", "", x["website"] or ""))
            if site:
                candidates.append((x, nom, complet, site))
            else:
                rejets.append(f"{nom} : pas de site web")
        fiches = []
        for (x, nom, complet, site), souci in zip(candidates, problemes([(c[3], c[1]) for c in candidates])):
            if souci:
                rejets.append(f"{nom} : {souci}")
                continue
            if maximum and gardees[x["sector"]] >= maximum:
                continue
            fiche = self.fiche(
                rejets, identifiant_externe=f"{normalisation.cle_nom(nom)}|{normalisation.domaine(site)}"[:255], url=PORTAIL,
                autres_noms=[complet], fiabilite=Entreprise.VERIFIEE,
                champs={"nom": nom, "pays": "TN", "site_web": site, "description": html.unescape(x.get("desc") or ""),
                        "secteur": _LIBELLES.get(x["sector"], ""), "type_organisation": "ENTREPRISE"})
            if fiche:
                fiches.append(fiche)
                gardees[x["sector"]] += 1
        return Page(fiches, None, rejets)

    def _structures(self):
        """Incubateurs, accélérateurs et espaces partenaires, page par page jusqu'à une page sans fiche."""
        for numero in range(20):
            contenu = lire_octets(STRUCTURES, {"page": numero}).decode("utf-8", "replace")
            blocs = contenu.split('<h3 class="program-title">')[1:]
            if not blocs:
                if numero == 0:
                    raise SourceRefusee("Le format de la liste des partenaires Startup Tunisia a changé.")
                return
            yield self._page_structures(blocs)

    def _page_structures(self, blocs):
        lues, rejets = [], []
        for bloc in blocs:
            nom = _texte(bloc.split("</h3>", 1)[0])
            ville = re.search(r'class="localisation">(.*?)</div>', bloc, re.S)
            texte = re.search(r'class="desc">(.*?)</div>', bloc, re.S)
            # Le lien vers le site porte l'icône du globe ; les autres sont des réseaux sociaux ou des e-mails
            liens = re.findall(r'href="(https?://[^"]+)"(?:(?!</a>).)*?fa-globe', bloc, re.S)
            lues.append((nom, _texte(ville[1]) if ville else "", _texte(texte[1]) if texte else "",
                         normalisation.url(html.unescape(liens[0])) if liens else ""))
        avec_site = [x for x in lues if x[3]]
        rejets += [f"{x[0]} : pas de site web" for x in lues if not x[3]]
        fiches = []
        for (nom, ville, description, site), souci in zip(avec_site, problemes([(x[3], x[0]) for x in avec_site])):
            if souci:
                rejets.append(f"{nom} : {souci}")
                continue
            fiche = self.fiche(
                rejets, identifiant_externe=f"{normalisation.cle_nom(nom)}|{normalisation.domaine(site)}"[:255], url=STRUCTURES,
                fiabilite=Entreprise.VERIFIEE,
                champs={"nom": nom, "pays": "TN", "ville": "" if ville == "Digital" else ville, "site_web": site,
                        "description": description, "secteur": "Accompagnement de startups", "type_organisation": "INCUBATEUR"})
            if fiche:
                fiches.append(fiche)
        return Page(fiches, None, rejets)

    def verifier_options(self, options):
        super().verifier_options(options)
        if options.get("pays") not in (None, "", "TN"):
            raise OptionInvalide("Startup Tunisia ne contient que des organisations tunisiennes.")
