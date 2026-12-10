"""Briques d'affichage du module Estimation : montants en TND, nombres à la française, icônes complémentaires.

Les icônes ci-dessous viennent de Lucide (https://lucide.dev, licence ISC, comme static/vendor/lucide) ; elles complètent
le jeu de Projet_App/templatetags/_lucide.py sans le modifier. Les autres noms sont délégués à {% icone %}.
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from Projet_App.templatetags.ui import icone

register = template.Library()

_ICONES = {
    "calculator": '<rect width="16" height="20" x="4" y="2" rx="2"/><line x1="8" x2="16" y1="6" y2="6"/><line x1="16" x2="16" y1="14" y2="18"/>'
                  '<path d="M16 10h.01"/><path d="M12 10h.01"/><path d="M8 10h.01"/><path d="M12 14h.01"/><path d="M8 14h.01"/>'
                  '<path d="M12 18h.01"/><path d="M8 18h.01"/>',
    "circle-help": '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
    "calendar": '<path d="M8 2v4"/><path d="M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M3 10h18"/>',
    "coins": '<circle cx="12" cy="12" r="10"/><path d="M16 8h-6a2 2 0 1 0 0 4h4a2 2 0 1 1 0 4H8"/><path d="M12 18V6"/>',
    "share-2": '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/>'
               '<line x1="8.59" x2="15.42" y1="13.51" y2="17.49"/><line x1="15.41" x2="8.59" y1="6.51" y2="10.49"/>',
    "send": '<path d="M14.536 21.686a.5.5 0 0 0 .937-.024l6.5-19a.496.496 0 0 0-.635-.635l-19 6.5a.5.5 0 0 0-.024.937l7.93 3.18a2 2 0 0 1 '
            '1.112 1.11z"/><path d="m21.854 2.147-10.94 10.939"/>',
    "inbox": '<polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 '
             '2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
}


@register.simple_tag
def icone_e(nom, taille=18, classe=""):
    """{% icone_e "calculator" %} : icône du module Estimation, sinon icône commune ({% icone %})."""
    chemin = _ICONES.get(nom)
    if chemin is None:
        return icone(nom, taille, classe)
    return format_html(
        '<svg class="icone {}" width="{}" height="{}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">{}</svg>',
        classe, taille, taille, mark_safe(chemin))


def formater_nombre(valeur, decimales=2):
    """1234567.891 -> « 1 234 567,89 » (espace insécable fine pour les milliers, virgule décimale)."""
    try:
        d = Decimal(str(valeur)).quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        return ""
    signe = "-" if d < 0 else ""
    entier, _, frac = f"{abs(d):f}".partition(".")
    groupes = []
    while len(entier) > 3:
        groupes.insert(0, entier[-3:])
        entier = entier[:-3]
    groupes.insert(0, entier)
    texte = " ".join(groupes)
    return f"{signe}{texte},{frac}" if decimales else f"{signe}{texte}"


@register.filter
def nombre(valeur, decimales=2):
    """{{ x|nombre }} -> 1 234,56 ; {{ x|nombre:0 }} -> 1 235."""
    return formater_nombre(valeur, int(decimales))


@register.filter
def tnd(valeur, decimales=3):
    """{{ montant|tnd }} -> « 25 681,261 TND » (3 décimales = millimes) ; {{ montant|tnd:0 }} -> « 25 681 TND »."""
    texte = formater_nombre(valeur, int(decimales))
    return f"{texte} TND" if texte else ""


@register.filter
def cle(dictionnaire, nom):
    """{{ d|cle:"must" }} : accès à une clé de dictionnaire dans un template."""
    try:
        return dictionnaire.get(nom)
    except AttributeError:
        return None
