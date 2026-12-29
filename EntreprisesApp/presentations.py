"""
Présentation et localisation lues sur le site officiel, pour les fiches presque vides (« entreprise tunisienne »).

    proposer(sites)          phrases copiées mot pour mot, sans rien écrire en base
    verifier(propositions, sites)  refuse tout texte qui n'est pas copié mot pour mot de la page citée
    appliquer(propositions)  enregistre celles marquées « garder », dans une source NOUVELLE et séparée

La description existante n'est jamais remplacée : la présentation reste dans SourceEntreprise.champs["presentation"], avec son adresse
et sa date. Elle dit ce que l'organisation déclare d'elle-même, pas ce qui a été vérifié. Aucun texte n'est écrit ni résumé par une IA.
"""
import re
from collections import Counter
from datetime import datetime

from django.db import transaction

from . import controle_site, normalisation, profil_projet as pp
from .correspondance import normaliser, normaliser_nom
from .models import Entreprise, SourceEntreprise
from .fusion import recalculer
from .sources import lecture_site

GARDER = "garder"
PRESENTATION, LOCALISATION = "presentation", "localisation"
DESCRIPTION_SUFFISANTE = 60                                # en dessous, une description n'est qu'une étiquette
LONGUEUR_MIN, LONGUEUR_MAX = 45, 420                       # une citation courte, pas une copie de la page

# Textes d'attente ou de modèle, restés sur le site
_MODELE = re.compile(r"\b(?:lorem ipsum|just another|woocommerce|wordpress|wix|template|multi purpose|website builder|create react app|vite|next app|coming soon|en construction|under construction|"
                     r"javascript|cookie|copyright|tous droit|page not found|404)\b")
_APPEL = re.compile(r"^(?:decouvr\w*|discover|profite\w*|explor\w*|rejoign\w*|join|contact\w*|get|start|commence\w*|bienvenue|welcome|rendez vou|visit\w*|see|find|trouve\w*|learn|en savoir|book|reserve\w*|telecharge\w*|download|try|essay\w*)\b")
_NATURE = re.compile(r"\b(?:est|is|sommes|somme|are|was|regroupe|fondee?|cree+|creee|founded|established|specialisee?|specialist|speciali[sz]ed|leader|acteur|filiale|offers?|offre|propose\w*|provides?|fournit|develop\w*|concoit|"
                     r"realise|fabrique|produit|commercialise|helps?|aide|permet|enables?|allows?|accompagne|solution|plateforme|platform|application|logiciel|software|agence|agency|societe|company|entreprise|banque|universite|"
                     r"ecole|institut|faculte|fond|incubat\w*|accelerat\w*|invest\w*|startup|start up)\b")
_NOUS = re.compile(r"\b(?:nou sommes|nou somme|notre (?:mission|societe|entreprise|plateforme|application|solution|metier)|we are|we (?:build|provide|develop|offer|help)|our (?:mission|platform|company|solution))\b")
_PERSONNE = re.compile(r"\b(?:je|j ai|mon parcour|i am|i have|my name|testimonial|temoignage|said|dit il|ceo|founder|fondateur|directeur|president|recteur|doyen|chers|dear)\b")
_ACTUALITE = re.compile(r"\b(?:communique|avis|concour|inscription|appel a|resultat|calendrier|new|actualite|promotion|promo|offre d emploi|reglementation en vigueur|prix|dt|tnd)\b")
_FRANCAIS_ANGLAIS = re.compile(r"\b(?:le|la|les|des|de|du|et|en|une|un|pour|dans|the|and|of|to|for|in|with|your|a|is|we)\b")

VILLES = ["Tunis", "Ariana", "Ben Arous", "Manouba", "Nabeul", "Hammamet", "Zaghouan", "Bizerte", "Béja", "Jendouba", "Le Kef", "Siliana", "Sousse", "Monastir", "Mahdia", "Sfax", "Kairouan",
          "Kasserine", "Sidi Bouzid", "Gabès", "Médenine", "Djerba", "Zarzis", "Tataouine", "Gafsa", "Tozeur", "Kébili", "La Marsa", "Bardo", "Mégrine", "Radès", "Menzel Bourguiba", "Enfidha"]
_VOIE = re.compile(r"\b(?:rue|avenue|av|route|rte|boulevard|bd|immeuble|imm|bloc|technopole|technopark|pole|zone industrielle|z i|zi|lac|cite|residence|street|building|km|centre urbain|les berges|campus)\b")
_VERS = re.compile(r"\b(?:route|rte|avenue|av|rue) (?:de |du |d )?(?:tunis|sousse|sfax|bizerte|gabes|gafsa|la marsa|kairouan)\b|\b(?:tunis|sousse|sfax) road\b")
_ETIQUETTE = re.compile(r"^(?:[^,\d]{2,25} ?: |[^,\d—]{2,30} — )")
_FISCAL = re.compile(r"\bMF ?:.*$")
_COURRIEL = re.compile(r"\S+@\S+|(?:\+|00)?\(?216\)?[\d\s.\-/]{6,}|\b\d{2}[ .]\d{3}[ .]\d{3}\b")


def _couper(texte):
    """Phrases entières, dans la limite d'une courte citation."""
    texte, garde = " ".join(texte.split()), ""
    for phrase in pp._phrases(texte):
        if garde and len(garde) + 1 + len(phrase) > LONGUEUR_MAX:
            break
        garde = f"{garde} {phrase}".strip()
    return garde if LONGUEUR_MIN <= len(garde) <= LONGUEUR_MAX else ""


def _note(texte, noms, origine):
    """Plus la phrase dit CE QU'EST l'organisation, plus elle est utile. 0 : à écarter."""
    simple = normaliser(texte)
    if _MODELE.search(simple) or len(_FRANCAIS_ANGLAIS.findall(simple)) < 3 or sum(c.isascii() for c in texte) < 0.85 * len(texte):
        return 0
    nomme = any(n in simple for n in noms)
    return max(0, 2 + 3 * (nomme and bool(_NATURE.search(simple))) + 2 * bool(_NOUS.search(simple)) + bool(_NATURE.search(simple)) + {"meta": 2, "a_propos": 1}.get(origine, 0)
               - 2 * bool(_APPEL.search(simple)) - 4 * bool(_PERSONNE.search(simple)) - 2 * bool(_ACTUALITE.search(simple)) - texte.rstrip().endswith(("…", "...")))


def candidates(site, entreprise):
    """[{texte, url, page, lue_le, note}], de la meilleure à la moins bonne."""
    noms = [n for n in (normaliser(x) for x in (entreprise.nom, normalisation.cle_nom(entreprise.nom), *entreprise.autres_noms)) if len(n) >= 3]
    trouvees, vus = [], set()
    for page in site["pages"]:
        textes = [("meta", page["meta"].get(c, "")) for c in ("description", "og:description")] if page["type"] in ("accueil", "a_propos") else []
        textes += [(page["type"], b[2]) for b in [b for b in page["blocs"] if b[0] != "titre" and len(b[2]) >= 70][:10]] if page["type"] in ("accueil", "a_propos") else []
        for origine, brut in textes:
            texte = _couper(brut)
            if texte and texte not in vus and (note := _note(texte, noms, origine)):
                vus.add(texte)
                trouvees.append({"texte": texte, "url": page["url"], "page": f"{page['type']}, {'balise description' if origine == 'meta' else 'texte'}", "lue_le": page["lue_le"], "note": note})
    return sorted(trouvees, key=lambda c: -c["note"])


def localisation(site):
    """{ville, adresse, url, page, lue_le} si le site donne UNE adresse tunisienne ; None s'il n'en donne pas ou en donne dans plusieurs villes."""
    connues = {normaliser_nom(v): v for v in VILLES}
    trouvees = {}
    for page in site["pages"]:
        for texte in [page["pied"], *(b[2] for b in page["blocs"])]:
            for morceau in re.split(r"\s[|•]\s|\n", texte if len(texte) <= 220 else ""):
                adresse = _ETIQUETTE.sub("", " ".join(_COURRIEL.sub(" ", _FISCAL.sub("", morceau)).split())).strip(" ,;:-–—")
                simple = _VERS.sub(" ", normaliser_nom(adresse))
                villes = [v for cle, v in connues.items() if re.search(rf"\b{cle}\b", simple)]
                if villes and _VOIE.search(simple) and re.search(r"\d", adresse) and 15 <= len(adresse) <= 160:
                    # « Technopole El Ghazala, Ariana, Tunis » : la première ville nommée après la voie est la plus précise
                    ville = min(villes, key=lambda v: simple.index(normaliser_nom(v)))
                    trouvees.setdefault(ville, {"ville": ville, "adresse": adresse, "url": page["url"], "page": page["type"], "lue_le": page["lue_le"]})
    return next(iter(trouvees.values())) if len(trouvees) == 1 else None


def proposer(sites):
    """(propositions, issues). Seulement pour un site dont l'appartenance est confirmée."""
    lus = {s["entreprise"]: s for s in sites}
    entreprises = list(Entreprise.objects.prefetch_related("sources").order_by("pk"))
    par_domaine = Counter(e.domaine for e in entreprises if e.domaine)
    propositions, issues = [], []
    for e in entreprises:
        site, voulue, issue = lus.get(e.pk), len(e.description) < DESCRIPTION_SUFFISANTE, ""
        if not voulue and (e.ville or e.pays != "TN"):
            continue
        if not e.site_web:
            issue = "pas de site connu"
        elif site is None or site["etat"] != lecture_site.LU:
            issue = f"site non lu : {site['detail'] or site['etat']}" if site else "site non lu"
        else:
            decision, indices = controle_site.controler(site, e, e.sources.all(), par_domaine[e.domaine] > 1)
            if decision != controle_site.CONFIRME:
                issue = "appartenance du site à confirmer : " + " ; ".join(indices)
        base = {"decision": "", "motif": "", "entreprise": e.pk, "organisation": e.nom, "actuelle": e.description}
        if not issue:
            choix = candidates(site, e) if voulue else []
            if choix:
                c = choix[0]
                propositions.append({**base, "champ": PRESENTATION, "valeur": c["texte"], "ville": "", "autre": choix[1]["texte"] if len(choix) > 1 else "",
                                     "url": c["url"], "page": c["page"], "lue_le": c["lue_le"]})
            lieu = localisation(site) if e.pays == "TN" and not e.ville else None
            if lieu:
                propositions.append({**base, "champ": LOCALISATION, "valeur": lieu["adresse"], "ville": lieu["ville"], "autre": "", "url": lieu["url"], "page": lieu["page"], "lue_le": lieu["lue_le"]})
            issue = "présentation trouvée" if choix else "aucune phrase utilisable" if voulue else ""
        if voulue:
            issues.append({"entreprise": e.pk, "organisation": e.nom, "type": e.type_organisation or "inconnu", "pays": e.pays, "site": e.site_web, "issue": issue})
    return propositions, issues


def verifier(propositions, sites):
    """[message] : une relecture peut choisir une autre phrase de la page, jamais en écrire une."""
    pages = {(s["entreprise"], p["url"]): " ".join(" ".join([*p["meta"].values(), p["pied"], *(b[2] for b in p["blocs"])]).split()) for s in sites for p in s["pages"]}
    erreurs = []
    for p in propositions:
        if p["decision"] != GARDER:
            continue
        valeur = p["valeur"]
        if valeur not in pages.get((int(p["entreprise"]), p["url"]), ""):
            erreurs.append(f"{p['organisation']} : texte absent de la page citée")
        elif p["champ"] == PRESENTATION and not LONGUEUR_MIN <= len(valeur) <= LONGUEUR_MAX:
            erreurs.append(f"{p['organisation']} : présentation trop courte ou trop longue")
        elif p["champ"] == LOCALISATION and normaliser_nom(p["ville"]) not in normaliser_nom(valeur):
            erreurs.append(f"{p['organisation']} : la ville n'est pas dans l'adresse")
    return erreurs


@transaction.atomic
def appliquer(propositions):
    """Enregistre les propositions « garder », une source par ajout, avec sa page et sa date exactes. Relancer n'écrit rien.

    Une ville ou une adresse déjà connue, ou corrigée par un administrateur (même vidée), reste telle quelle. Renvoie {"presentation", "localisation", "deja", "ignorees"}."""
    compte = Counter(presentation=0, localisation=0, deja=0, ignorees=0)
    for p in propositions:
        if p["decision"] != GARDER:
            continue
        e = Entreprise.objects.prefetch_related("sources").get(pk=int(p["entreprise"]))
        champs = {"presentation": p["valeur"]} if p["champ"] == PRESENTATION else {"ville": p["ville"], "adresse": p["valeur"]}
        identifiant = f"{p['champ']}:{e.domaine or e.pk}"
        source = next((s for s in e.sources.all() if (s.source, s.identifiant_externe) == ("site_officiel", identifiant)), None)
        voulu = {"champs": champs, "url": p["url"], "date_collecte": datetime.fromisoformat(p["lue_le"])}
        if source and all(getattr(source, k) == v for k, v in voulu.items()):
            compte["deja"] += 1
            continue
        corrigee = any(s.source == SourceEntreprise.SAISIE_MANUELLE and set(champs) & set(s.champs) for s in e.sources.all())
        if corrigee or source is None and any(getattr(e, c) for c in champs if c != "presentation"):
            compte["ignorees"] += 1
            continue
        source = source or SourceEntreprise(entreprise=e, source="site_officiel", identifiant_externe=identifiant)
        for k, v in voulu.items():
            setattr(source, k, v)
        source.save()
        recalculer(Entreprise.objects.get(pk=e.pk))
        compte[p["champ"]] += 1
    return dict(compte)
