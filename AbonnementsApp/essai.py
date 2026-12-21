"""Essai gratuit et offre Pro.

- Sans abonnement payé, un client peut créer settings.ESSAI_PROJETS projets (5 par défaut).
- L'offre Pro (plan PLAN_PRO_NOM, 60 DT / 30 jours) débloque les projets illimités.
  Le plan est créé automatiquement la première fois qu'un client clique sur « Passer à Pro »
  (un administrateur peut ensuite le modifier dans « Plans »).
- Les administrateurs ne sont pas limités.
"""
from decimal import Decimal

from django.conf import settings

from .models import SubscriptionPlan, abonnement_en_cours

PLAN_PRO_NOM = "SmartProjects Pro"
PLAN_PRO_PRIX = Decimal("60.00")
PLAN_PRO_JOURS = 30
PLAN_PRO_DESCRIPTION = ("Projets illimités\nBesoins, diagrammes UML et estimation par l'IA\n"
                        "Gestion Scrum\nExports PDF et CSV\nSans engagement, résiliable à tout moment")


def limite_essai():
    return getattr(settings, "ESSAI_PROJETS", 5)


def plan_pro():
    """Plan Pro proposé aux clients, s'il existe et qu'il est actif."""
    return SubscriptionPlan.objects.filter(name=PLAN_PRO_NOM, is_active=True).first()


def plan_pro_ou_creer():
    """Plan Pro (créé à 60 DT / 30 jours s'il n'existe pas encore)."""
    plan, _ = SubscriptionPlan.objects.get_or_create(
        name=PLAN_PRO_NOM,
        defaults={"price": PLAN_PRO_PRIX, "duration_days": PLAN_PRO_JOURS, "description": PLAN_PRO_DESCRIPTION, "is_active": True},
    )
    return plan


def prix_pro():
    plan = plan_pro()
    return plan.price if plan else PLAN_PRO_PRIX


def est_pro(user):
    """Vrai si l'utilisateur a un abonnement actif et payé (quel que soit le plan)."""
    abonnement = abonnement_en_cours(user)
    return bool(abonnement and abonnement.payment_status == "PAID")


def est_illimite(user):
    return user.is_superuser or getattr(user, "role", "") == "ADMIN" or est_pro(user)


def etat_essai(user):
    """Ce qu'affichent le menu latéral, le tableau de bord et la page des plans."""
    from Projet_App.models import Projet   # import local : évite une dépendance circulaire entre les apps

    limite = limite_essai()
    utilises = Projet.objects.filter(proprietaire=user).count()
    illimite = est_illimite(user)
    return {
        "limite": limite,
        "utilises": utilises,
        "restants": max(0, limite - utilises),
        "pro": illimite,
        "atteinte": not illimite and utilises >= limite,
        "pourcentage": min(100, round(100 * utilises / limite)) if limite else 100,
        "prix_pro": prix_pro(),
        "plan_pro_existe": plan_pro() is not None,
    }
