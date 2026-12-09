"""
Contrôles de cohérence entre l'analyse, les besoins et les diagrammes.

`normaliser()` corrige automatiquement ce qui peut l'être sans l'aide du LLM (doublons, références inconnues).
`verifier()` renvoie la liste des problèmes restants, que le pipeline renvoie au LLM pour correction.
"""
from .schemas import Besoins, Diagrammes, identifiant, sans_accents


def _cle(nom):
    return sans_accents(nom).strip().lower()


def normaliser(diagrammes: Diagrammes):
    """Corrige les défauts mécaniques. Renvoie (diagrammes, liste des corrections appliquées)."""
    corrections = []
    dc = diagrammes.classes

    # Classes en double (même identifiant) : on garde la première
    vues, uniques = set(), []
    for c in dc.classes:
        cle = identifiant(c.nom)
        if cle in vues:
            corrections.append(f"classe en double supprimée : {c.nom}")
            continue
        vues.add(cle)
        uniques.append(c)
    dc.classes = uniques

    # Relations vers des classes inconnues, auto-références inutiles ou doublons
    noms = {c.nom for c in dc.classes}
    relations, deja = [], set()
    for r in dc.relations:
        cle = (r.de, r.vers, r.type)
        if r.de not in noms or r.vers not in noms:
            corrections.append(f"relation ignorée (classe inconnue) : {r.de} -> {r.vers}")
        elif cle in deja:
            corrections.append(f"relation en double supprimée : {r.de} -> {r.vers}")
        else:
            deja.add(cle)
            relations.append(r)
    dc.relations = relations

    # Cas d'utilisation en double
    uc = diagrammes.usecase
    vus, cas = set(), []
    for c in uc.cas:
        if (c.id in vus) or any(_cle(c.nom) == _cle(x.nom) for x in cas):
            corrections.append(f"cas d'utilisation en double supprimé : {c.nom}")
            continue
        vus.add(c.id)
        cas.append(c)
    uc.cas = cas
    ids = {c.id for c in uc.cas}
    uc.relations = [r for r in uc.relations if r.de in ids and r.vers in ids]
    return diagrammes, corrections


def verifier(besoins: Besoins, diagrammes: Diagrammes, acteurs_analyse=(), entites_analyse=()):
    """Liste des problèmes de cohérence (chaînes lisibles, renvoyées telles quelles au LLM)."""
    problemes = []
    uc, dc = diagrammes.usecase, diagrammes.classes

    # 1) Chaque acteur du diagramme apparaît dans les besoins (champ « acteurs » ou texte)
    texte_besoins = _cle(" ".join(
        [b.titre + " " + b.description for b in besoins.besoins_fonctionnels]
        + [b.titre + " " + b.description for b in besoins.besoins_non_fonctionnels]))
    acteurs_bf = {_cle(a) for b in besoins.besoins_fonctionnels for a in b.acteurs}
    for a in dict.fromkeys([*uc.acteurs, *(x for c in uc.cas for x in c.acteurs)]):
        if _cle(a) not in acteurs_bf and _cle(a) not in texte_besoins:
            problemes.append(f"L'acteur « {a} » du diagramme de cas d'utilisation n'apparaît dans aucun besoin "
                             f"(ajoute un besoin qui le concerne ou retire-le s'il est hors périmètre).")

    # 2) Chaque BF est couvert par au moins un cas d'utilisation
    couverts = {b for c in uc.cas for b in c.besoins}
    ids_bf = {b.id for b in besoins.besoins_fonctionnels}
    for b in besoins.besoins_fonctionnels:
        if b.id not in couverts:
            problemes.append(f"Le besoin {b.id} « {b.titre} » n'est couvert par aucun cas d'utilisation "
                             f"(ajoute « {b.id} » dans le champ besoins d'un cas, ou crée le cas manquant).")
    for c in uc.cas:
        inconnus = [b for b in c.besoins if b not in ids_bf]
        if inconnus:
            problemes.append(f"Le cas {c.id} référence des besoins inexistants : {inconnus}.")

    # 3) Tout acteur déclaré est relié à un cas ; tout cas a un acteur existant dans la liste des acteurs
    declares = {_cle(a) for a in uc.acteurs}
    utilises = {_cle(a) for c in uc.cas for a in c.acteurs}
    for a in uc.acteurs:
        if _cle(a) not in utilises:
            problemes.append(f"L'acteur « {a} » n'est relié à aucun cas d'utilisation.")
    for c in uc.cas:
        for a in c.acteurs:
            if _cle(a) not in declares:
                problemes.append(f"Le cas {c.id} utilise l'acteur « {a} » absent de la liste des acteurs du diagramme.")

    # 4) Diagramme de classes sans relations, ou avec trop peu de relations : N classes ne forment un seul
    #    modèle connexe qu'avec au moins N-1 relations. Message unique (évite N messages « orpheline »).
    if len(dc.classes) > 1:
        minimum = len(dc.classes) - 1
        if len(dc.relations) < minimum:
            noms = ", ".join(c.nom for c in dc.classes)
            problemes.append(
                f"Le diagramme de classes a {len(dc.relations)} relation(s) pour {len(dc.classes)} classes ({noms}) : "
                f"il en faut au moins {minimum}. Ajoute les relations manquantes (association, composition, agrégation, "
                f"héritage) avec leurs multiplicités, en utilisant EXACTEMENT les noms de classes ci-dessus dans « de » et « vers ».")
        if dc.relations:     # (sans aucune relation, le message ci-dessus suffit)
            reliees = {x for r in dc.relations for x in (r.de, r.vers)}
            for c in dc.classes:
                if c.nom not in reliees:
                    problemes.append(f"La classe « {c.nom} » est orpheline : ajoute une relation avec une autre classe ou supprime-la.")

    # 5) Chaque acteur de l'analyse est repris dans le diagramme de cas d'utilisation
    presents = declares | utilises
    for a in acteurs_analyse:
        if _cle(a) not in presents:
            problemes.append(f"L'acteur « {a} » identifié à l'analyse est absent du diagramme de cas d'utilisation.")

    # 6) Chaque entité identifiée à l'analyse a sa classe
    classes = {identifiant(c.nom) for c in dc.classes}
    for e in entites_analyse:
        if identifiant(e) not in classes:
            problemes.append(f"L'entité « {e} » identifiée à l'analyse n'a pas de classe dans le diagramme de classes.")
    return problemes
