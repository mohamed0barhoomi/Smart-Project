"""Briques d'interface réutilisables : icônes SVG (jeu minimal, style trait 1.8, couleur = texte courant)."""
from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from ._lucide import ICONES as _LUCIDE

register = template.Library()

_ICONES = {
    "home": '<path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v9.5h13V10"/><path d="M10 19.5v-5h4v5"/>',
    "dossier": '<path d="M3.5 6.5a1.5 1.5 0 0 1 1.5-1.5h4l2 2.5H19a1.5 1.5 0 0 1 1.5 1.5v9A1.5 1.5 0 0 1 19 19.5H5a1.5 1.5 0 0 1-1.5-1.5Z"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "recherche": '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2"/>',
    "chat": '<path d="M4 5.5h16v10H9.5L5 19.5v-4H4Z"/>',
    "liste": '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><path d="M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01"/>',
    "diagramme": '<rect x="3.5" y="4" width="7" height="6" rx="1"/><rect x="13.5" y="14" width="7" height="6" rx="1"/><path d="M7 10v4.5h6.5"/>',
    "apercu": '<rect x="3.5" y="4" width="17" height="16" rx="1.5"/><path d="M3.5 9h17M9 9v11"/>',
    "soleil": '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4"/>',
    "lune": '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5Z"/>',
    "menu": '<path d="M4 6.5h16M4 12h16M4 17.5h16"/>',
    "replier": '<path d="m14 7-5 5 5 5"/>',
    "deplier": '<path d="m10 7 5 5-5 5"/>',
    "fermer": '<path d="m6 6 12 12M18 6 6 18"/>',
    "corbeille": '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l.8 12.5h9.4L17.5 7M10 11v5.5M14 11v5.5"/>',
    "crayon": '<path d="m4 20 1-4L16.5 4.5a2 2 0 0 1 2.8 0l.2.2a2 2 0 0 1 0 2.8L8 19Z"/><path d="m14.5 6.5 3 3"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "alerte": '<path d="M12 4 2.8 19.5h18.4Z"/><path d="M12 10v4.5M12 17.2h.01"/>',
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',
    "tableau": '<rect x="3.5" y="5" width="17" height="14" rx="1.5"/><path d="M3.5 10h17M3.5 14.5h17M10 5v14"/>',
    "cartes": '<rect x="4" y="4.5" width="7" height="7" rx="1.2"/><rect x="13" y="4.5" width="7" height="7" rx="1.2"/><rect x="4" y="13.5" width="7" height="6" rx="1.2"/><rect x="13" y="13.5" width="7" height="6" rx="1.2"/>',
    "actualiser": '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.5 4.5v4h-4"/>',
    "utilisateur": '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5"/>',
    "etincelle": '<path d="M12 3.5 13.8 9l5.7 1.8-5.7 1.8L12 18l-1.8-5.4L4.5 10.8 10.2 9Z"/>',
    "sortie": '<path d="M14 4.5h4.5a1.5 1.5 0 0 1 1.5 1.5v12a1.5 1.5 0 0 1-1.5 1.5H14M10 8l-4 4 4 4M6 12h10"/>',
}


# Anciens noms français -> noms Lucide (un seul jeu d'icônes cohérent dans toute l'interface)
_ALIAS = {
    "home": "house", "dossier": "folder", "recherche": "search", "chat": "message-square", "liste": "list-checks",
    "diagramme": "workflow", "apercu": "layout-dashboard", "soleil": "sun", "lune": "moon", "replier": "panel-left-close",
    "deplier": "panel-left-open", "fermer": "x", "corbeille": "trash-2", "crayon": "pencil", "alerte": "triangle-alert",
    "tableau": "table-2", "cartes": "layout-grid", "actualiser": "refresh-cw", "utilisateur": "user",
    "etincelle": "sparkles", "sortie": "log-out", "plus-menu": "ellipsis",
}


@register.simple_tag
def icone(nom, taille=18, classe=""):
    """{% icone "home" %} -> <svg> Lucide décoratif (aria-hidden). Le libellé doit être porté par le texte ou l'aria-label du bouton.
    Accepte les noms Lucide (« ellipsis », « chevron-down »...) et les anciens noms français."""
    nom = _ALIAS.get(nom, nom)
    chemin = _LUCIDE.get(nom) or _ICONES.get(nom, "")
    return format_html(
        '<svg class="icone {}" width="{}" height="{}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">{}</svg>',
        classe, taille, taille, mark_safe(chemin))


@register.filter
def pourcentage(valeur, total):
    """{{ n|pourcentage:total }} -> largeur de barre en % (0 si total = 0)."""
    try:
        return round(100 * float(valeur) / float(total)) if float(total) else 0
    except (TypeError, ValueError):
        return 0


@register.simple_tag(takes_context=True)
def palette_commandes(context):
    """Commandes de la palette (Ctrl+K) : navigation et actions rapides ; celles du projet courant s'ajoutent si on est dans un projet."""
    from django.urls import reverse
    cmds = [
        {"groupe": "Navigation", "titre": "Tableau de bord", "url": reverse("dashboard"), "icone": "house", "mots": "accueil stats"},
        {"groupe": "Navigation", "titre": "Mes projets", "url": reverse("projet_list"), "icone": "folder", "mots": "liste"},
        {"groupe": "Navigation", "titre": "Recherche globale", "url": reverse("recherche"), "icone": "search", "mots": "chercher filtres"},
        {"groupe": "Actions", "titre": "Nouveau projet", "url": reverse("projet_create"), "icone": "plus", "action": "tiroir", "mots": "creer ajouter"},
        {"groupe": "Actions", "titre": "Basculer le thème clair / sombre", "icone": "moon", "action": "theme", "mots": "sombre dark clair"},
    ]
    projet = context.get("projet")
    if projet is not None and getattr(projet, "pk", None):
        pk, nom = projet.pk, projet.nom
        g = f"Projet · {nom}"
        cmds[3:3] = [
            {"groupe": g, "titre": "Chat du projet", "url": reverse("chat", args=[pk]), "icone": "message-square"},
            {"groupe": g, "titre": "Générer avec l'IA", "url": reverse("chat", args=[pk]), "icone": "sparkles", "mots": "ia generer analyse besoins diagrammes"},
            {"groupe": g, "titre": "Besoins", "url": reverse("besoin_list", args=[pk]), "icone": "list-checks"},
            {"groupe": g, "titre": "Diagrammes", "url": reverse("diagramme_list", args=[pk]), "icone": "workflow"},
            {"groupe": g, "titre": "Nouveau besoin", "url": reverse("besoin_create", args=[pk]), "icone": "plus", "action": "tiroir", "mots": "creer ajouter bf bnf"},
            {"groupe": g, "titre": "Nouveau diagramme de classes", "url": reverse("diagramme_create", args=[pk]) + "?type=classe", "icone": "plus", "mots": "creer ajouter uml"},
            {"groupe": g, "titre": "Nouveau diagramme de cas d'utilisation", "url": reverse("diagramme_create", args=[pk]) + "?type=usecase", "icone": "plus", "mots": "creer ajouter uml"},
        ]
    return cmds


@register.filter
def il_y_a(valeur):
    """« il y a 2 heures » (unité la plus grande seulement) ; la date exacte s'affiche au survol."""
    from django.template.defaultfilters import date as date_fr
    from django.utils import timezone
    from django.utils.timesince import timesince
    if not valeur:
        return ""
    reste = timesince(valeur).replace("\xa0", " ").split(",")[0].strip()
    texte = "à l'instant" if reste.startswith("0 ") or valeur > timezone.now() else f"il y a {reste}"
    exact = date_fr(timezone.localtime(valeur), "l j F Y à H:i")
    return format_html('<time datetime="{}" title="{}">{}</time>', valeur.isoformat(), exact, texte)


@register.simple_tag
def etapes_projet(projet):
    """{% etapes_projet projet as etapes %} : les 5 étapes du projet (onglets en haut des pages du projet)."""
    from Projet_App.etapes import etapes_projet as calculer
    return calculer(projet)
