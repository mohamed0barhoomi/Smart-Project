"""Conversion du modèle validé (ai.schemas) en code PlantUML.

Le LLM ne produit jamais de PlantUML brut : il décrit les diagrammes en JSON validé, et ce module
produit un PlantUML syntaxiquement propre (noms nettoyés, guillemets échappés). C'est plus fiable,
et cela permet des contrôles de cohérence sur des données structurées.
"""
from .schemas import identifiant

FLECHES = {"heritage": "--|>", "composition": "*--", "agregation": "o--", "association": "--"}


def _txt(valeur):
    """Texte libre sûr pour PlantUML : pas de guillemets ni de retours à la ligne."""
    return " ".join(str(valeur).replace('"', "'").split())


def _membre(valeur):
    """Nom d'attribut/méthode/type : on retire ce qui casse la syntaxe, on garde < > [ ] , pour List<Type>."""
    return "".join(c for c in _txt(valeur) if c not in '{}"\\|;')


def _camel(nom, defaut):
    """« date de debut » -> dateDeDebut (identifiant de membre sûr)."""
    ident = identifiant(nom, defaut)
    return ident[:1].lower() + ident[1:]


def usecase_vers_plantuml(uc, titre_systeme):
    lignes = ["@startuml", "left to right direction", "skinparam packageStyle rectangle"]
    acteurs = list(dict.fromkeys([*uc.acteurs, *(a for c in uc.cas for a in c.acteurs)]))
    for a in acteurs:
        lignes.append(f'actor "{_txt(a)}"')
    lignes.append(f'rectangle "{_txt(titre_systeme)}" {{')
    for c in uc.cas:
        lignes.append(f'  usecase "{_txt(c.nom)}" as {c.id}')
    lignes.append("}")
    ids = {c.id for c in uc.cas}
    for c in uc.cas:
        for a in c.acteurs:
            lignes.append(f'"{_txt(a)}" --> {c.id}')
    for r in uc.relations:
        if r.de in ids and r.vers in ids and r.de != r.vers:
            lignes.append(f"{r.de} ..> {r.vers} : <<{r.type}>>")
    lignes.append("@enduml")
    return "\n".join(lignes)


def classes_vers_plantuml(dc):
    lignes = ["@startuml", "skinparam classAttributeIconSize 0"]
    noms = {c.nom: identifiant(c.nom) for c in dc.classes}
    for c in dc.classes:
        lignes.append(f"class {noms[c.nom]} {{")
        for a in c.attributs:
            lignes.append(f"  {a.visibilite} {_camel(a.nom, 'attr')} : {_membre(a.type) or 'String'}")
        for m in c.methodes:
            nom = _camel(m.nom, "methode")
            retour = f" : {_membre(m.retour)}" if m.retour else ""
            lignes.append(f"  {m.visibilite} {nom}({_membre(m.parametres)}){retour}")
        lignes.append("}")
    for r in dc.relations:
        if r.de not in noms or r.vers not in noms:
            continue
        mult_de = f' "{_txt(r.multiplicite_de)}"' if r.multiplicite_de and r.type != "heritage" else ""
        mult_vers = f' "{_txt(r.multiplicite_vers)}"' if r.multiplicite_vers and r.type != "heritage" else ""
        ligne = f"{noms[r.de]}{mult_de} {FLECHES[r.type]}{mult_vers} {noms[r.vers]}"
        if r.label:
            ligne += f" : {_txt(r.label)}"
        lignes.append(ligne)
    lignes.append("@enduml")
    return "\n".join(lignes)
