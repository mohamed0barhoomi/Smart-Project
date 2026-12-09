"""
Modèle JSON des diagrammes (source de vérité de l'éditeur visuel).

    modele (dict JSON)  --vers_plantuml()-->  code PlantUML   (aperçu, exports, validation, historique, IA)
    code PlantUML       --depuis_plantuml()-> modele          (anciens diagrammes, onglet « Code », IA)
    Diagrammes (IA)     --depuis_ia()------> modele

Le modèle contient aussi les positions (x, y, w, h) : elles ne servent qu'à l'éditeur visuel, PlantUML les ignore.
Un élément peut avoir un `parent` (la frontière du système qui le contient) ; x/y sont alors relatifs à ce parent.

Format :
    {"version": 1, "type": "classe" | "usecase",
     "elements":  [{"id", "kind", "nom", "attributs": [{"v","nom","type"}], "methodes": [{"v","nom","params","retour"}],
                    "valeurs": [...], "texte", "parent", "x", "y", "w", "h"}],
     "relations": [{"id", "de", "vers", "type", "label", "mult_de", "mult_vers", "oriente"}]}
"""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

KINDS_CLASSE = ("class", "interface", "abstract", "enum", "note")
KINDS_USECASE = ("actor", "usecase", "boundary", "note")
TYPES_RELATION = ("association", "heritage", "realisation", "composition", "agregation", "dependance", "include", "extend", "note")
RELATIONS_USECASE = ("association", "heritage", "include", "extend", "note")
RELATIONS_CLASSE = ("association", "heritage", "realisation", "composition", "agregation", "dependance", "note")
MAX_ELEMENTS = 200


class ConversionImpossible(Exception):
    """Le code PlantUML ne peut pas être converti sans perte en modèle visuel."""

    def __init__(self, message, ligne=None):
        super().__init__(message)
        self.message, self.ligne = message, ligne


class ModeleInvalide(ValueError):
    pass


def _court(v, n):
    return " ".join(str(v).replace('"', "'").split())[:n]


class Membre(BaseModel):
    model_config = ConfigDict(extra="ignore")
    v: Literal["+", "-", "#", "~"] = "+"
    nom: str = Field(default="", max_length=120)
    type: str = Field(default="", max_length=120)

    @field_validator("nom", "type", mode="before")
    @classmethod
    def _n(cls, v):
        return _court(v, 120)


class Methode(BaseModel):
    model_config = ConfigDict(extra="ignore")
    v: Literal["+", "-", "#", "~"] = "+"
    nom: str = Field(default="", max_length=120)
    params: str = Field(default="", max_length=200)
    retour: str = Field(default="", max_length=120)

    @field_validator("nom", "params", "retour", mode="before")
    @classmethod
    def _n(cls, v):
        return _court(v, 200)


class Element(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(pattern=r"^[A-Za-z0-9_]{1,40}$")
    kind: Literal["class", "interface", "abstract", "enum", "actor", "usecase", "boundary", "note"]
    nom: str = Field(default="", max_length=150)
    attributs: list[Membre] = []
    methodes: list[Methode] = []
    valeurs: list[str] = []
    texte: str = Field(default="", max_length=600)
    parent: str | None = None
    besoins: list[int] = []            # cas d'utilisation : identifiants (pk) des besoins fonctionnels couverts (traçabilité)
    x: float | None = None
    y: float | None = None
    w: float | None = None
    h: float | None = None

    @field_validator("nom", mode="before")
    @classmethod
    def _nom(cls, v):
        return _court(v, 150)

    @field_validator("texte", mode="before")
    @classmethod
    def _texte(cls, v):
        return str(v).replace('"', "'").replace("\r", "")[:600]

    @field_validator("valeurs", mode="before")
    @classmethod
    def _valeurs(cls, v):
        return [re.sub(r"[^\w]", "", str(x))[:60] for x in v if str(x).strip()]

    @field_validator("besoins", mode="before")
    @classmethod
    def _besoins(cls, v):
        if not isinstance(v, (list, tuple, set)):
            return []
        propres = []
        for x in v:
            try:
                n = int(x)
            except (TypeError, ValueError):
                continue
            if n > 0 and n not in propres:
                propres.append(n)
        return propres[:200]

    @field_validator("x", "y", "w", "h", mode="before")
    @classmethod
    def _num(cls, v):
        if v is None:
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return f if abs(f) < 100000 else None


class Relation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(pattern=r"^[A-Za-z0-9_]{1,40}$")
    de: str
    vers: str
    type: Literal["association", "heritage", "realisation", "composition", "agregation", "dependance", "include", "extend", "note"] = "association"
    label: str = Field(default="", max_length=150)
    mult_de: str = Field(default="", max_length=20)
    mult_vers: str = Field(default="", max_length=20)
    oriente: bool = False

    @field_validator("label", "mult_de", "mult_vers", mode="before")
    @classmethod
    def _t(cls, v):
        return _court(v, 150)


class Modele(BaseModel):
    model_config = ConfigDict(extra="ignore")
    version: int = 1
    type: Literal["classe", "usecase"]
    elements: list[Element] = Field(default=[], max_length=MAX_ELEMENTS)
    relations: list[Relation] = Field(default=[], max_length=MAX_ELEMENTS * 3)

    @model_validator(mode="after")
    def _coherence(self):
        autorises = KINDS_CLASSE if self.type == "classe" else KINDS_USECASE
        ids = set()
        for e in self.elements:
            if e.kind not in autorises:
                raise ValueError(f"l'élément « {e.nom or e.id} » ({e.kind}) n'existe pas dans un diagramme de type {self.type}")
            if e.id in ids:
                raise ValueError(f"identifiant en double : {e.id}")
            ids.add(e.id)
        for e in self.elements:
            if e.parent and (e.parent not in ids or e.parent == e.id):
                e.parent = None
        rids = set()
        for r in self.relations:
            if r.id in rids:
                raise ValueError(f"identifiant de relation en double : {r.id}")
            rids.add(r.id)
        # relations dont une extrémité a disparu : ignorées (elles ne peuvent pas être dessinées)
        self.relations = [r for r in self.relations if r.de in ids and r.vers in ids and r.de != r.vers]
        return self


def valider(donnees, type_attendu=None):
    """Valide et normalise un modèle (dict). Lève ModeleInvalide avec un message lisible."""
    if not isinstance(donnees, dict):
        raise ModeleInvalide("Le modèle du diagramme est invalide.")
    donnees = dict(donnees)
    if type_attendu:
        donnees["type"] = type_attendu
    try:
        return Modele.model_validate(donnees)
    except ValidationError as e:
        err = e.errors()[0]
        msg = err["msg"].replace("Value error, ", "")
        raise ModeleInvalide(f"Modèle invalide : {msg}" if err["loc"] == () else
                             f"Modèle invalide ({'.'.join(str(p) for p in err['loc'])}) : {msg}") from e


def vide(type_diagramme):
    return {"version": 1, "type": type_diagramme, "elements": [], "relations": []}


# ---------------------------------------------------------------------------------------------------------------------
# Modèle -> PlantUML
# ---------------------------------------------------------------------------------------------------------------------
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_FLECHES = {"association": "--", "heritage": "--|>", "realisation": "..|>", "composition": "*--", "agregation": "o--",
            "dependance": "..>", "include": "..>", "extend": "..>", "note": ".."}


def _nom_affiche(e):
    return e.nom or e.id


def _alias(e):
    """Nom utilisé dans les relations : le nom lui-même s'il est un identifiant PlantUML valide, sinon l'id."""
    if e.kind in ("class", "interface", "abstract", "enum") and _IDENT.match(e.nom or ""):
        return e.nom
    return e.id


def _membre(m):
    return f"  {m.v} {m.nom} : {m.type}" if m.type else f"  {m.v} {m.nom}"


def _methode(m):
    retour = f" : {m.retour}" if m.retour else ""
    return f"  {m.v} {m.nom}({m.params}){retour}"


def _note_lignes(e, alias):
    texte = e.texte.strip()
    if "\n" in texte:
        return [f"note as {alias}", *[f"  {l}" for l in texte.split("\n")], "end note"]
    return [f'note "{texte or " "}" as {alias}']


def vers_plantuml(modele):
    """Code PlantUML (str) d'un modèle valide (Modele ou dict)."""
    m = modele if isinstance(modele, Modele) else valider(modele)
    return _classes_vers_plantuml(m) if m.type == "classe" else _usecase_vers_plantuml(m)


def _classes_vers_plantuml(m):
    lignes = ["@startuml", "skinparam classAttributeIconSize 0"]
    par_id = {e.id: e for e in m.elements}
    for e in m.elements:
        if e.kind == "note":
            lignes += _note_lignes(e, e.id)
            continue
        mot = {"class": "class", "interface": "interface", "abstract": "abstract class", "enum": "enum"}[e.kind]
        nom = e.nom or e.id
        tete = f"{mot} {nom}" if _IDENT.match(nom) else f'{mot} "{nom}" as {e.id}'
        lignes.append(tete + " {")
        if e.kind == "enum":
            lignes += [f"  {v}" for v in e.valeurs]
        else:
            lignes += [_membre(a) for a in e.attributs if a.nom]
            lignes += [_methode(a) for a in e.methodes if a.nom]
        lignes.append("}")
    for r in m.relations:
        a, b = par_id[r.de], par_id[r.vers]
        fleche = _FLECHES[r.type]
        if r.type == "association" and r.oriente:
            fleche = "-->"
        mult_de = f' "{r.mult_de}"' if r.mult_de and r.type not in ("heritage", "realisation", "note") else ""
        mult_vers = f' "{r.mult_vers}"' if r.mult_vers and r.type not in ("heritage", "realisation", "note") else ""
        ligne = f"{_alias(a)}{mult_de} {fleche}{mult_vers} {_alias(b)}"
        if r.label and r.type != "note":
            ligne += f" : {r.label}"
        lignes.append(ligne)
    lignes.append("@enduml")
    return "\n".join(lignes)


def _usecase_vers_plantuml(m):
    lignes = ["@startuml", "left to right direction", "skinparam packageStyle rectangle"]
    for e in m.elements:
        if e.kind == "actor":
            lignes.append(f'actor "{_nom_affiche(e)}" as {e.id}')
    for e in m.elements:
        if e.kind == "note":
            lignes += _note_lignes(e, e.id)
    hors = [e for e in m.elements if e.kind == "usecase" and not e.parent]
    for e in m.elements:
        if e.kind == "boundary":
            lignes.append(f'rectangle "{_nom_affiche(e)}" {{')
            lignes += [f'  usecase "{_nom_affiche(u)}" as {u.id}' for u in m.elements if u.kind == "usecase" and u.parent == e.id]
            lignes.append("}")
    lignes += [f'usecase "{_nom_affiche(u)}" as {u.id}' for u in hors]
    for r in m.relations:
        fleche = {"association": "-->" if r.oriente else "--", "heritage": "--|>", "include": "..>", "extend": "..>", "note": ".."}[r.type] \
            if r.type in RELATIONS_USECASE else "--"
        ligne = f"{r.de} {fleche} {r.vers}"
        if r.type in ("include", "extend"):
            ligne += f" : <<{r.type}>>"
        elif r.label and r.type != "note":
            ligne += f" : {r.label}"
        lignes.append(ligne)
    lignes.append("@enduml")
    return "\n".join(lignes)


# ---------------------------------------------------------------------------------------------------------------------
# PlantUML -> modèle
# ---------------------------------------------------------------------------------------------------------------------
_IGNORER = re.compile(r"^(@startuml.*|@enduml|skinparam\b.*|title\b.*|hide\b.*|show\b.*|left to right direction|top to bottom direction|"
                      r"scale\b.*|set\s+namespaceSeparator\b.*|'.*|!pragma\b.*)$", re.I)
_REF = r'(?:"[^"]+"|\([^)]+\)|:[^:]+:|[A-Za-z_][\w.]*)'
_ARROW = r"(?:<\|--|<\|\.\.|--\|>|\.\.\|>|\*--|--\*|o--|--o|\.\.>|<\.\.|-->|<--|--|\.\.)"
_RE_RELATION = re.compile(rf'^({_REF})\s*(?:"([^"]*)"\s*)?({_ARROW})\s*(?:"([^"]*)"\s*)?({_REF})\s*(?::\s*(.*))?$')
_RE_CLASSE = re.compile(r'^(abstract\s+class|abstract|class|interface|enum)\s+(?:"([^"]+)"\s+as\s+(\w+)|(\w+))\s*(\{)?\s*$', re.I)
_RE_MEMBRE = re.compile(r"^([+\-#~])?\s*(.*)$")
_RE_METHODE = re.compile(r"^([^()]+?)\s*\((.*)\)\s*(?::\s*(.+))?$")
_RE_ACTEUR = re.compile(r'^actor\s+(?:"([^"]+)"|(\w+))(?:\s+as\s+(\w+))?\s*$', re.I)
_RE_UC = re.compile(r'^usecase\s+(?:"([^"]+)"|\(([^)]+)\)|(\w+))(?:\s+as\s+(\w+))?\s*$|^\(([^)]+)\)\s+as\s+(\w+)\s*$', re.I)
_RE_BOUNDARY = re.compile(r'^(?:rectangle|package|frame)\s+(?:"([^"]+)"|(\w+))\s*\{\s*$', re.I)


def _ident(texte, defaut):
    s = re.sub(r"[^A-Za-z0-9_]", "", texte or "")
    return s or defaut


def depuis_plantuml(code, type_diagramme):
    """Convertit du PlantUML en modèle (dict). Lève ConversionImpossible si une ligne n'est pas prise en charge :
    on ne perd jamais d'information en silence (le diagramme reste alors modifiable en mode code)."""
    lignes = code.replace("\r", "").split("\n")
    est_classe = type_diagramme == "classe"
    elements, relations = [], []
    par_ref = {}          # nom ou alias -> id de l'élément
    compteur = {"e": 0, "r": 0}

    def nouvel_id(prefixe):
        compteur[prefixe] += 1
        return f"{prefixe}{compteur[prefixe]}"

    def ajouter(element):
        element.setdefault("attributs", []), element.setdefault("methodes", [])
        elements.append(element)
        par_ref[element["id"]] = element["id"]
        if element.get("nom"):
            par_ref.setdefault(element["nom"], element["id"])
        return element["id"]

    def resoudre(ref, ligne_no, creer=None):
        ref = ref.strip()
        if ref.startswith('"') and ref.endswith('"'):
            ref = ref[1:-1]
        elif ref.startswith("(") and ref.endswith(")"):
            ref, creer = ref[1:-1], "usecase"
        elif ref.startswith(":") and ref.endswith(":"):
            ref, creer = ref[1:-1], "actor"
        if ref in par_ref:
            return par_ref[ref]
        if est_classe:
            raise ConversionImpossible(f"« {ref} » n'est pas déclaré avant d'être utilisé", ligne_no)
        if creer is None:
            raise ConversionImpossible(f"« {ref} » n'est pas déclaré avant d'être utilisé", ligne_no)
        base = _ident(ref, "X")
        ident = base if base not in par_ref else nouvel_id("e")
        return ajouter({"id": ident, "kind": creer, "nom": ref})

    i, courant, parent_boundary = 0, None, None
    while i < len(lignes):
        brut = lignes[i]
        ligne = brut.strip()
        no = i + 1
        i += 1
        if not ligne or _IGNORER.match(ligne):
            continue
        if courant is not None:                            # corps d'une classe / enum
            if ligne == "}":
                courant = None
                continue
            if courant["kind"] == "enum":
                if not re.match(r"^\w+$", ligne):
                    raise ConversionImpossible(f"valeur d'énumération non reconnue : « {ligne} »", no)
                courant.setdefault("valeurs", []).append(ligne)
                continue
            mm = _RE_MEMBRE.match(ligne)
            vis, reste = (mm.group(1) or "+"), mm.group(2).strip()
            if reste.startswith("{") or "{" in reste and "}" in reste:
                raise ConversionImpossible(f"modificateur non pris en charge : « {ligne} »", no)
            meth = _RE_METHODE.match(reste)
            if meth:
                courant["methodes"].append({"v": vis, "nom": meth.group(1).strip(), "params": meth.group(2).strip(), "retour": (meth.group(3) or "").strip()})
            else:
                nom, _, typ = reste.partition(":")
                courant["attributs"].append({"v": vis, "nom": nom.strip(), "type": typ.strip()})
            continue

        if est_classe:
            m = _RE_CLASSE.match(ligne)
            if m:
                mot = re.sub(r"\s+", " ", m.group(1).lower())
                kind = {"class": "class", "interface": "interface", "enum": "enum", "abstract": "abstract", "abstract class": "abstract"}[mot]
                nom, ident = (m.group(2), m.group(3)) if m.group(2) else (m.group(4), m.group(4))
                el = {"id": ident, "kind": kind, "nom": nom}
                if ident in par_ref:
                    raise ConversionImpossible(f"« {nom} » est déclaré deux fois", no)
                ajouter(el)
                if m.group(5):
                    courant = el
                continue
            n = re.match(r'^note\s+"([^"]*)"\s+as\s+(\w+)\s*$', ligne, re.I)
            if n:
                ajouter({"id": n.group(2), "kind": "note", "texte": n.group(1)})
                continue
            n = re.match(r"^note\s+as\s+(\w+)\s*$", ligne, re.I)
            if n:
                texte = []
                while i < len(lignes) and lignes[i].strip().lower() != "end note":
                    texte.append(lignes[i].strip())
                    i += 1
                i += 1
                ajouter({"id": n.group(1), "kind": "note", "texte": "\n".join(texte)})
                continue
            n = re.match(r"^note\s+(left|right|top|bottom)\s+of\s+(\w+)\s*:\s*(.*)$", ligne, re.I)
            if n:
                cible = resoudre(n.group(2), no)
                nid = ajouter({"id": nouvel_id("e"), "kind": "note", "texte": n.group(3)})
                relations.append({"id": nouvel_id("r"), "de": nid, "vers": cible, "type": "note"})
                continue
        else:
            m = _RE_ACTEUR.match(ligne)
            if m:
                nom = m.group(1) or m.group(2)
                ident = m.group(3) or (_ident(nom, "A") if _ident(nom, "A") not in par_ref else nouvel_id("e"))
                ajouter({"id": ident, "kind": "actor", "nom": nom})
                par_ref[nom] = ident
                continue
            m = _RE_UC.match(ligne)
            if m:
                nom = m.group(1) or m.group(2) or m.group(3) or m.group(5)
                ident = m.group(4) or m.group(6) or (_ident(nom, "UC") if _ident(nom, "UC") not in par_ref else nouvel_id("e"))
                el = {"id": ident, "kind": "usecase", "nom": nom}
                if parent_boundary:
                    el["parent"] = parent_boundary
                ajouter(el)
                par_ref[nom] = ident
                continue
            m = _RE_BOUNDARY.match(ligne)
            if m:
                nom = m.group(1) or m.group(2)
                ident = nouvel_id("e")
                ajouter({"id": ident, "kind": "boundary", "nom": nom})
                parent_boundary = ident
                continue
            if ligne == "}" and parent_boundary:
                parent_boundary = None
                continue
            n = re.match(r'^note\s+"([^"]*)"\s+as\s+(\w+)\s*$', ligne, re.I)
            if n:
                ajouter({"id": n.group(2), "kind": "note", "texte": n.group(1)})
                continue

        m = _RE_RELATION.match(ligne)
        if m:
            ref_a, mult_a, fleche, mult_b, ref_b, label = m.groups()
            a, b = resoudre(ref_a, no, creer="actor"), resoudre(ref_b, no, creer="usecase")
            type_rel, oriente = "association", False
            if fleche in ("--|>", "<|--"):
                type_rel = "heritage"
            elif fleche in ("..|>", "<|.."):
                type_rel = "realisation"
            elif fleche in ("*--", "--*"):
                type_rel = "composition"
            elif fleche in ("o--", "--o"):
                type_rel = "agregation"
            elif fleche in ("..>", "<.."):
                type_rel = "dependance"
            elif fleche in ("-->", "<--"):
                oriente = True
            elif fleche == "..":
                type_rel = "note"
            # flèches « inversées » : on remet la relation dans le sens du modèle (fille -> mère, tout -> partie, source -> cible)
            if fleche in ("<|--", "<|..", "--*", "--o", "<..", "<--"):
                a, b, mult_a, mult_b = b, a, mult_b, mult_a
            label = (label or "").strip()
            if not est_classe and type_rel == "dependance":
                m_stereo = re.match(r"^<<\s*(include|extend)\s*>>$", label, re.I)
                if not m_stereo:
                    raise ConversionImpossible("une dépendance entre cas d'utilisation doit être « include » ou « extend »", no)
                type_rel, label = m_stereo.group(1).lower(), ""
            elif not est_classe and type_rel in ("composition", "agregation", "realisation"):
                raise ConversionImpossible(f"relation non prise en charge dans un diagramme de cas d'utilisation : « {ligne} »", no)
            if type_rel == "note":
                label, mult_a, mult_b = "", "", ""
            relations.append({"id": nouvel_id("r"), "de": a, "vers": b, "type": type_rel, "label": label,
                              "mult_de": mult_a or "", "mult_vers": mult_b or "", "oriente": oriente})
            continue
        raise ConversionImpossible(f"ligne non prise en charge par l'éditeur visuel : « {ligne[:80]} »", no)

    if courant is not None:
        raise ConversionImpossible("accolade « } » manquante", len(lignes))
    return valider({"version": 1, "type": type_diagramme, "elements": elements, "relations": relations}).model_dump(exclude_none=True)


# ---------------------------------------------------------------------------------------------------------------------
# Modèle IA (ai.schemas) -> modèle visuel
# ---------------------------------------------------------------------------------------------------------------------
def classes_depuis_ia(dc):
    """`DiagrammeClasses` (sortie du LLM) -> modèle visuel."""
    from .schemas import identifiant
    from .rendu import _camel, _membre as _m

    elements, ids = [], {}
    for i, c in enumerate(dc.classes, 1):
        ident = identifiant(c.nom)
        ids[c.nom] = ident
        elements.append({
            "id": ident, "kind": "class", "nom": ident,
            "attributs": [{"v": a.visibilite, "nom": _camel(a.nom, "attr"), "type": _m(a.type) or "String"} for a in c.attributs],
            "methodes": [{"v": mt.visibilite, "nom": _camel(mt.nom, "methode"), "params": _m(mt.parametres), "retour": _m(mt.retour)} for mt in c.methodes]})
    relations = []
    for i, r in enumerate(dc.relations, 1):
        if r.de in ids and r.vers in ids:
            relations.append({"id": f"r{i}", "de": ids[r.de], "vers": ids[r.vers], "type": r.type, "label": r.label,
                              "mult_de": r.multiplicite_de if r.type != "heritage" else "",
                              "mult_vers": r.multiplicite_vers if r.type != "heritage" else ""})
    return valider({"version": 1, "type": "classe", "elements": elements, "relations": relations}).model_dump(exclude_none=True)


def usecase_depuis_ia(uc, titre_systeme, ids_besoins=None):
    """`ids_besoins` : {id IA du besoin (« BF1 ») : pk en base} -> chaque cas garde la liste des besoins qu'il couvre."""
    ids_besoins = ids_besoins or {}
    acteurs = list(dict.fromkeys([*uc.acteurs, *(a for c in uc.cas for a in c.acteurs)]))
    elements = [{"id": f"A{i}", "kind": "actor", "nom": a} for i, a in enumerate(acteurs, 1)]
    ids_acteurs = {a: f"A{i}" for i, a in enumerate(acteurs, 1)}
    elements.append({"id": "SYS", "kind": "boundary", "nom": titre_systeme})
    elements += [{"id": c.id, "kind": "usecase", "nom": c.nom, "parent": "SYS",
                  "besoins": list(dict.fromkeys(ids_besoins[b] for b in c.besoins if b in ids_besoins))} for c in uc.cas]
    relations, n = [], 0
    for c in uc.cas:
        for a in c.acteurs:
            n += 1
            relations.append({"id": f"r{n}", "de": ids_acteurs[a], "vers": c.id, "type": "association"})
    ids = {c.id for c in uc.cas}
    for r in uc.relations:
        if r.de in ids and r.vers in ids and r.de != r.vers:
            n += 1
            relations.append({"id": f"r{n}", "de": r.de, "vers": r.vers, "type": r.type})
    return valider({"version": 1, "type": "usecase", "elements": elements, "relations": relations}).model_dump(exclude_none=True)


def convertir_code(code, type_diagramme):
    """Tentative de conversion pour l'éditeur : renvoie (modele ou None, message d'erreur ou '')."""
    try:
        return depuis_plantuml(code, type_diagramme), ""
    except ConversionImpossible as e:
        return None, (f"ligne {e.ligne} : " if e.ligne else "") + e.message
    except ModeleInvalide as e:
        return None, str(e)


def fusionner_positions(nouveau, ancien):
    """Reporte les positions ET les liens avec les besoins d'un ancien modèle sur un nouveau (après une modification par
    l'IA ou par le code), en reconnaissant les éléments par (type, nom), à défaut par identifiant. Les éléments inconnus
    gardent x/y absents (mise en page automatique) et n'ont aucun lien."""
    if not ancien:
        return nouveau
    anciens = {(e["kind"], e.get("nom") or e.get("texte", "")): e for e in ancien.get("elements", [])}
    par_id = {e["id"]: e for e in ancien.get("elements", [])}
    for e in nouveau.get("elements", []):
        a = anciens.get((e["kind"], e.get("nom") or e.get("texte", "")))
        if a:
            for cle in ("x", "y", "w", "h"):
                if a.get(cle) is not None:
                    e[cle] = a[cle]
        if e["kind"] == "usecase" and not e.get("besoins"):
            source = a or (par_id.get(e["id"]) if par_id.get(e["id"], {}).get("kind") == "usecase" else None)
            if source and source.get("besoins"):
                e["besoins"] = list(source["besoins"])
    return nouveau


def liens_du_modele(modele):
    """[(id de l'élément, nom, pk du besoin), …] pour les cas d'utilisation d'un modèle."""
    if not modele:
        return []
    return [(e["id"], e.get("nom", ""), pk) for e in modele.get("elements", []) if e.get("kind") == "usecase" for pk in e.get("besoins", [])]


def retirer_besoins(modele, pks):
    """Retire les besoins `pks` de tous les cas d'un modèle (besoin supprimé). Renvoie True si le modèle a changé."""
    pks, change = set(pks), False
    for e in (modele or {}).get("elements", []):
        if e.get("besoins") and pks & set(e["besoins"]):
            e["besoins"] = [b for b in e["besoins"] if b not in pks]
            change = True
    return change


# ---------------------------------------------------------------------------------------------------- comparaison
def _cle_element(e):
    return (e.get("nom") or e.get("texte") or "").strip().lower()


def _signature_membres(e):
    return {
        "attribut": {f"{a.get('v', '+')} {a.get('nom', '')} : {a.get('type', '')}" for a in e.get("attributs", [])},
        "méthode": {f"{m.get('v', '+')} {m.get('nom', '')}({m.get('params', '')}) : {m.get('retour', '')}" for m in e.get("methodes", [])},
        "valeur": set(e.get("valeurs", [])),
    }


def _detail_modification(a, b):
    """Liste lisible (courte) de ce qui diffère entre deux versions d'un même élément."""
    details = []
    if a.get("kind") != b.get("kind"):
        details.append(f"type : {a.get('kind')} → {b.get('kind')}")
    sa, sb = _signature_membres(a), _signature_membres(b)
    for genre in ("attribut", "méthode", "valeur"):
        for x in sorted(sb[genre] - sa[genre]):
            details.append(f"+ {genre} {x.strip()}")
        for x in sorted(sa[genre] - sb[genre]):
            details.append(f"− {genre} {x.strip()}")
    ba, bb = set(a.get("besoins", [])), set(b.get("besoins", []))
    if bb - ba:
        details.append(f"+ {len(bb - ba)} lien(s) vers des besoins")
    if ba - bb:
        details.append(f"− {len(ba - bb)} lien(s) vers des besoins")
    if a.get("kind") == "note" and a.get("texte") != b.get("texte"):
        details.append("texte modifié")
    return details


def comparer(ancien, nouveau):
    """Compare deux modèles (dicts) et résume les différences : éléments et relations ajoutés / modifiés / supprimés.
    Les éléments sont reconnus par leur nom (les identifiants changent quand le code repasse par PlantUML)."""
    ancien = ancien or {"elements": [], "relations": []}
    anc = {_cle_element(e): e for e in ancien.get("elements", [])}
    nou = {_cle_element(e): e for e in nouveau.get("elements", [])}
    nom_anc = {e["id"]: (e.get("nom") or e.get("texte") or "") for e in ancien.get("elements", [])}
    nom_nou = {e["id"]: (e.get("nom") or e.get("texte") or "") for e in nouveau.get("elements", [])}

    def court(e):
        return {"nom": e.get("nom") or e.get("texte") or "", "kind": e["kind"]}

    ajoutes = [court(e) for k, e in nou.items() if k not in anc]
    supprimes = [court(e) for k, e in anc.items() if k not in nou]
    modifies = []
    for k, e in nou.items():
        if k in anc:
            details = _detail_modification(anc[k], e)
            if details:
                modifies.append({**court(e), "details": details[:8], "plus": max(0, len(details) - 8)})

    def rel(r, noms):
        return {"de": noms.get(r["de"], "?"), "vers": noms.get(r["vers"], "?"), "type": r["type"], "label": r.get("label", ""),
                "mult_de": r.get("mult_de", ""), "mult_vers": r.get("mult_vers", "")}

    ra = {(r["de"].lower(), r["vers"].lower()): r for r in (rel(x, nom_anc) for x in ancien.get("relations", []))}
    rn = {(r["de"].lower(), r["vers"].lower()): r for r in (rel(x, nom_nou) for x in nouveau.get("relations", []))}
    r_ajoutees = [r for k, r in rn.items() if k not in ra]
    r_supprimees = [r for k, r in ra.items() if k not in rn]
    r_modifiees = [{**r, "avant": {c: ra[k][c] for c in ("type", "label", "mult_de", "mult_vers")}}
                   for k, r in rn.items() if k in ra and any(ra[k][c] != r[c] for c in ("type", "label", "mult_de", "mult_vers"))]
    resume = {"elements": {"ajoutes": ajoutes, "modifies": modifies, "supprimes": supprimes},
              "relations": {"ajoutees": r_ajoutees, "modifiees": r_modifiees, "supprimees": r_supprimees}}
    resume["total"] = sum(len(v) for g in ("elements", "relations") for v in resume[g].values())
    return resume
