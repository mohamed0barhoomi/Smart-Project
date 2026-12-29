"""
Profil d'un projet : domaines, compétences, technologies et publics, lus dans le projet lui-même.

    obtenir(projet)        profil à jour. Calcul local, sans IA, refait seulement si le projet a changé
    manques(profil)        ce que le projet ne dit pas, en clair
    profil_ia.enrichir()   facultatif (autre fichier) : compléments proposés par l'IA, vérifiés par Python, acceptés ou non par l'utilisateur
    corrections.corriger() ce que l'utilisateur confirme, ajoute ou retire (autre fichier)

Rien ne vient de l'utilisateur : ni son profil, ni son CV, ni ses préférences. Chaque élément garde sa preuve : la phrase
du projet et l'endroit où elle se trouve. Origines possibles :
    citee     le terme est écrit dans le projet
    deduite   le projet décrit un besoin qui demande cette compétence (« analyser les CV » -> langage naturel)
    ia        proposée par l'IA à partir d'une phrase qui existe vraiment dans le projet
"""
import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from django.db import transaction

from . import correspondance, portee, synonymes_competences
from . import vocabulaire_projet as v
from .correspondance import normaliser
from .models import CapaciteEntreprise, ProfilProjet

CITEE, DEDUITE, IA = "citee", "deduite", "ia"
POIDS_NOM, POIDS_DESCRIPTION, POIDS_CHAT = 4, 3, 1
POIDS_FUTUR, PLUS_TARD = 1, " (plus tard)"      # un souhait pour plus tard ne pèse pas plus qu'un besoin « could »
POIDS_MOSCOW = {"must": 3, "should": 2, "could": 1}
POIDS_PRIORITE = {"haute": 3, "moyenne": 2, "basse": 1}
SEUIL_ESSENTIELLE = 6           # poids cumulé : par exemple deux besoins « must », ou la description et un besoin « must »
PART_DOMAINE_SECONDAIRE = 0.3   # un domaine compte s'il pèse au moins 30 % du premier…
POIDS_DOMAINE_MIN = 3           # … et s'il n'apparaît pas seulement au détour d'une phrase du chat
PREUVES_MAX, EXTRAIT_MAX = 3, 220
# Juste avant le terme : « sans paiement », « no payment » (« san » et « hor » : normaliser() retire le « s » final)
_NEGATION = re.compile(r"(?:^|\s)(?:san|without|aucun|aucune|pas de|pas d|no|not|exclu|excluding|exclude|hor)\s+(?:\S+\s+)?$")


@dataclass
class Passage:
    """Une partie du projet : son nom, sa description, un besoin ou un message du chat."""
    lieu: str
    texte: str
    poids: int


# ---------------------------------------------------------------- Lecture du projet
def collecter(projet):
    """Passages du projet. Les besoins « Won't » sont hors périmètre ; les réponses de l'assistant ne sont pas lues."""
    passages = [Passage("Nom du projet", projet.nom, POIDS_NOM), Passage("Description", projet.description, POIDS_DESCRIPTION)]
    rangs = {"F": 0, "NF": 0}
    for b in projet.besoins.order_by("pk"):
        rangs[b.type_besoin] += 1                        # même numérotation que Besoin.code, sans une requête par besoin
        if b.priorite_moscow == "wont":
            continue
        code = f"{'BF' if b.type_besoin == 'F' else 'BNF'}-{rangs[b.type_besoin]:02d}"
        poids = POIDS_MOSCOW.get(b.priorite_moscow) or POIDS_PRIORITE.get(b.priorite, 2)
        passages.append(Passage(code, f"{b.titre}.\n{b.description}", poids))
    for contenu in projet.messages.filter(role="user").order_by("created_at", "pk").values_list("contenu", flat=True):
        passages.append(Passage("Chat", contenu, POIDS_CHAT))
    return [p for p in passages if p.texte and p.texte.strip()]


def empreinte(passages):
    """Change si le contenu du projet change, et seulement dans ce cas (ni les dates, ni l'utilisateur)."""
    contenu = json.dumps([[p.lieu, p.texte, p.poids] for p in passages], ensure_ascii=False)
    return hashlib.sha256(contenu.encode()).hexdigest()


@lru_cache(maxsize=1)
def version_vocabulaire():
    """Change quand le vocabulaire ou les règles changent : les profils enregistrés sont alors recalculés."""
    from . import vocabulaire_besoins, vocabulaire_relations          # ils utilisent ce module
    contenus = [Path(f).read_bytes().replace(b"\r\n", b"\n") for f in (v.__file__, synonymes_competences.__file__, correspondance.__file__, portee.__file__,
                                                                       vocabulaire_besoins.__file__, vocabulaire_relations.__file__, __file__)]
    return hashlib.sha256(b"".join(contenus)).hexdigest()[:16]


# ---------------------------------------------------------------- Analyse locale
def _motif(expression):
    mots = []
    for mot in expression.split():
        if mot.endswith("*"):
            mots.append(re.escape(normaliser(mot[:-1] + "x")[:-1]) + r"[a-z0-9.]*")      # « x » : évite le singulier
        else:
            mots.append(re.escape(normaliser(mot)))
    return r"\s+".join(mots)


@lru_cache(maxsize=None)
def _regex(expressions):
    """Une seule expression régulière par libellé, à appliquer à un texte passé par normaliser()."""
    return re.compile(r"(?<![a-z0-9+#.])(" + "|".join(_motif(e) for e in sorted(expressions, key=len, reverse=True)) + r")(?![a-z0-9+#])")


def _phrases(texte):
    return [p.strip() for p in re.split(r"(?<=[.!?;])\s+|[\r\n]+", texte) if p.strip()]


def _extrait(phrase):
    return phrase if len(phrase) <= EXTRAIT_MAX else phrase[:EXTRAIT_MAX - 1].rstrip() + "…"


def _termes(regex, phrase_normalisee):
    return {m.group(1) for m in regex.finditer(phrase_normalisee) if not _NEGATION.search(phrase_normalisee[:m.start()])}


def lectures(passages):
    """
    [(Passage, [Lecture])]. Ce que le projet envisage pour plus tard devient un passage à part, de faible poids ;
    ce qu'il exclut n'est dans aucun texte « actuel » (voir portee.py).
    """
    lus = []
    for p in passages:
        phrases = portee.lire(p.texte)
        lus.append((p, phrases))
        futures = [portee.Lecture(l.phrase, l.futur, "", "", l.brut_futur) for l in phrases if l.futur.replace("zzz", "").strip()]
        if futures:
            lus.append((Passage(p.lieu + PLUS_TARD, p.texte, min(p.poids, POIDS_FUTUR)), futures))
    return lus


def _besoins_exprimes(lus):
    """
    ([besoins concrets], [exclusions], [contradictions]), lus avec le vocabulaire des besoins et celui des fonctions.
    Un besoin concret suffit à savoir quoi chercher, même si aucune compétence n'est nommée (« régler un billet par carte »).
    """
    from . import vocabulaire_besoins as vb, vocabulaire_relations as r
    concrets, exclus, contradictions = [], [], []
    preuve = lambda p, l: {"lieu": p.lieu, "extrait": _extrait(l.phrase)}
    for libelle in vb.BESOINS:
        actuels = [(p, l) for p, phrases in lus if not p.lieu.endswith(PLUS_TARD) for l in phrases if vb.demande(libelle, l.actuel)]
        ecartes = [(p, l) for p, phrases in lus for l in phrases if vb.demande(libelle, l.exclu)]
        if ecartes and actuels:
            contradictions.append({"libelle": libelle, "preuves": [preuve(*actuels[0]), preuve(*ecartes[0])]})
        elif ecartes:
            exclus.append({"libelle": libelle, "preuves": [preuve(*ecartes[0])]})
        elif precis := next(((p, l) for p, l in actuels if vb.precis(libelle, l.actuel)), None):
            concrets.append({"libelle": libelle, "preuves": [preuve(*precis)]})
    for _, libelle, expressions in r.FONCTIONS.values():
        regex = _regex(tuple(expressions))
        if trouve := next(((p, l) for p, phrases in lus if not p.lieu.endswith(PLUS_TARD) for l in phrases if _termes(regex, l.actuel)), None):
            concrets.append({"libelle": libelle, "preuves": [preuve(*trouve)]})
    return concrets, exclus, contradictions


def _chercher(passages, trouver):
    """(poids, preuves, termes). Le poids d'un passage ne compte qu'une fois : répéter un mot ne le rend pas plus important."""
    poids, preuves, termes = 0, [], set()
    for passage, phrases in passages:
        trouves = [(l.phrase, t) for l in phrases if (t := trouver(l.brut, l.actuel))]
        if trouves:
            poids += passage.poids
            termes |= set().union(*(t for _, t in trouves))
            preuves.append({"lieu": passage.lieu, "extrait": _extrait(trouves[0][0])})
    return poids, preuves[:PREUVES_MAX], termes


def analyser(passages):
    """Profil sans IA : le même texte donne toujours le même résultat."""
    lus = lectures(passages)
    concrets, exclus, contradictions = _besoins_exprimes(lus)

    def par_expressions(expressions):
        regex = _regex(tuple(expressions))
        return _chercher(lus, lambda _, normalisee: _termes(regex, normalisee))

    def element(libelle, origine, poids, preuves, **plus):
        return {"libelle": libelle, "origine": origine, "poids": poids, "essentielle": poids >= SEUIL_ESSENTIELLE, "preuves": preuves, **plus}

    trier = lambda elements: sorted(elements, key=lambda e: (-e["poids"], e["libelle"]))

    competences = []
    for libelle, expressions in v.COMPETENCES.items():
        poids, preuves, termes = par_expressions(expressions)
        if poids:
            cites = {CapaciteEntreprise.cle(t) for t in termes}
            competences.append(element(libelle, CITEE if CapaciteEntreprise.cle(libelle) in cites else DEDUITE, poids, preuves))

    technologies = []
    for libelle, motif in v.TECHNOLOGIES.items():
        regex = re.compile(motif)

        def trouver(phrase, _, regex=regex):
            return {m.group(0) for m in regex.finditer(phrase) if not _NEGATION.search(normaliser(phrase[:m.start()]) + " ")}
        poids, preuves, _ = _chercher(lus, trouver)
        if poids:
            technologies.append(element(libelle, CITEE, poids, preuves))

    publics = []
    for code, (libelle, expressions) in v.PUBLICS.items():
        poids, preuves, _ = par_expressions(expressions)
        if poids:
            publics.append(element(libelle, CITEE, poids, preuves, code=code))

    domaines = []
    for code, (libelle, expressions) in v.DOMAINES.items():
        poids, preuves, termes = par_expressions(expressions)
        if poids >= POIDS_DOMAINE_MIN:
            # La variété du vocabulaire distingue le sujet du projet d'un mot isolé (« la livraison du projet »)
            domaines.append({"code": code, "libelle": libelle, "poids": poids * len(termes), "preuves": preuves})
    domaines.sort(key=lambda d: (-d["poids"], d["code"]))
    domaines = [d for d in domaines if d["poids"] >= PART_DOMAINE_SECONDAIRE * domaines[0]["poids"]][:3]

    return {"domaines": domaines, "competences": trier(competences), "technologies": trier(technologies), "publics": trier(publics),
            "besoins_concrets": concrets, "exclus": exclus, "contradictions": contradictions,
            "avec_besoins": any(p.lieu.startswith(("BF-", "BNF-")) for p in passages)}


@lru_cache(maxsize=1)
def _tout_ce_qui_dit_un_besoin():
    from . import vocabulaire_relations as r
    return _regex(tuple(dict.fromkeys(e for liste in (*v.COMPETENCES.values(), *(f[2] for f in r.FONCTIONS.values())) for e in liste)))


def non_reconnus(passages):
    """[{lieu, extrait}] : besoins et phrases de la description où l'analyse n'a rien reconnu. Leurs mots lui sont peut-être inconnus."""
    from . import vocabulaire_besoins as vb
    technologies, trouves = [re.compile(m) for m in v.TECHNOLOGIES.values()], []
    for p in passages:
        if p.lieu != "Description" and not p.lieu.startswith("BF-"):
            continue
        phrases = [l for l in portee.lire(p.texte) if l.actuel.replace("zzz", "").strip(" .")]
        compris = lambda l: (_termes(_tout_ce_qui_dit_un_besoin(), l.actuel) or any(vb.demande(b, l.actuel) for b in vb.BESOINS) or any(t.search(l.brut) for t in technologies))
        if p.lieu == "Description":
            trouves += [{"lieu": p.lieu, "extrait": _extrait(l.phrase)} for l in phrases if not compris(l)]
        elif phrases and not any(compris(l) for l in phrases):       # un besoin forme un tout : son titre ou sa description suffit
            trouves.append({"lieu": p.lieu, "extrait": _extrait(phrases[0].phrase)})
    return trouves


def manques(profil):
    """Ce que le projet ne dit pas. On le signale au lieu de le supposer."""
    textes = []
    if not profil.domaines:
        textes.append("Le domaine du projet n'est pas reconnu : décrivez à qui il s'adresse et à quoi il sert.")
    if not profil.competences:
        textes.append("Aucune compétence nécessaire n'est reconnue : décrivez les fonctions attendues.")
    if not profil.technologies:
        textes.append("Aucune technologie n'est citée : les organisations seront comparées sur les compétences et le domaine.")
    if not profil.analyse.get("avec_besoins"):
        textes.append("Le projet n'a pas encore de besoins : l'analyse repose sur sa description.")
    for c in profil.contradictions:
        demande, exclusion = c["preuves"]
        textes.append(f"Le projet se contredit sur « {c['libelle']} » : demandé dans {demande['lieu']} (« {demande['extrait']} »), exclu dans {exclusion['lieu']} (« {exclusion['extrait']} »). À préciser.")
    return textes


# ---------------------------------------------------------------- Enregistrement
def obtenir(projet):
    """ProfilProjet à jour. Si le projet change, les propositions de l'IA en attente sont effacées ; les corrections de l'utilisateur restent."""
    passages = collecter(projet)
    contenu, version = empreinte(passages), version_vocabulaire()
    profil = ProfilProjet.objects.filter(projet=projet).first()
    if profil and (profil.empreinte, profil.version) == (contenu, version):
        return profil
    valeurs = {"empreinte": contenu, "version": version, "analyse": analyser(passages)}
    if profil is None or profil.empreinte != contenu:
        valeurs |= {"complements_ia": {}, "modele_ia": "", "date_ia": None}
    with transaction.atomic():
        profil, _ = ProfilProjet.objects.update_or_create(projet=projet, defaults=valeurs)
    return profil
