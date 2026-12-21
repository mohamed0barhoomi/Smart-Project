"""
Outils communs aux listes (utilisateurs, plans, abonnements, paiements) :
tri par colonne et lecture sûre des filtres envoyés dans l'URL (?q=...&tri=...).
"""
from datetime import date
from decimal import Decimal, InvalidOperation


def trier(request, queryset, colonnes, defaut):
    """Trie la liste selon ?tri=cle (croissant) ou ?tri=-cle (décroissant).

    colonnes : {"cle_dans_l_url": "champ_django"} ; seules ces colonnes sont acceptées
    (on n'utilise jamais directement ce que l'utilisateur tape dans l'URL).
    Renvoie (queryset trié, tri appliqué).
    """
    tri = request.GET.get("tri") or defaut
    cle = tri.lstrip("-")
    if cle not in colonnes:
        tri, cle = defaut, defaut.lstrip("-")
    sens = "-" if tri.startswith("-") else ""
    return queryset.order_by(sens + colonnes[cle], "-pk"), tri


def options_tri(*criteres):
    """Choix de la liste déroulante « Trier par » : chaque critère en ordre croissant puis décroissant.

    criteres : (cle, libellé, texte croissant, texte décroissant), avec les mêmes clés que dans trier().
    """
    options = []
    for cle, libelle, croissant, decroissant in criteres:
        options += [(cle, f"{libelle} : {croissant}"), (f"-{cle}", f"{libelle} : {decroissant}")]
    return options


def lire_date(request, nom):
    """Date au format AAAA-MM-JJ (champ <input type="date">), ou None si vide ou invalide."""
    try:
        return date.fromisoformat(request.GET.get(nom, ""))
    except ValueError:
        return None


def lire_decimal(request, nom):
    """Nombre positif (montant, prix), ou None si vide ou invalide."""
    valeur = request.GET.get(nom, "").strip().replace(",", ".")
    try:
        nombre = Decimal(valeur)
    except InvalidOperation:
        return None
    return nombre if nombre >= 0 else None


def lire_choix(request, nom, choix):
    """Valeur de ?nom=... seulement si elle fait partie des choix autorisés, sinon ''."""
    valeur = request.GET.get(nom, "")
    return valeur if valeur in dict(choix) else ""


def veut_pdf(request):
    return request.GET.get("export") == "pdf"
