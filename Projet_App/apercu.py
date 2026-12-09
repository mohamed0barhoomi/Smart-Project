"""
Tableau de bord d'un projet (page « Aperçu ») : chiffres clés, répartitions, couverture des besoins, derniers besoins modifiés.

Tout est calculé avec un nombre FIXE de requêtes (agrégats SQL), quel que soit le nombre de besoins ou de diagrammes :
jamais de requête par élément. Le code d'un besoin (BF-03…) est déduit de son rang dans une seule liste ordonnée.
"""
import re

from django.db.models import Count

from ai import modele_diagramme
from ai.schemas import sans_accents
from Besoin_App.models import Besoin
from Chat_App.models import Generation
from Diagramme_App.models import LienTracabilite

MOTS_VIDES = {
    "les", "des", "une", "est", "son", "ses", "leur", "leurs", "ces", "cette", "que", "qui", "pour", "par", "sur", "dans", "avec", "sans",
    "aux", "peut", "doit", "etre", "ete", "afin", "plus", "tout", "tous", "toute", "toutes", "ainsi", "lors", "entre", "vers", "chez", "the",
}
ORDRE_MOSCOW = ("must", "should", "could", "wont", "")
LIBELLES_MOSCOW = {"must": "Must", "should": "Should", "could": "Could", "wont": "Won't", "": "Non défini"}
MAX_NON_COUVERTS = 8


def _racines(texte):
    """Mots significatifs d'un texte, réduits à leur racine (5 premières lettres : « réserver » ~ « réservation »)."""
    mots = re.findall(r"[a-z0-9]+", sans_accents(texte).lower())
    return {m[:5] for m in mots if len(m) >= 3 and m not in MOTS_VIDES}


def _noms_cas_utilisation(diagrammes):
    """Noms des cas d'utilisation des diagrammes de cas d'utilisation (modèle visuel, sinon conversion du PlantUML)."""
    noms = []
    for d in diagrammes:
        if d.type_diagramme != "usecase":
            continue
        modele = d.modele
        if modele is None:
            modele, _ = modele_diagramme.convertir_code(d.code_plantuml, "usecase")
        if modele is not None:
            noms += [e.get("nom", "") for e in modele.get("elements", []) if e.get("kind") == "usecase"]
        else:                                                         # code non convertible : lecture directe des libellés
            noms += [a or b for a, b in re.findall(r'usecase\s+"([^"]+)"|\(([^)\n]+)\)', d.code_plantuml)]
    return [n for n in noms if n.strip()]


def correspond(titre, code, nom, racines_cas, racines_titre=None):
    """Heuristique (secours) : le cas `nom` couvre-t-il le besoin ? Il le cite (« BF-03 ») ou partage assez de mots-clés avec son titre."""
    racines_titre = _racines(titre) if racines_titre is None else racines_titre
    ref = re.compile(rf"\b{re.escape(code.lower().replace('-', ''))}\b|\b{re.escape(code.lower())}\b")
    if ref.search(nom.lower()):
        return True
    commun = racines_titre & racines_cas
    return bool(racines_cas and racines_titre and len(commun) >= min(2, len(racines_cas), len(racines_titre)))


def _couvert(titre, code, cas):
    racines_titre = _racines(titre)
    return any(correspond(titre, code, nom, racines_cas, racines_titre) for nom, racines_cas in cas)


def calculer(projet):
    # 1) UNE requête : tous les besoins (id, type, titre, ordre) -> compteurs, codes BF-01 / BNF-01, couverture
    lignes = list(Besoin.objects.filter(projet=projet).order_by("pk").values_list("pk", "type_besoin", "titre"))
    codes, rang = {}, {"F": 0, "NF": 0}
    for pk, type_besoin, _ in lignes:
        rang[type_besoin] += 1
        codes[pk] = f"{'BF' if type_besoin == 'F' else 'BNF'}-{rang[type_besoin]:02d}"
    nb_bf, nb_bnf = rang["F"], rang["NF"]

    # 2) Répartitions : deux GROUP BY
    moscow = dict(Besoin.objects.filter(projet=projet).values_list("priorite_moscow").annotate(n=Count("pk")))
    maxi = max(moscow.values(), default=1)
    repartition_moscow = [{"code": c or "aucun", "libelle": LIBELLES_MOSCOW[c], "n": moscow[c], "pct": round(100 * moscow[c] / maxi)}
                          for c in ORDRE_MOSCOW if moscow.get(c)]
    libelles = dict(Besoin.CATEGORIE_CHOICES)
    cats = (Besoin.objects.filter(projet=projet, type_besoin="NF").values_list("categorie").annotate(n=Count("pk")).order_by("-n"))
    maxi = max([n for _, n in cats], default=1)
    categories = [{"code": c or "autre", "libelle": libelles.get(c) or "Non catégorisé", "n": n, "pct": round(100 * n / maxi)} for c, n in cats]

    # 3) Diagrammes : une requête (le code n'est lu que pour les diagrammes de cas d'utilisation sans modèle visuel)
    diagrammes = list(projet.diagrammes.order_by("-updated_at"))
    couverture = None
    cas = [(n, _racines(n)) for n in _noms_cas_utilisation(diagrammes)]
    bf = [(pk, titre) for pk, t, titre in lignes if t == "F"]
    # Liens réels (traçabilité enregistrée) : une requête. Sans aucun lien ni diagramme suivi -> estimation par mots-clés (secours).
    lies = set(LienTracabilite.objects.filter(diagramme__projet=projet).values_list("besoin_id", flat=True))
    exact = bool(lies) or any(d.suivi_besoins for d in diagrammes)
    if bf and (cas or exact):
        if exact:
            non = [{"pk": pk, "code": codes[pk], "titre": titre} for pk, titre in bf if pk not in lies]
        else:
            non = [{"pk": pk, "code": codes[pk], "titre": titre} for pk, titre in bf if not _couvert(titre, codes[pk], cas)]
        couverture = {"total": len(bf), "couverts": len(bf) - len(non), "pct": round(100 * (len(bf) - len(non)) / len(bf)),
                      "non_couverts": non[:MAX_NON_COUVERTS], "autres": max(0, len(non) - MAX_NON_COUVERTS), "nb_cas": len(cas),
                      "exacte": exact}

    # 4) 5 derniers besoins modifiés (une requête ; le code vient du dictionnaire ci-dessus)
    derniers = list(Besoin.objects.filter(projet=projet).order_by("-updated_at", "-pk")[:5])
    for b in derniers:
        b.code_calcule = codes.get(b.pk, "")

    # 5) Messages du chat et dernière génération IA
    nb_messages = projet.messages.count()
    generation = Generation.objects.filter(projet=projet, statut="terminee").first()
    return {
        "nb_bf": nb_bf, "nb_bnf": nb_bnf, "nb_besoins": nb_bf + nb_bnf, "nb_diagrammes": len(diagrammes), "nb_messages": nb_messages,
        "moscow": repartition_moscow, "categories": categories, "couverture": couverture, "pas_de_cas": bool(bf) and not cas,
        "derniers_besoins": derniers, "diagrammes": diagrammes[:4], "diagrammes_en_plus": max(0, len(diagrammes) - 4),
        "generation": generation, "vide": not lignes and not diagrammes,
    }
