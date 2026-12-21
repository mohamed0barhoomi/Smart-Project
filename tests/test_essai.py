"""Essai gratuit (5 projets) et offre Pro (60 DT / mois)."""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from AbonnementsApp.essai import PLAN_PRO_NOM, etat_essai
from AbonnementsApp.models import SubscriptionPlan, UserSubscription
from Projet_App.models import Projet

FRAG = {"HTTP_X_FRAGMENT": "1"}


@override_settings(ESSAI_PROJETS=5)
class EssaiGratuitTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("eva", "eva@gmail.com", "MotDePasse!123", role="USER")
        self.client.force_login(self.user)

    def creer_projets(self, n):
        for i in range(n):
            Projet.objects.create(nom=f"Projet {i}", proprietaire=self.user)

    def test_creation_possible_sous_la_limite(self):
        self.creer_projets(4)
        r = self.client.post(reverse("projet_create"), {"nom": "Cinquième", "description": ""})
        self.assertEqual(Projet.objects.filter(proprietaire=self.user).count(), 5)
        self.assertEqual(r.status_code, 302)

    def test_limite_atteinte_redirige_vers_les_offres(self):
        self.creer_projets(5)
        r = self.client.post(reverse("projet_create"), {"nom": "Sixième", "description": ""})
        self.assertRedirects(r, reverse("abonnement:offres"))
        self.assertEqual(Projet.objects.filter(proprietaire=self.user).count(), 5)

    def test_limite_atteinte_dans_le_tiroir(self):
        self.creer_projets(5)
        r = self.client.get(reverse("projet_create"), **FRAG)
        self.assertContains(r, "Vous avez utilisé vos 5 projets gratuits")
        self.assertContains(r, reverse("abonnement:passer_pro"))

    def test_menu_affiche_le_compteur(self):
        self.creer_projets(3)
        r = self.client.get(reverse("dashboard"))
        self.assertContains(r, "Essai gratuit")
        self.assertContains(r, "3/5")

    def test_passer_pro_cree_le_plan_a_60_dt(self):
        r = self.client.get(reverse("abonnement:passer_pro"))
        plan = SubscriptionPlan.objects.get(name=PLAN_PRO_NOM)
        self.assertEqual(plan.price, 60)
        self.assertEqual(plan.duration_days, 30)
        self.assertRedirects(r, reverse("abonnement:souscrire", args=[plan.pk]))

    def test_abonnement_paye_debloque_les_projets(self):
        self.creer_projets(5)
        plan = SubscriptionPlan.objects.create(name=PLAN_PRO_NOM, price="60", duration_days=30)
        UserSubscription.objects.create(user=self.user, plan=plan, payment_status="PAID", end_date=date.today() + timedelta(30))
        self.assertFalse(etat_essai(self.user)["atteinte"])
        self.client.post(reverse("projet_create"), {"nom": "Sixième", "description": ""})
        self.assertEqual(Projet.objects.filter(proprietaire=self.user).count(), 6)

    def test_administrateur_sans_limite(self):
        admin = get_user_model().objects.create_user("adm", "adm@gmail.com", "MotDePasse!123", role="ADMIN")
        for i in range(6):
            Projet.objects.create(nom=f"A{i}", proprietaire=admin)
        self.assertFalse(etat_essai(admin)["atteinte"])


@override_settings(ESSAI_PROJETS=5)
class PageAccueilTests(TestCase):
    def test_tarifs_sur_la_page_d_accueil(self):
        r = self.client.get(reverse("utilisateur:accueil"))
        self.assertContains(r, "Essai gratuit")
        self.assertContains(r, "60 DT")
        self.assertContains(r, "5 projets gratuits")
        self.assertContains(r, 'id="tarifs"')
