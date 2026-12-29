"""
Portée des phrases d'un projet : ce qu'il demande maintenant, ce qu'il exclut et ce qu'il envisage pour plus tard (français et anglais).

    « Le paiement en ligne n'est pas inclus, une carte montre les arrêts. »   exclu : le paiement ; demandé : la carte
    « The project may support electronic signatures later. »                 plus tard : la signature
    « L'entreprise n'a pas de site web. »                                    un manque actuel : ni demandé, ni exclu

lire(texte) rend des morceaux de phrase avec leur portée. Les vocabulaires sont ensuite cherchés séparément dans chaque portée :
une expression n'est donc jamais reconnue dans ce que le projet exclut. Aucun mot n'est ajouté au texte.
"""
import re
import unicodedata
from dataclasses import dataclass

from .correspondance import normaliser

ACTUEL, FUTUR, EXCLU, ABSENT = "actuel", "futur", "exclu", "absent"
COUPE = " zzz "          # remplace un passage retiré : deux mots éloignés ne deviennent pas voisins


@dataclass(frozen=True)
class Lecture:
    """Une phrase, et ses parties selon leur portée (textes passés par normaliser)."""
    phrase: str
    actuel: str
    futur: str
    exclu: str
    brut: str            # texte d'origine de la partie actuelle : sert aux technologies (casse utile)
    brut_futur: str = ""


# Tous les motifs s'appliquent à un texte en minuscules, sans accents, de même longueur que l'original
_FIN_FR = (r"(?:inclu\w*|compri(?:s|se|ses)|prevu\w*|necessaires?|requi(?:s|se|ses)|demande\w*|souhaite\w*|voulue?s?|gere\w*|propose\w*|pri(?:s|se|ses) en charge|disponibles?|traite\w*|couvert\w*|integre\w*|"
           r"realise\w*|developpe\w*|livre\w*|d'actualite|au programme|dans (?:le |ce |notre )?(?:perimetre|projet|cette version)|utiles?)")
_ADV = r"(?:(?:donc|toutefois|pas|encore|pour l'instant|pour le moment|currently|yet|be|to be) )*"
_FIN_EN = r"(?:includ\w*|need\w*|requir\w*|support\w*|plann?ed|necessary|cover\w*|provid\w*|offer\w*|handled|part of|in (?:the )?scope|wanted|available|implement\w*|in this (?:version|release)|considered)"
# « X n'est pas inclus » : le sujet est avant
_PREDICAT_EXCLU = re.compile(
    rf"\b(?:n'est|n'etait|ne sont|ne sera|ne seront|ne serait|ne doit|ne doivent|ne peut|n'ont|n'a) {_ADV}(?:etre )?{_FIN_FR}\b"
    r"|\b(?:n'est|ne sont|ne sera|ne seront) ni\b|\bne (?:fait|font|fera|feront) (?:donc |plus )?pas partie\b"
    r"|\b(?:est|sont|sera|seront|reste|restent|a ete|ont ete) (?:volontairement |explicitement )?(?:exclue?s?|ecartee?s?|abandonnee?s?|hors[ -](?:du |de )?(?:perimetre|projet|sujet|champ|scope))\b"
    r"|\b(?:en dehors|hors)[ -](?:du |de la |de )?(?:perimetre|scope|champ|portee)\b|\bnon[ -](?:inclu(?:s|se|ses)|compri(?:s|se|ses)|prevue?s?|demandee?s?)\b|\bpas (?:inclu(?:s|se|ses)|compri(?:s|se|ses)|prevue?s?)\b"
    rf"|\b(?:is|are|was|were|has been|have been)(?:n't| not) {_ADV}(?:been )?{_FIN_EN}\b|\b(?:(?:will|shall|should|would)(?:n't| not)|won't) (?:be|have been) {_ADV}{_FIN_EN}\b"
    rf"|\b(?:is|are|remains?|stays?|will be|has been|have been) (?:explicitly |deliberately )?(?:excluded|ruled out|left out|dropped|out[ -]of[ -](?:the )?(?:project'?s? )?scope|outside (?:of )?(?:the )?(?:project|scope)\b)"
    rf"|\bout[ -]of[ -](?:the )?(?:project )?scope\b|\boutside (?:of )?(?:the )?(?:project'?s? )?scope\b|\bnot (?:included|needed|required|supported|in scope|part of|planned)\b|^\s*excluded\b|\bexclus(?:ions?)?(?= ?:)|\bexclusions?\b$")
# « Le projet n'inclut pas X » : l'objet est après
_VERBE_FR = r"(?:inclu\w*|compren\w*|comprend|ger(?:e|ent|era|eront|er)|propos\w*|offr\w*|v(?:eut|eulent|oulons|oudr\w*)|souhait\w*|prevo\w*|prevoi\w*|contien\w*|contenir|couvr\w*|traiter?a?|necessit\w*|demand\w*|exig\w*|requi\w*|integr\w*|cherch\w*)"
_VERBE_EN = r"(?:use|need|require|want|include|contain|cover|offer|provide|support|handle|manage|have|feature|plan|involve|integrate|accept|process)"
_OBJET_EXCLU = re.compile(
    rf"\b(?:ne |n')(?:\w+ ){{0,2}}?{_VERBE_FR} (?:donc |plus )?(?:pas|aucune?|ni)\b|\b(?:ne |n')(?:\w+ )?(?:doit|doivent|va|vont|faut) pas (?:\w+ )?{_VERBE_FR}\b|\bn'(?:a|ont|avons|aura|auront) (?:pas|aucun) besoin\b"
    rf"|\b(?:does|do|did|will|shall|should|must|would)(?:n't| not) (?:\w+ )?{_VERBE_EN}\b|\bwon't (?:\w+ )?{_VERBE_EN}\b|\bno need (?:for|of|to)\b|\bpas besoin d|\b(?:nous |on |we |i )?(?:excluons|exclut|exclude|excludes|excluding|a l'exclusion d\w*|a l'exception d\w*)\b|\bon n'a pas besoin\b")
_ENTETE_EXCLU = re.compile(r"^\W*(?:\d[\d.]*\s*)?(?:(?:(?:elements?|fonctions?|fonctionnalites?|points?|features?|items?)\s+)?(?:hors[ -](?:du )?(?:perimetre|projet|scope|champ)|non (?:inclus?e?s?|comprise?s?)|pas (?:inclus?e?s?|comprise?s?)|exclusions?|exclue?s?|excluded|"
                          r"out[ -]of[ -]scope|not (?:in|within) (?:the )?scope|not included|what (?:we|it) (?:will not|won't) do|ce que le projet ne fait pas|won't have)[^:.]{0,40})(?::|\s*$)")
# Un manque actuel, pas une décision
_MANQUE = re.compile(r"\b(?:n'(?:a|ont|avons|avait) (?:actuellement |aujourd'hui |encore )?(?:pas|aucune?)|ne (?:dispos\w+|poss\w+) (?:actuellement |encore |d')*(?:pas|aucune?|d'aucune?)|(?:do|does|did)(?:n't| not) (?:currently |yet )?have|has no|have no|had no|currently no)\b")
# « sans X », « no X » : quelques mots seulement, prolongés par « ni » / « ou »
_LOCAL = re.compile(r"\b(?:sans|without|aucune?|ni|neither|nor|no|pas (?:de|du|des|une?)|pas d'|not (?:an?|the|any))\b[ ']?")
_LOCAL_SANS_EFFET = re.compile(r"\b(?:sans (?:contact|fil|cesse|doute|faute|delai|interruption|limite|effort|arret|attendre|attente)|without (?:delay|limit|interruption|effort|waiting)|no[ -]?(?:shows?|one|code|matter|longer|later than|more than|less than|one)|"
                               r"not (?:only|just|less|more)|pas (?:que|seulement|uniquement|moins|plus)|non seulement)\b")
# « ne peut pas fonctionner sans paiement » : le besoin est affirmé
_DOUBLE = re.compile(r"\b(?:ne (?:peut|peuvent|saurait|pourra|doit) (?:pas|jamais|rien)|impossible|inutile|cannot|can't|can not|useless|never|nothing|not \w+|n'a (?:pas|aucun) (?:de )?sens|rien)\b[^,;:]{0,50}$")
_FUTUR = re.compile(
    r"\bulterieur\w*|\b(?:version|phase|etape|lot|evolution|iteration)s? (?:future|suivante|prochaine|ulterieure)s?\b|\bprochaines? (?:version|phase|etape)s?\b|\bfutures? (?:version|phase|evolution|module|integration|fonctionnalite)s?\b|\b(?:integration|perspective|evolution|fonctionnalite)s? futures?\b"
    r"|\b(?:a terme|a l'avenir|dans un (?:second|deuxieme) temps|en option|pourquoi pas|envisag\w+|non prioritaires?|evolutions? possibles?)\b"
    r"|\b(?:est|sont|reste|restent|sera|seront) (?:\w+ )?(?:optionnel\w*|facultati\w*|eventuel\w*)|(?:^|\W)(?:optionnel\w*|facultati\w*)\W*$|\b(?:is|are|remains?|be) optional\b|\boptionally\b|(?:^\W*|[-–] ?)optional\W*$"
    r"|\b(?:pourrait|pourraient)\b|\b(?:plus tard|un jour)\b(?=[^,;:]*\b(?:sera|seront|ajout\w*|developp\w*|integr\w*|propos\w*)\b)|\b(?:sera|seront|pourra|pourront|ajout\w*|developp\w*|integr\w*|propos\w*|envisag\w*|prevu\w*)\b[^,;:]*\b(?:plus tard|un jour)\b|^\W*plus tard\b"
    r"|\b(?:in (?:the|a) (?:future|later)|in future|later (?:version|phase|release|stage|sprint|on\b)\w*|(?:future|next) (?:version|phase|release|iteration|work|enhancement|feature|improvement)s?|eventually|nice[ -]to[ -]have|down the road|stretch goals?|low priority|not a priority)\b"
    r"|\b(?:may|might|could|can|will|would|to)\b[^,;:]*\b(?:later|one day|some day|someday)\b|\b(?:added|supported|planned|considered|introduced) later\b|\b(?:may|might) (?:also |then )?(?:add|support|include|integrate|offer|accept|take|provide|introduce|become)\b|\b(?:en|in|for|pour|dans (?:la|une|le)) (?:phase|lot|version|v) ?(?:2|3|ii)\b|\bv ?[23]\b")
# « ajouter éventuellement un chat » : seulement ce qui suit
_FUTUR_LOCAL = re.compile(r"\b(?:eventuellement|peut-etre|possibly|perhaps|maybe)\b")
# Un but n'est ni une exclusion ni un souhait : « so that I don't have to call », « pour ne pas avoir à payer par carte »
_BUT = re.compile(r"\b(?:so that|so (?:i|we|they|users?) (?:can|do|don't)|in order (?:to|that)|afin (?:que|de|d')|pour (?:que|ne pas|eviter)|to avoid)\b")
_CORVEE = re.compile(r"\b(?:do|does|did)(?:n't| not) have to\b|\bn'(?:a|ont|ai|avons) (?:pas|plus) a \w+")
_ENTETE_FUTUR = re.compile(r"^\W*(?:\d[\d.]*\s*)?(?:perspectives?|evolutions?|ameliorations?|future|nice to have|later|plus tard|bonus|optional|options?|stretch goals?)[^:.]{0,40}:")
_CONTRASTE = re.compile(r";|(?:,\s*)?\b(?:mais|cependant|toutefois|neanmoins|en revanche|par contre|tandis que|alors que|but|however|although|whereas|while|yet it)\b")
_PLURIEL = re.compile(r"\b(?:ne sont|ne seront|ne font|ne feront|ne doivent|sont|seront|restent|are|were|remain|have)\b|\bwill\b|\bwon't\b")
_VERBE = re.compile(r"\b(?:est|sont|a|ont|doit|doivent|peut|peuvent|veut|affiche\w*|montre\w*|permet\w*|propose\w*|is|are|has|must|should|can|will|shows?|displays?|wants?|needs?|lets?|allows?|helps?)\b")
_RENVOI = re.compile(r"^\W*(?:c'est|cela|ceci|ce(?:tte|t)? (?:\w+ )?|it|this|that|this (?:\w+ )?|these|ce besoin|la fonction|le besoin)?\W*$")
_PUCE = re.compile(r"^\s*(?:[-*•—–▪●○o]|\d+[.)])\s+")
_SUITE_CIRCONSTANCE = re.compile(r"^(?:\s*(?:dans|pour|a|au|in|for|from|at|of|by|de|du|par)?\s*(?:cette|ce|la|le|the|this|notre|our|premiere|first|initiale?|actuelle?|version|projet|project|release|phase|scope|perimetre|instant|moment|now|mvp|stage|lancement|launch)\b)*\W*$")


def _plat(texte):
    """Minuscules sans accents, un caractère pour un caractère."""
    return "".join((unicodedata.normalize("NFD", c)[0].lower() or c)[:1] for c in texte.replace("’", "'").replace("\u00a0", " "))


def _segments(plat):
    """[(début, fin)] séparés par « mais », « but », « ; »…"""
    bornes, debut = [], 0
    for m in _CONTRASTE.finditer(plat):
        bornes.append((debut, m.start()))
        debut = m.end()
    return [(a, b) for a, b in [*bornes, (debut, len(plat))] if plat[a:b].strip()]


def _clauses(plat, debut, fin):
    """[(début, fin)] séparés par une virgule, deux points ou une parenthèse."""
    morceaux, depart = [], debut
    for m in re.finditer(r"[,:()]", plat[debut:fin]):
        morceaux.append((depart, debut + m.start()))
        depart = debut + m.end()
    return [(a, b) for a, b in [*morceaux, (depart, fin)] if plat[a:b].strip()]


def _marquer(plat, portees):
    """Écrit dans `portees` la portée de chaque caractère. Renvoie EXCLU ou FUTUR si la phrase parle seulement de la précédente."""
    renvoi = None

    def poser(a, b, portee):
        for i in range(a, b):
            if portees[i] in (ACTUEL, FUTUR) if portee != FUTUR else portees[i] == ACTUEL:
                portees[i] = portee

    for m in re.finditer(r"\(([^()]*)\)", plat):           # « signature électronique (optionnelle) », « SMS (out of scope) »
        seul = [x for x, motif in ((EXCLU, _PREDICAT_EXCLU), (FUTUR, _FUTUR)) if (t := motif.search(m.group(1))) and not re.search(r"\w{3,}", m.group(1)[:t.start()])
                and _SUITE_CIRCONSTANCE.match(m.group(1)[t.end():])]
        if seul:
            avant = max((x.end() for x in re.finditer(r"[,:;]|\b(?:et|and|ou|or)\b", plat[:m.start()])), default=0)
            poser(avant, m.end(), seul[0])
    buts = [m.start() for m in _BUT.finditer(plat)]
    limites = [(a, b) for debut, fin in _segments(plat) for a, b in zip([debut, *(x for x in buts if debut < x < fin)], [*(x for x in buts if debut < x < fin), fin])]
    for debut, fin in limites:
        if _BUT.match(plat, debut) and debut:               # la partie « so that… » : une négation y décrit la corvée évitée
            for m in (*_OBJET_EXCLU.finditer(plat, debut, fin), *_CORVEE.finditer(plat, debut, fin), *_LOCAL.finditer(plat, debut, fin), *_MANQUE.finditer(plat, debut, fin)):
                if not _LOCAL_SANS_EFFET.match(plat, m.start()):
                    poser(m.start(), fin, ABSENT)
            continue
        clauses = _clauses(plat, debut, fin)
        for portee, entete in ((EXCLU, _ENTETE_EXCLU), (FUTUR, _ENTETE_FUTUR)):
            if entete.search(plat[debut:fin]) and ":" in plat[debut:fin]:
                poser(debut, fin, portee)
        for rang, (a, b) in enumerate(clauses):
            clause = plat[a:b]
            predicat = _PREDICAT_EXCLU.search(clause)
            if predicat and not _DOUBLE.search(clause[:predicat.start()]):
                avant, apres = clause[:predicat.start()], clause[predicat.end():]
                if re.match(r"\s*$", avant) and not _SUITE_CIRCONSTANCE.match(apres):
                    poser(a, fin, EXCLU)                    # « Non inclus dans le lot : A, B »
                elif _RENVOI.match(avant) and rang == 0:
                    renvoi = EXCLU
                    poser(a, b, EXCLU)
                else:
                    depart = a
                    if _PLURIEL.search(clause):             # « A, B et C ne sont pas inclus »
                        while rang and not _VERBE.search(plat[clauses[rang - 1][0]:clauses[rang - 1][1]]):
                            rang -= 1
                            depart = clauses[rang][0]
                    et = None if depart != a else re.search(r"\b(?:et|and) (?=[^,]*$)", avant)
                    if et and _VERBE.search(avant[:et.start()]):
                        depart = a + et.end()               # « la carte montre les arrêts et le paiement est exclu »
                    poser(depart, b, EXCLU)
                continue
            if corvee := _CORVEE.search(clause):
                poser(a + corvee.start(), b, ABSENT)
                continue
            objet = _OBJET_EXCLU.search(clause)
            if objet and not _DOUBLE.search(clause[:objet.start()]):
                poser(a + objet.start(), fin, EXCLU)
                break
        for a, b in clauses:
            clause = plat[a:b]
            for m in _MANQUE.finditer(clause):
                poser(a + m.start(), b, ABSENT)
            for m in _LOCAL.finditer(clause):
                if portees[a + m.start()] != ACTUEL or _LOCAL_SANS_EFFET.match(clause, m.start()):
                    continue
                if _DOUBLE.search(clause[:m.start()]):
                    portees[a + m.start():a + m.end()] = [ABSENT] * (m.end() - m.start())
                    continue
                reste = clause[m.end():]
                if re.match(r"(?:utiliser|using|use of|recourir a|recours a|integrer|integrating)\b", reste):
                    poser(a + m.start(), b, EXCLU)
                    continue
                if re.match(r"(?:que |s'|se |quitter|passer|avoir|devoir|\w{2,}(?:er|ir|re|ing)\b)", reste) and m.group(0).strip() in ("sans", "without"):
                    continue                                # « sans se déplacer », « without leaving » : une manière de faire
                portee_mots = re.match(r"(?:(?!(?:et|and|avec|with|pour|for|afin|so|car|because|qui|that|which|dans|in|sur|on|a|to)\b)[^\s]+\s*){1,4}(?:(?:ou|or|ni|nor)\s+(?:(?!(?:et|and|avec|with|pour|for|afin|so)\b)[^\s]+\s*){1,4})*", reste)
                if portee_mots:
                    poser(a + m.start(), a + m.end() + portee_mots.end(), EXCLU)
            if local := _FUTUR_LOCAL.search(clause):
                poser(a + local.start() if re.search(r"\w{3,}", clause[local.end():]) else a, b, FUTUR)
            futur = _FUTUR.search(clause)
            if futur:
                if _RENVOI.match(clause[:futur.start()]) and _SUITE_CIRCONSTANCE.match(clause[futur.end():]) and a == clauses[0][0] and len(clauses) == 1:
                    renvoi = renvoi or FUTUR
                poser(a, b, FUTUR)
                # « CRM : intégration future envisagée » : le sujet est avant les deux points ; « à terme, la signature… » : il est après
                rang = clauses.index((a, b))
                if rang and plat[clauses[rang - 1][1]] == ":" and rang == 1:
                    poser(*clauses[0], FUTUR)
                elif not re.search(r"\w{3,}", clause[:futur.start()] + clause[futur.end():]) and rang + 1 < len(clauses):
                    poser(*clauses[rang + 1], FUTUR)
        for a, b in clauses:                                # « 3D : exclu »
            if a != debut and plat[clauses[0][1]] == ":" and (a, b) == clauses[1] and all(p == EXCLU for p, c in zip(portees[a:b], plat[a:b]) if c.isalpha()) and _PREDICAT_EXCLU.search(plat[a:b]) \
                    and _SUITE_CIRCONSTANCE.match(plat[a + _PREDICAT_EXCLU.search(plat[a:b]).end():b]):
                poser(*clauses[0], EXCLU)
    return renvoi


def _garder(texte, portees, voulues):
    """Le texte dont la portée est voulue ; le reste devient une coupe."""
    morceaux, coupe = [], False
    for c, p in zip(texte, portees):
        if p in voulues:
            morceaux.append(c)
            coupe = False
        elif not coupe:
            morceaux.append(COUPE)
            coupe = True
    return "".join(morceaux)


def lire(texte):
    """[Lecture] : une par phrase du texte."""
    lues, en_tete, puces = [], None, None
    for ligne in texte.splitlines() or [""]:
        if not ligne.strip():
            en_tete = puces = None
            continue
        puce = bool(_PUCE.match(ligne))
        if en_tete and puces is None:
            puces = puce
        elif en_tete and puces and not puce:                # la liste est finie
            en_tete = puces = None
        for phrase in (p.strip() for p in re.split(r"(?<=[.!?;])\s+", ligne) if p.strip()):
            plat = _plat(phrase)
            titre_exclu, titre_futur = _ENTETE_EXCLU.search(plat), _ENTETE_FUTUR.search(plat)
            seul = plat.rstrip().endswith(":") or bool(titre_exclu) and ":" not in plat and not plat.rstrip().endswith((".", "!", "?"))
            if seul:
                en_tete, puces = (EXCLU if titre_exclu or _PREDICAT_EXCLU.search(plat) or _OBJET_EXCLU.search(plat) else FUTUR if titre_futur or _FUTUR.search(plat) else None), None
            portees = [ACTUEL] * len(plat)
            if en_tete and not seul:
                portees = [en_tete] * len(plat)
            else:
                renvoi = _marquer(plat, portees)
                if renvoi and lues and not seul:            # « Paiement en ligne. Non inclus dans cette version. »
                    p = lues[-1][0]
                    lues[-1] = (p, [renvoi if x == ACTUEL else x for x in lues[-1][1]])
            lues.append((phrase, portees))
    return [Lecture(p, *(normaliser(_garder(p, portees, {x})) for x in (ACTUEL, FUTUR, EXCLU)), _garder(p, portees, {ACTUEL}), _garder(p, portees, {FUTUR})) for p, portees in lues]
