"""Messages de correction renvoyés au LLM quand sa sortie est refusée."""


def schema_invalide(erreurs):
    return ("Ta réponse ne respecte pas le schéma JSON attendu. Erreurs :\n" + erreurs +
            "\nRenvoie le JSON COMPLET corrigé (même format, uniquement du JSON).")


def plantuml_invalide(erreurs, plantuml):
    return ("Le code PlantUML généré à partir de ton JSON est invalide :\n" + erreurs +
            "\n\nCode généré :\n" + plantuml +
            "\n\nCorrige ton JSON (noms, types, relations) pour supprimer ces erreurs et renvoie le JSON COMPLET des deux diagrammes.")


def incoherences(liste):
    return ("Le contrôle de cohérence a trouvé des problèmes :\n- " + "\n- ".join(liste) +
            "\n\nCorrige-les sans rien inventer hors périmètre et renvoie le JSON COMPLET des deux diagrammes.")
