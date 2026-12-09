import re

from django import template
from django.utils.html import conditional_escape, escape
from django.utils.safestring import mark_safe

register = template.Library()


@register.simple_tag(takes_context=True)
def url_params(context, **remplacements):
    """Reconstruit la query string courante en remplaçant/supprimant certains paramètres.
    Exemple : {% url_params page=2 %}  ou  {% url_params type='' page='' %} pour retirer des filtres."""
    params = context["request"].GET.copy()
    for cle, valeur in remplacements.items():
        if valeur in ("", None):
            params.pop(cle, None)
        else:
            params[cle] = valeur
    texte = params.urlencode()
    return f"?{texte}" if texte else "?"


_ENTITE = re.compile(r"(&[#\w]+;)")


@register.filter
def surligner(texte, termes):
    """Entoure d'une balise <mark> les mots recherchés (insensible à la casse). Le texte est échappé : aucun risque XSS."""
    html = str(conditional_escape(texte if texte is not None else ""))
    mots = sorted({m for m in str(termes or "").split() if m}, key=len, reverse=True)
    if not mots:
        return mark_safe(html)
    motif = re.compile("|".join(re.escape(str(escape(m))) for m in mots), re.IGNORECASE)
    morceaux = _ENTITE.split(html)          # on ne touche jamais à une entité (&amp; …)
    for i in range(0, len(morceaux), 2):
        morceaux[i] = motif.sub(lambda m: f"<mark>{m.group(0)}</mark>", morceaux[i])
    return mark_safe("".join(morceaux))


@register.simple_tag(takes_context=True)
def lien_tri(context, cle, libelle):
    """En-tête de colonne triable : un clic trie en croissant, un second en décroissant (lien [data-frag] de la recherche instantanée)."""
    from django.utils.html import format_html
    request = context["request"]
    courant = request.GET.get("tri", "")
    suivant = f"-{cle}" if courant == cle else cle
    params = request.GET.copy()
    params["tri"] = suivant
    params.pop("page", None)
    fleche = "↑" if courant == cle else ("↓" if courant == f"-{cle}" else "↕")
    etat = "croissant" if courant == cle else ("décroissant" if courant == f"-{cle}" else "non trié")
    return format_html(
        '<a href="?{}" class="th-tri{}" data-frag title="Trier par {}" aria-label="Trier par {} (actuellement {})">{}<span class="th-tri-fleche" aria-hidden="true">{}</span></a>',
        params.urlencode(), " actif" if courant in (cle, f"-{cle}") else "", libelle.lower(), libelle.lower(), etat, libelle, fleche)
