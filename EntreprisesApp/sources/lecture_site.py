"""
Lecture polie du site officiel d'une organisation : accueil, puis quelques pages « à propos », « services », « produits »…

Ce module lit et range du texte ; il ne conclut rien et n'écrit rien en base.
    lire(adresse, complet=True) -> dict sérialisable : {"etat", "detail", "pages": [...], "requetes", ...}

Règles : robots.txt et Crawl-delay respectés, conditions d'utilisation consultées, une requête à la fois par site avec une
pause, aucun contournement (certificat invalide, accès refusé, captcha : on s'arrête et on le note).
"""
import html
import json
import re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests

from ..correspondance import normaliser_nom
from .http import ENTETES, _CertificatsDuSysteme

DELAIS = (8, 12)                       # connexion, lecture (secondes)
PAUSE = 2.0                            # entre deux requêtes au même site
PAUSE_MAX = 10                         # Crawl-delay plus long : on ne lit pas le site
DUREE_MAX = 150                        # par site
OCTETS_MAX = 1_500_000
PAGES_MAX = 6                          # en plus de l'accueil

# États possibles d'une lecture
LU, INJOIGNABLE, REFUSE, ROBOTS, CONDITIONS, A_VENDRE = "lu", "injoignable", "acces_refuse", "robots", "conditions", "a_vendre"

# Type de page, d'après l'adresse et le texte du lien. L'ordre donne la priorité.
_PAGES = [
    ("services", r"services?|prestations?|expertises?|metiers?|savoir faire|what we do|nos offres?|offres?|offerings?|capabilities|competences?"),
    ("solutions", r"solutions?|plateformes?|platforms?"),
    ("produits", r"produits?|products?|logiciels?|software|features|fonctionnalites?"),
    ("technologies", r"technolog(?:y|ies|ie)|innovation"),
    ("a_propos", r"a propos|about(?: us)?|qui sommes nous|who we are|presentation|entreprise|company|notre histoire|our story"),
]
_PAGES = [(type_, re.compile(rf"\b(?:{motif})\b")) for type_, motif in _PAGES]
_PAGE_EXCLUE = re.compile(r"\b(?:blogs?|news|actualites?|actus?|presse|press|articles?|careers?|carrieres?|jobs?|emplois?|recrutement|recruitment|"
                          r"rejoignez|join us|clients?|customers?|partenaires?|partners?|references?|testimonials?|temoignages?|case stud\w+|"
                          r"login|connexion|sign ?(?:in|up)|inscription|register|cart|panier|checkout|privacy|confidentialite|cookies?|legal\w*|terms|"
                          r"conditions|cgu|cgv|mentions|contacts?|faq|events?|evenements?|investors?|investisseurs?|download|telecharg\w+|"
                          r"category|categorie|tag|author|search|support|appel\w* d offres?|tenders?)\b")
_CONDITIONS = re.compile(r"\b(?:terms|conditions (?:generales|d utilisation|of use)|cgu|mentions legales|legal notice|legal)\b")
# Conditions qui interdisent la lecture automatique du site
_ROBOT = (r"(?:robots?|spiders?|crawl(?:ers?|ing)|scrap(?:e|er|ers|ing)|data[- ]min(?:e|ing)|automated (?:means|devices?|process(?:es)?|systems?|software|quer(?:y|ies))|"
          r"(?:moyens?|proc[eé]d[eé]s?|outils?|syst[eè]mes?|logiciels?) automati\w+|aspirateurs? de sites?)")
_LECTURE = (r"(?:access(?!oir)|collect|extract|harvest|copy|monitor|index|retriev|gather|acc[eé]de|collecte|extrai|extraction|copie|aspir(?:er|ation)|r[eé]cup[eé]r)")
_INTERDIT = re.compile(rf"\b(?:web|screen|data)[ -]?scraping\b|\bscrap(?:e|ing)\b|\b{_ROBOT}\b[^.]{{0,100}}\b{_LECTURE}\w*[^.]{{0,60}}\b(?:site|content|services?|contenus?|data|donn[eé]es|pages?)\b|"
                       rf"\b{_LECTURE}\w*[^.]{{0,100}}\b{_ROBOT}\b|extraction (?:automati|syst[eé]mati)", re.I)
_SANS_RAPPORT = re.compile(r"donn[eé]es (?:[aà] caract[eè]re )?personnel|personne concern[eé]e|personal (?:data|information)|your content|cuisine|[ée]lectrom[ée]nager", re.I)   # RGPD, pas la lecture du site
_VENTE = re.compile(r"domain (?:name )?(?:is |may be )?for sale|buy this domain|hugedomains|sedoparking|domain parking|parked free|expireddomains\.com|"
                    r"domaine (?:est )?à vendre", re.I)
_AUTRE_LANGUE = re.compile(r"/(?:ar|de|es|it|pt|zh|cn|ja|jp|ko|ru|tr|nl|pl)(?:[-_][a-z]{2})?(?:/|$)", re.I)
_FICHIER = re.compile(r"\.(?:pdf|jpe?g|png|gif|svg|zip|docx?|xlsx?|pptx?|mp4|webp|css|js|xml)$", re.I)


def clause_interdite(texte):
    """Passage des conditions qui interdit la lecture automatique, ou « »."""
    for m in _INTERDIT.finditer(texte):
        passage = texte[max(0, m.start() - 150):m.end() + 100]
        if not _SANS_RAPPORT.search(passage):
            return passage
    return ""


class _Page(HTMLParser):
    """Découpe une page en blocs [genre, titre de section, texte], sans menus, scripts ni formulaires."""
    IGNORES = {"script", "style", "noscript", "svg", "template", "form", "button", "select", "iframe", "textarea"}
    BLOCS = {"p", "div", "section", "article", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "td", "tr", "table", "br", "main", "aside",
             "header", "footer", "nav", "blockquote", "dd", "dt", "figcaption", "body", "title"}
    VIDES = {"br", "img", "input", "meta", "link", "hr", "source", "area", "base", "col", "embed", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocs, self.liens, self.pied, self.meta, self.titre, self.jsonld, self.alts = [], [], [], {}, "", [], []
        self.pile, self.tampon, self.genre, self.section = [], [], "texte", ""
        self.lien = None

    def _vider(self):
        texte = " ".join("".join(self.tampon).split())
        self.tampon = []
        if not texte:
            return
        if "title" in self.pile and "body" not in self.pile:
            self.titre = self.titre or texte
        elif "footer" in self.pile:
            self.pied.append(texte)
        elif "nav" not in self.pile:
            if self.genre == "titre":
                self.section = texte
            self.blocs.append([self.genre, "" if self.genre == "titre" else self.section, texte])

    def handle_starttag(self, tag, attrs):
        attrs = {k: v or "" for k, v in attrs}
        if tag == "meta":
            cle = (attrs.get("name") or attrs.get("property") or "").lower()
            if cle in ("description", "og:site_name", "og:title", "og:description", "robots", "tdm-reservation"):
                self.meta.setdefault(cle, attrs.get("content", "").strip())
        if tag == "img" and attrs.get("alt"):
            self.alts.append(attrs["alt"][:100])
        if tag == "html":
            self.meta["lang"] = attrs.get("lang", "")
        if tag in self.BLOCS:
            self._vider()
            self.genre = "titre" if re.fullmatch("h[1-6]", tag) else "liste" if tag in ("li", "dt") else "texte"
        if tag == "script":
            self.json_en_cours = "ld+json" in attrs.get("type", "")
        if tag not in self.VIDES:
            self.pile.append(tag)
        if tag == "a" and attrs.get("href"):
            self.lien = [attrs["href"], ""]

    def handle_endtag(self, tag):
        if tag == "a" and self.lien:
            self.liens.append((self.lien[0], " ".join(self.lien[1].split())))
            self.lien = None
        if tag in self.BLOCS:
            self._vider()
            self.genre = "texte"
        if tag in self.pile:                             # tolère les balises mal fermées
            while self.pile.pop() != tag:
                pass

    def handle_data(self, donnees):
        if self.pile and self.pile[-1] == "script" and getattr(self, "json_en_cours", False):
            self.jsonld.append(donnees)
        if self.IGNORES.intersection(self.pile):
            return
        self.tampon.append(donnees)
        if self.lien:
            self.lien[1] += donnees

    def close(self):
        super().close()
        self._vider()


def _noms_jsonld(textes):
    """Noms des organisations décrites par la page elle-même (schema.org)."""
    noms = []

    def visiter(noeud):
        if isinstance(noeud, list):
            for n in noeud:
                visiter(n)
        elif isinstance(noeud, dict):
            types = noeud.get("@type", "")
            if re.search(r"Organization|Corporation|Business|WebSite|University|Bank", " ".join(types) if isinstance(types, list) else str(types)):
                noms.extend(str(noeud[c])[:150] for c in ("name", "legalName", "alternateName") if isinstance(noeud.get(c), str))
            for cle, valeur in noeud.items():
                if cle in ("@graph", "publisher", "isPartOf"):
                    visiter(valeur)
    for t in textes:
        try:
            visiter(json.loads(t))
        except (ValueError, RecursionError):
            pass
    return list(dict.fromkeys(noms))


def analyser_html(contenu):
    page = _Page()
    try:
        page.feed(contenu)
        page.close()
    except (AssertionError, ValueError):                 # HTML très abîmé : on garde ce qui a été lu
        pass
    vus, blocs = set(), []
    for bloc in page.blocs:                              # les menus et carrousels répètent les mêmes textes
        if tuple(bloc[1:]) not in vus and len(bloc[2]) > 2:
            vus.add(tuple(bloc[1:]))
            blocs.append([bloc[0], bloc[1][:200], bloc[2][:3000]])
    return {"titre": page.titre[:300], "meta": page.meta, "jsonld": _noms_jsonld(page.jsonld), "alts": page.alts[:15],
            "pied": " ".join(page.pied)[-3000:], "blocs": blocs[:400]}, page.liens


class _Arret(Exception):
    def __init__(self, etat, detail):
        super().__init__(detail)
        self.etat, self.detail = etat, detail


class _Visite:
    def __init__(self):
        self.session = requests.Session()
        self.session.mount("https://", _CertificatsDuSysteme())
        self.debut, self.derniere, self.pause, self.requetes = time.monotonic(), 0.0, PAUSE, 0
        self.robots = {}

    def telecharger(self, adresse):
        time.sleep(max(0, self.pause - (time.monotonic() - self.derniere)))
        self.requetes += 1
        try:
            with self.session.get(adresse, headers=ENTETES, timeout=DELAIS, stream=True) as r:
                morceaux, taille, debut = [], 0, time.monotonic()
                for morceau in r.iter_content(65536):
                    morceaux.append(morceau)
                    taille += len(morceau)
                    if taille > OCTETS_MAX or time.monotonic() - debut > 30:
                        break
                octets = b"".join(morceaux)
                declare = re.search(rb"charset=[\"']?([\w-]+)", octets[:3000])
                encodage = (r.encoding if "charset" in r.headers.get("Content-Type", "").lower() else None) or (
                    declare.group(1).decode() if declare else "utf-8")
                try:
                    texte = octets.decode(encodage, "replace")
                except LookupError:
                    texte = octets.decode("utf-8", "replace")
                return r, texte
        finally:
            self.derniere = time.monotonic()

    def autorise(self, adresse):
        parties = urlsplit(adresse)
        racine = f"{parties.scheme}://{parties.netloc}"
        if racine not in self.robots:
            regles = RobotFileParser()
            r, texte = self.telecharger(racine + "/robots.txt")
            if r.status_code >= 500:
                raise _Arret(INJOIGNABLE, f"robots.txt en erreur (code {r.status_code}) : par prudence, site non lu")
            regles.parse(texte.splitlines() if r.status_code == 200 and "<html" not in texte[:1000].lower() else [])
            delai = regles.crawl_delay(ENTETES["User-Agent"])
            if delai and float(delai) > PAUSE_MAX:
                raise _Arret(ROBOTS, f"robots.txt demande {delai} s entre deux pages")
            self.pause = max(self.pause, float(delai or 0))
            self.robots[racine] = regles
        return self.robots[racine].can_fetch(ENTETES["User-Agent"], adresse)


def _hote(adresse):
    return (urlsplit(adresse).hostname or "").removeprefix("www.")


def _choisir(liens, base):
    """[(type, adresse)] des pages utiles, les plus parlantes d'abord ; et l'adresse des conditions d'utilisation."""
    retenus, conditions, vus = [], "", {base.rstrip("/")}
    for href, texte in liens:
        try:
            adresse = urldefrag(urljoin(base, href.strip()))[0]
            parties = urlsplit(adresse)
        except ValueError:
            continue
        if parties.scheme not in ("http", "https") or _hote(adresse) != _hote(base) or adresse.rstrip("/") in vus:
            continue
        chemin, libelle = normaliser_nom(html.unescape(parties.path).replace("-", " ").replace("/", " / ")), normaliser_nom(texte)
        if not conditions and _CONDITIONS.search(f"{chemin} | {libelle}"):
            conditions = adresse
        if _FICHIER.search(parties.path) or _AUTRE_LANGUE.search(parties.path) or parties.query or _PAGE_EXCLUE.search(f"{chemin} {libelle}"):
            continue
        for rang, (type_, motif) in enumerate(_PAGES):
            if motif.search(chemin) or (len(libelle) < 60 and motif.search(libelle)):
                vus.add(adresse.rstrip("/"))
                retenus.append((parties.path.strip("/").count("/"), rang, type_, adresse))
                break
    retenus.sort(key=lambda x: x[:2])
    a_propos = [(t, a) for _, _, t, a in retenus if t == "a_propos"][:1]
    autres = [(t, a) for _, _, t, a in retenus if t != "a_propos"][:PAGES_MAX - len(a_propos)]
    return a_propos + autres, conditions


def lire(adresse, complet=True):
    """Lit un site. `complet=False` : la page d'accueil seulement (contrôle d'identité)."""
    resultat = {"adresse": adresse, "finale": "", "etat": LU, "detail": "", "pages": [], "echecs": [], "conditions": "", "requetes": 0}
    visite = _Visite()
    try:
        _lire(adresse, complet, visite, resultat)
    except _Arret as e:
        resultat.update(etat=e.etat, detail=e.detail)
    except (requests.RequestException, OSError, ValueError) as e:
        resultat.update(etat=INJOIGNABLE, detail=_panne(e))
    resultat["requetes"] = visite.requetes
    if resultat["etat"] != LU:
        resultat["pages"] = []                           # rien n'est exploité d'un site qui refuse
    return resultat


def _panne(e):
    texte = str(e)
    if isinstance(e, requests.exceptions.SSLError):
        return "certificat de sécurité invalide"
    if "NameResolution" in texte or "getaddrinfo" in texte:
        return "nom de domaine introuvable"
    if isinstance(e, requests.exceptions.Timeout):
        return "délai dépassé"
    return f"connexion impossible ({type(e).__name__})"


def _lire(adresse, complet, visite, resultat):
    try:
        permis = visite.autorise(adresse)
    except requests.exceptions.SSLError:
        raise
    except requests.exceptions.ConnectionError:
        if not adresse.startswith("http://"):
            raise
        adresse = "https://" + adresse[7:]               # vieille adresse http : le site n'écoute peut-être plus qu'en https
        permis = visite.autorise(adresse)
    if not permis:
        raise _Arret(ROBOTS, "robots.txt interdit la page d'accueil")
    r, contenu = visite.telecharger(adresse)
    if r.status_code >= 400:
        etat = REFUSE if r.status_code in (401, 403, 406, 429, 451) else INJOIGNABLE
        raise _Arret(etat, f"code {r.status_code}")
    if _hote(r.url) != _hote(adresse) and not visite.autorise(r.url):
        raise _Arret(ROBOTS, "robots.txt interdit la page après redirection")
    if _VENTE.search(contenu):
        raise _Arret(A_VENDRE, "nom de domaine à vendre ou parqué")
    page, liens = analyser_html(contenu)
    if r.headers.get("tdm-reservation") == "1" or page["meta"].get("tdm-reservation") == "1":
        raise _Arret(CONDITIONS, "le site réserve ses droits de fouille de textes (tdm-reservation)")
    resultat["finale"] = r.url
    maintenant = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    resultat["pages"].append({"type": "accueil", "url": r.url, "lue_le": maintenant(), **page})
    if not complet:
        return
    choisies, conditions = _choisir(liens, r.url)
    if conditions and visite.autorise(conditions):
        resultat["conditions"] = conditions
        try:
            c, texte = visite.telecharger(conditions)
            if c.status_code == 200:
                texte = " ".join(re.sub(r"<(script|style).*?</\1>|<[^>]+>", " ", texte, flags=re.S | re.I).split())
                interdit = clause_interdite(html.unescape(texte))
                if interdit:
                    raise _Arret(CONDITIONS, f"les conditions d'utilisation limitent la lecture automatique : « …{interdit}… »")
        except requests.RequestException as e:
            resultat["echecs"].append([conditions, _panne(e)])
    vues = {r.url.rstrip("/")}
    for type_, adresse_page in choisies:
        if time.monotonic() - visite.debut > DUREE_MAX:
            resultat["echecs"].append([adresse_page, "temps maximal par site atteint"])
            break
        if not visite.autorise(adresse_page):
            resultat["echecs"].append([adresse_page, "interdite par robots.txt"])
            continue
        try:
            p, contenu = visite.telecharger(adresse_page)
        except requests.RequestException as e:
            resultat["echecs"].append([adresse_page, _panne(e)])
            continue
        if p.status_code >= 400:
            resultat["echecs"].append([adresse_page, f"code {p.status_code}"])
            if p.status_code in (403, 429):
                break                                    # le site demande d'arrêter
            continue
        if "html" not in p.headers.get("Content-Type", "html") or _hote(p.url) != _hote(r.url) or p.url.rstrip("/") in vues:
            continue
        vues.add(p.url.rstrip("/"))
        resultat["pages"].append({"type": type_, "url": p.url, "lue_le": maintenant(), **analyser_html(contenu)[0]})
