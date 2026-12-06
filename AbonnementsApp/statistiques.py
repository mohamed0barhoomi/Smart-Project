"""
Statistiques du tableau de bord administrateur :
revenus des 12 derniers mois, répartition des abonnements par plan, alertes à traiter.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import Count, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from .models import Paiement, UserSubscription, mettre_a_jour_expirations

MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def _douze_derniers_mois():
    """Liste des (année, mois) des 12 derniers mois, du plus ancien au mois en cours."""
    aujourd_hui = timezone.localdate()
    annee, mois = aujourd_hui.year, aujourd_hui.month
    liste = []
    for _ in range(12):
        liste.append((annee, mois))
        mois -= 1
        if mois == 0:
            annee, mois = annee - 1, 12
    return liste[::-1]


def revenus_par_mois():
    mois = _douze_derniers_mois()
    debut = date(mois[0][0], mois[0][1], 1)
    totaux = {
        (ligne["mois"].year, ligne["mois"].month): ligne["total"]
        for ligne in Paiement.objects.filter(status="PAID", date__date__gte=debut)
        .annotate(mois=TruncMonth("date")).values("mois").annotate(total=Sum("amount"))
    }
    valeurs = [totaux.get(m, Decimal("0")) for m in mois]
    actuel, precedent = valeurs[-1], valeurs[-2]
    if precedent:
        evolution = round(float((actuel - precedent) / precedent * 100))
    else:
        evolution = None   # pas de comparaison possible si le mois précédent est à 0
    return {
        "revenus_labels": [f"{MOIS[m - 1]} {str(a)[2:]}" for a, m in mois],
        "revenus_valeurs": [float(v) for v in valeurs],
        "revenus_total_annee": sum(valeurs),
        "revenus_evolution": evolution,
    }


def repartition_par_plan():
    mettre_a_jour_expirations()
    lignes = list(UserSubscription.objects.filter(status="ACTIVE", payment_status="PAID")
                  .values("plan__name").annotate(nb=Count("id")).order_by("-nb", "plan__name"))
    return {
        "plans_labels": [ligne["plan__name"] for ligne in lignes],
        "plans_valeurs": [ligne["nb"] for ligne in lignes],
        "plan_le_plus_vendu": lignes[0]["plan__name"] if lignes else None,
    }


def alertes_admin():
    """Ce que l'admin doit regarder, avec un lien vers la liste déjà filtrée."""
    mettre_a_jour_expirations()
    aujourd_hui = timezone.localdate()
    dans_7_jours = aujourd_hui + timedelta(days=7)
    User = get_user_model()
    alertes = [
        {"nombre": UserSubscription.objects.filter(status="ACTIVE", payment_status="PAID",
                                                   end_date__gte=aujourd_hui, end_date__lte=dans_7_jours).count(),
         "texte": "abonnement(s) expirent dans les 7 jours", "niveau": "warning",
         "url": "abonnement:abonnement_list",
         "params": f"statut=ACTIVE&paiement=PAID&fin_au={dans_7_jours.isoformat()}&tri=fin"},
        {"nombre": Paiement.objects.filter(status="FAILED").count(),
         "texte": "paiement(s) échoué(s)", "niveau": "danger",
         "url": "abonnement:paiement_list", "params": "statut=FAILED"},
        {"nombre": UserSubscription.objects.filter(status="ACTIVE", payment_status="PENDING").count(),
         "texte": "abonnement(s) en attente de paiement", "niveau": "warning",
         "url": "abonnement:abonnement_list", "params": "statut=ACTIVE&paiement=PENDING"},
        {"nombre": User.objects.filter(is_active=False).count(),
         "texte": "compte(s) désactivé(s)", "niveau": "muted",
         "url": "utilisateur:utilisateur_list", "params": "actif=0"},
    ]
    return [a for a in alertes if a["nombre"]]
