"""Module Estimation : estimation AUTOMATIQUE par l'IA (simulée), préparation des données, empreinte, déclencheurs,
verrou, erreurs Groq, affichage, garde-fou UCP (formules Karner), réclamations (bouton Help)."""
import copy
from datetime import timedelta
from decimal import Decimal as D
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.shortcuts import resolve_url
from django.urls import reverse
from django.utils import timezone
from pydantic import ValidationError

from ai import modele_diagramme as md
from Besoin_App.models import Besoin
from Chat_App.groq_client import ErreurLLM
from Chat_App.models import Generation, Message
from Diagramme_App.models import Diagramme
from Estimation_App import calcul, donnees, ia, taches
from Estimation_App.models import Estimation, Reclamation
from Projet_App.models import Projet

REPONSE_IA = {
    "parametres": {"taux_journalier_tnd": 150, "taille_equipe": 2, "disponibilite_pct": 100, "jours_par_semaine": 5,
                   "marge_risque_pct": 20, "justification": "Taux moyen d'un développeur confirmé en Tunisie ; petite équipe."},
    "postes": [{"categorie": "Analyse et conception", "charge_jh": 20, "justification": "Besoins et diagrammes à affiner."},
               {"categorie": "Développement", "charge_jh": 50, "justification": "Commande, paiement et catalogue."},
               {"categorie": "Tests et recette", "charge_jh": 15, "justification": "Paiement à tester en profondeur."}],
    "niveau_risque": "élevé",
    "justification_risque": "Intégration d'une passerelle de paiement externe.",
    "resume": "Le projet Boutique permet aux clients de commander des articles et de les payer en ligne par une passerelle "
              "de paiement externe. Le périmètre couvre la commande, le paiement et la consultation du catalogue.",
    "hypotheses": ["L'équipe est disponible à plein temps."],
    "risques": [{"risque": "Intégration du paiement", "impact": "élevé", "mitigation": "Prototype dès la première semaine"}],
    "recommandations": ["Livrer d'abord les besoins Must."],
}

User = get_user_model()


class FauxLLM:
    """Simule Groq : renvoie les réponses dans l'ordre (la dernière est répétée) et compte les appels."""

    def __init__(self, *reponses):
        self.reponses, self.appels = list(reponses), 0

    def __call__(self, messages, format_json=False):
        self.appels += 1
        r = self.reponses[min(self.appels, len(self.reponses)) - 1]
        if isinstance(r, Exception):
            raise r
        return copy.deepcopy(r), "faux-modele"


def reponse(**modifs):
    r = copy.deepcopy(REPONSE_IA)
    r.update(modifs)
    return r


# ==========================================================================================================
# Garde-fou : formules Use Case Points (Karner) et adaptations
# ==========================================================================================================
def bf(pk, complexite, source="tracabilite", moscow="must"):
    return {"pk": pk, "type": "F", "titre": f"Besoin {pk}", "categorie": "", "code": f"BF-{pk:02d}", "moscow": moscow,
            "moscow_deduit": False, "transactions": 1, "cas": [], "complexite_proposee": complexite, "source_proposee": source}


def bnf(pk, categorie, moscow="should"):
    return {"pk": pk, "type": "NF", "titre": f"Exigence {pk}", "categorie": categorie, "code": f"BNF-{pk:02d}",
            "moscow": moscow, "moscow_deduit": False}


def analyse_exemple():
    return {
        "besoins": [bf(1, "simple"), bf(2, "simple"), bf(3, "simple"), bf(4, "moyen"), bf(5, "moyen"), bf(6, "complexe"),
                    bnf(10, "securite"), bnf(11, "securite"), bnf(12, "performance")],
        "acteurs": [{"nom": "Client", "poids": 3}, {"nom": "Admin", "poids": 3}, {"nom": "API Paiement", "poids": 1}],
        "nb_classes": 8, "nb_diagrammes_uc": 1, "nb_diagrammes_classes": 1, "avertissements": [],
    }


class FormulesKarnerTests(TestCase):
    def test_exemple_complet(self):
        r = calcul.calculer(analyse_exemple(), calcul.Parametres(taux_journalier=D("150"), taille_equipe=4, marge_risque=D("15")))
        self.assertEqual((r["uucw"], r["uaw"], r["tcf"], r["ecf"], r["ucp"]), (D("50.00"), D("7.00"), D("1.050"), D("0.995"), D("59.55")))
        self.assertEqual((r["charge_jh"], r["cout_total"], r["duree_semaines"]), (D("171.21"), D("25681.261"), D("8.56")))

    def test_reference_ucp(self):
        ref = calcul.reference_ucp(analyse_exemple())
        self.assertEqual(ref["charge_jh"], D("148.88"))                 # paramètres neutres, sans marge
        vide = analyse_exemple()
        vide["besoins"] = [b for b in vide["besoins"] if b["type"] == "NF"]
        self.assertIsNone(calcul.reference_ucp(vide))

    def test_tcf_ecf_et_seuils(self):
        self.assertEqual(calcul.calculer_tcf([], None)[0], D("1.02"))
        self.assertEqual([calcul.calculer_ecf(n)[0] for n in ("debutant", "intermediaire", "confirme")], [D("1.205"), D("0.995"), D("0.785")])
        self.assertEqual([calcul.complexite_depuis_t(t) for t in (0, 1, 2, 4)], [None, "simple", "moyen", "complexe"])
        self.assertEqual([calcul.influence_classes(n) for n in (None, 5, 6, 13, 21)], [3, 2, 3, 4, 5])
        self.assertEqual((calcul.poids_acteur("Client"), calcul.poids_acteur("API Paiement")), (3, 1))


# ==========================================================================================================
# IA : schéma, arithmétique, contrôle de cohérence
# ==========================================================================================================
class IATests(TestCase):
    def test_arithmetique_python(self):
        c = ia.chiffrer(ia.EstimationIA.model_validate(REPONSE_IA))
        # 85 JH hors marge ; +20 % -> 102 JH ; × 150 TND ; ÷ (2 pers × 5 j × 100 %)
        self.assertEqual((c["charge_brute_jh"], c["charge_jh"]), (D("85.00"), D("102.00")))
        self.assertEqual((c["cout_hors_marge"], c["cout_total"]), (D("12750.000"), D("15300.000")))
        self.assertEqual((c["duree_semaines"], c["jours_ouvres"], c["jours_calendaires"]), (D("10.20"), D("51.00"), 72))
        self.assertEqual([p["code"] for p in c["postes"]], ["1", "2", "3", "marge"])
        self.assertAlmostEqual(sum(D(p["montant"]) for p in c["postes"]), c["cout_total"], delta=D("0.01"))
        self.assertAlmostEqual(sum(p["pct"] for p in c["postes"]), 100, delta=0.2)

    def test_normalisation_et_bornes(self):
        e = ia.EstimationIA.model_validate(REPONSE_IA)
        self.assertEqual((e.niveau_risque, e.risques[0].impact), ("eleve", "eleve"))
        for mauvais in ({"taux_journalier_tnd": 5}, {"taille_equipe": 0}, {"marge_risque_pct": 90}):
            r = reponse()
            r["parametres"].update(mauvais)
            with self.assertRaises(ValidationError):
                ia.EstimationIA.model_validate(r)
        with self.assertRaises(ValidationError):
            ia.EstimationIA.model_validate(reponse(postes=[]))

    def test_correction_demandee_si_ecart_avec_ucp(self):
        aberrant = reponse(postes=[{"categorie": "Développement", "charge_jh": 5000}, {"categorie": "Tests", "charge_jh": 1000}])
        faux = FauxLLM(aberrant, REPONSE_IA)
        with patch("ai.llm.appeler_llm", faux):
            r = ia.estimer({"projet": {}}, {"charge_jh": D("87")})
        self.assertEqual(faux.appels, 2)                                   # une demande de correction
        self.assertEqual(r.chiffres["charge_brute_jh"], D("85.00"))
        self.assertEqual(r.avertissements, [])

    def test_ecart_persistant_signale(self):
        aberrant = reponse(postes=[{"categorie": "Développement", "charge_jh": 5000}, {"categorie": "Tests", "charge_jh": 1000}])
        with patch("ai.llm.appeler_llm", FauxLLM(aberrant)):
            r = ia.estimer({"projet": {}}, {"charge_jh": D("87")})
        self.assertIn("facteur 3", r.avertissements[0])


# ==========================================================================================================
# Projet de test
# ==========================================================================================================
class Base(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("alice", "a@x.fr", "pw12345678")
        self.p = Projet.objects.create(nom="Boutique", proprietaire=self.u)
        self.bf1 = Besoin.objects.create(projet=self.p, type_besoin="F", titre="Commander un article", priorite_moscow="must")
        self.bf2 = Besoin.objects.create(projet=self.p, type_besoin="F", titre="Régler la facture", priorite="haute")
        self.bf3 = Besoin.objects.create(projet=self.p, type_besoin="F", titre="Consulter le catalogue", priorite_moscow="could")
        self.bnf = Besoin.objects.create(projet=self.p, type_besoin="NF", titre="Paiement chiffré", categorie="securite", priorite_moscow="must")
        self.modele = {"version": 1, "type": "usecase", "elements": [
            {"id": "A1", "kind": "actor", "nom": "Client", "x": 10, "y": 10},
            {"id": "A2", "kind": "actor", "nom": "Passerelle de paiement"},
            {"id": "u1", "kind": "usecase", "nom": "Passer commande", "besoins": [self.bf1.pk]},
            {"id": "u2", "kind": "usecase", "nom": "Payer", "besoins": [self.bf1.pk, self.bf2.pk]},
            {"id": "u3", "kind": "usecase", "nom": "Vérifier la carte"},
        ], "relations": [{"id": "r1", "de": "A1", "vers": "u1", "type": "association"},
                         {"id": "r2", "de": "u2", "vers": "u3", "type": "include"}]}
        self.d = Diagramme.objects.create(projet=self.p, type_diagramme="usecase", titre="Cas",
                                          code_plantuml=md.vers_plantuml(self.modele), modele=copy.deepcopy(self.modele))
        self.client.force_login(self.u)

    def page(self):
        return self.client.get(reverse("estimation_accueil", args=[self.p.pk]))


# ==========================================================================================================
# Préparation des données et empreinte
# ==========================================================================================================
class PreparationTests(Base):
    def evaluer(self):
        return donnees.evaluer(donnees.collecter(self.p))

    def test_projet_suffisant_avec_limites(self):
        ev = self.evaluer()
        self.assertTrue(ev["suffisant"])
        texte = " ".join(ev["limites"])
        self.assertIn("Aucun diagramme de classes", texte)
        self.assertIn("Description du projet très courte", texte)
        self.assertEqual(ev["compteurs"]["bf_exploitables"], 3)

    def test_aucun_bf_exploitable(self):
        Besoin.objects.filter(type_besoin="F").update(titre="Payer", description="")
        ev = self.evaluer()
        self.assertFalse(ev["suffisant"])
        self.assertIn("Aucun besoin fonctionnel exploitable", ev["manquants"][0]["texte"])

    def test_peu_de_bf_sans_contexte_ni_diagramme(self):
        self.d.delete()
        self.bf3.delete()
        ev = self.evaluer()
        self.assertFalse(ev["suffisant"])
        self.assertEqual([m["lien"] for m in ev["manquants"]], ["besoins", "chat"])
        # La même quantité de BF suffit si le projet est décrit dans le chat
        Message.objects.create(projet=self.p, role="user", contenu="Une boutique en ligne de vêtements. " * 8)
        ev = self.evaluer()
        self.assertTrue(ev["suffisant"])
        self.assertIn("Seulement 2 besoin(s)", " ".join(ev["limites"]))

    def test_wont_exclus_et_bf_vagues(self):
        self.bf3.priorite_moscow = "wont"
        self.bf3.save()
        Besoin.objects.create(projet=self.p, type_besoin="F", titre="Admin", priorite_moscow="should")
        ev = self.evaluer()
        texte = " ".join(ev["limites"])
        self.assertIn("1 besoin(s) « Won't » exclu(s)", texte)
        self.assertIn("trop vague", texte)

    def test_empreinte(self):
        e1 = donnees.empreinte(self.p)
        self.assertEqual(e1, donnees.empreinte(self.p))
        # Déplacer un élément ou discuter dans le chat ne rend pas l'estimation obsolète
        m = copy.deepcopy(self.modele)
        m["elements"][0].update(x=400, y=250)
        self.d.modele = m
        self.d.save()
        Message.objects.create(projet=self.p, role="user", contenu="Une question")
        self.assertEqual(donnees.empreinte(self.p), e1)
        # Modifier un besoin, la description du projet ou un diagramme, si
        self.bf1.titre = "Commander plusieurs articles"
        self.bf1.save()
        e2 = donnees.empreinte(self.p)
        self.assertNotEqual(e2, e1)
        m["elements"].append({"id": "u4", "kind": "usecase", "nom": "Annuler"})
        self.d.modele = m
        self.d.save()
        self.assertNotEqual(donnees.empreinte(self.p), e2)


# ==========================================================================================================
# Génération automatique (déclencheur B : ouverture de la page)
# ==========================================================================================================
@override_settings(IA_TACHES_SYNCHRONES=True, GROQ_API_KEY="k")
class GenerationAutomatiqueTests(Base):
    def test_premiere_visite_genere_l_estimation(self):
        faux = FauxLLM(REPONSE_IA)
        with patch("ai.llm.appeler_llm", faux):
            r = self.page()
        e = Estimation.objects.get()
        self.assertEqual((e.etat, e.origine, e.declencheur, e.ia_statut), ("terminee", "ia", "page", "ok"))
        self.assertEqual((e.cout_total, e.charge_jh, e.duree_semaines, e.taille_equipe), (D("15300.000"), D("102.00"), D("10.20"), 2))
        self.assertEqual(e.empreinte, donnees.empreinte(self.p))
        self.assertEqual(e.detail["niveau_risque"], "eleve")
        self.assertIsNotNone(e.detail["reference_ucp"])
        self.assertEqual(faux.appels, 1)
        for texte in ("Estimation du Coût", "15 300 TND", "Estimation du Délai", "Statut &amp; Niveau de Risque", "Élevé",
                      REPONSE_IA["resume"], "Intégration du paiement", "hypothèses de l'IA", "Exporter le rapport", "Partager",
                      "Valider l'estimation", "aide-bouton"):
            self.assertContains(r, texte)
        self.assertNotContains(r, "<form method=\"post\" novalidate")              # aucun formulaire de paramètres

    def test_donnees_inchangees_aucun_nouvel_appel(self):
        faux = FauxLLM(REPONSE_IA)
        with patch("ai.llm.appeler_llm", faux):
            self.page()
            self.page()
            self.page()
        self.assertEqual(faux.appels, 1)
        self.assertEqual(Estimation.objects.count(), 1)

    def test_modification_importante_nouvelle_estimation_et_historique(self):
        with patch("ai.llm.appeler_llm", FauxLLM(REPONSE_IA)):
            self.page()
        Besoin.objects.create(projet=self.p, type_besoin="F", titre="Suivre la livraison", priorite_moscow="should")
        nouvelle = reponse(parametres=dict(REPONSE_IA["parametres"], taux_journalier_tnd=200))
        with patch("ai.llm.appeler_llm", FauxLLM(nouvelle)):
            r = self.page()
        self.assertEqual(Estimation.objects.filter(etat="terminee").count(), 2)
        self.assertContains(r, "20 400 TND")                              # 102 JH × 200 TND
        self.assertContains(r, "Estimation n° 2")
        h = self.client.get(reverse("estimation_historique", args=[self.p.pk]))
        self.assertContains(h, "Estimation n° 1")
        ancienne = Estimation.objects.get(libelle="Estimation n° 1")
        d = self.client.get(ancienne.get_absolute_url())
        self.assertContains(d, "Vous consultez")
        self.assertContains(d, "Voir l'estimation actuelle")

    def test_donnees_insuffisantes_aucun_appel(self):
        Besoin.objects.filter(type_besoin="F").update(titre="Payer")
        self.d.delete()
        faux = FauxLLM(REPONSE_IA)
        with patch("ai.llm.appeler_llm", faux):
            r = self.page()
        self.assertEqual(faux.appels, 0)
        self.assertFalse(Estimation.objects.exists())
        self.assertContains(r, "Données insuffisantes pour estimer ce projet")
        self.assertContains(r, "Aucun besoin fonctionnel exploitable")
        self.assertNotContains(r, "TND")

    def test_erreur_groq_message_puis_reessayer(self):
        faux = FauxLLM(ErreurLLM("Aucun modèle n'a répondu."))
        with patch("ai.llm.appeler_llm", faux):
            r = self.page()
            self.page()                                                    # pas de nouvel essai automatique
        self.assertEqual(faux.appels, 1)
        e = Estimation.objects.get()
        self.assertEqual((e.etat, e.ia_statut), ("erreur", "erreur"))
        self.assertContains(r, "L'estimation n'a pas pu être générée")
        self.assertContains(r, "Aucun modèle n&#x27;a répondu.")
        self.assertContains(r, "Réessayer")
        with patch("ai.llm.appeler_llm", FauxLLM(REPONSE_IA)):
            r = self.client.post(reverse("estimation_relancer", args=[self.p.pk]), follow=True)
        self.assertEqual(Estimation.objects.filter(etat="terminee", declencheur="relance").count(), 1)
        self.assertContains(r, "Estimation du Coût")

    def test_reponse_inexploitable(self):
        with patch("ai.llm.appeler_llm", FauxLLM({"n'importe": "quoi"})):
            self.page()
        e = Estimation.objects.get()
        self.assertEqual(e.etat, "erreur")
        self.assertIn("inexploitable", e.erreur_ia)

    def test_echec_de_mise_a_jour_garde_l_ancien_resultat(self):
        with patch("ai.llm.appeler_llm", FauxLLM(REPONSE_IA)):
            self.page()
        self.bf1.titre = "Commander plusieurs articles"
        self.bf1.save()
        with patch("ai.llm.appeler_llm", FauxLLM(ErreurLLM("quota"))):
            r = self.page()
        self.assertContains(r, "La mise à jour automatique de l'estimation a échoué")
        self.assertContains(r, "15 300 TND")                              # dernier résultat valide affiché

    def test_valider_et_exporter(self):
        with patch("ai.llm.appeler_llm", FauxLLM(REPONSE_IA)):
            self.page()
        e = Estimation.objects.get()
        suite = reverse("estimation_accueil", args=[self.p.pk])
        r = self.client.post(reverse("estimation_valider", args=[self.p.pk, e.pk]), {"suite": suite})
        self.assertRedirects(r, suite)
        e.refresh_from_db()
        self.assertEqual(e.statut, "validee")
        r = self.client.post(reverse("estimation_valider", args=[self.p.pk, e.pk]), {"suite": "https://pirate.example/"})
        self.assertEqual(r["Location"], e.get_absolute_url())
        contenu = self.client.get(reverse("estimation_export", args=[self.p.pk, e.pk])).content.decode("utf-8-sig")
        for texte in ("Coût total (TND)", "proposées par l'IA", "Développement", "Intégration du paiement"):
            self.assertIn(texte, contenu)


# ==========================================================================================================
# Verrou, génération en cours, abandon
# ==========================================================================================================
@override_settings(GROQ_API_KEY="k")
class VerrouTests(Base):
    def en_cours(self, **extra):
        return Estimation.objects.create(projet=self.p, etat="en_cours", empreinte=donnees.empreinte(self.p),
                                         pourcentage=35, message="Analyse du projet par l'IA…", **extra)

    def test_une_seule_generation_en_cours(self):
        e = self.en_cours()
        with self.assertRaises(IntegrityError):
            Estimation.objects.create(projet=self.p, etat="en_cours")

    def test_assurer_reutilise_la_generation_en_cours(self):
        e = self.en_cours()
        with patch("Estimation_App.taches.threading.Thread") as thread:
            self.assertEqual(taches.assurer(self.p, "page"), e)
        thread.assert_not_called()

    def test_page_indicateur_de_chargement_et_statut(self):
        e = self.en_cours()
        r = self.page()
        self.assertContains(r, "Analyse du projet par l&#x27;IA…")
        self.assertContains(r, reverse("estimation_statut", args=[self.p.pk, e.pk]))
        data = self.client.get(reverse("estimation_statut", args=[self.p.pk, e.pk])).json()
        self.assertEqual((data["etat"], data["pourcentage"]), ("en_cours", 35))

    def test_lancement_en_arriere_plan(self):
        with patch("Estimation_App.taches.threading.Thread") as thread:
            r = self.page()
        thread.assert_called_once()
        self.assertEqual(Estimation.objects.get().etat, "en_cours")
        self.assertContains(r, "data-est-suivi")

    def test_generation_abandonnee(self):
        e = self.en_cours()
        Estimation.objects.filter(pk=e.pk).update(updated_at=timezone.now() - timedelta(minutes=11))
        s = taches.situation(self.p)
        e.refresh_from_db()
        self.assertEqual(e.etat, "erreur")
        self.assertIsNone(s["en_cours"])
        self.assertEqual(s["erreur"], e)


# ==========================================================================================================
# Déclencheur A : middleware après la génération IA de Chat_App
# ==========================================================================================================
class MiddlewareTests(Base):
    def setUp(self):
        super().setUp()
        self.gen = Generation.objects.create(projet=self.p, statut="terminee", etape="termine", pourcentage=100, modele="m")

    @override_settings(IA_TACHES_SYNCHRONES=True, GROQ_API_KEY="k")
    def test_fin_de_generation_declenche_l_estimation(self):
        faux = FauxLLM(REPONSE_IA)
        with patch("ai.llm.appeler_llm", faux):
            r = self.client.get(reverse("resultat_generation", args=[self.p.pk, self.gen.pk]))
        self.assertRedirects(r, reverse("projet_detail", args=[self.p.pk]), fetch_redirect_response=False)
        e = Estimation.objects.get()
        self.assertEqual((e.declencheur, e.etat), ("generation", "terminee"))
        # La page Estimation affiche directement le résultat, sans nouvel appel
        with patch("ai.llm.appeler_llm", faux):
            self.assertContains(self.page(), "Estimation du Coût")
        self.assertEqual(faux.appels, 1)

    @override_settings(IA_TACHES_SYNCHRONES=True, GROQ_API_KEY="k")
    def test_generation_non_terminee_ou_autres_pages(self):
        Generation.objects.filter(pk=self.gen.pk).update(statut="erreur")
        with patch("Estimation_App.taches.assurer") as assurer:
            self.client.get(reverse("resultat_generation", args=[self.p.pk, self.gen.pk]))
            Generation.objects.filter(pk=self.gen.pk).update(statut="terminee")
            self.client.get(reverse("projet_detail", args=[self.p.pk]))
            self.client.get(reverse("besoin_list", args=[self.p.pk]))
        assurer.assert_not_called()

    def test_sans_cle_groq_rien(self):
        with patch("Estimation_App.taches.assurer") as assurer:
            self.client.get(reverse("resultat_generation", args=[self.p.pk, self.gen.pk]))
        assurer.assert_not_called()

    @override_settings(GROQ_API_KEY="k")
    def test_erreur_interne_ne_casse_pas_la_page_de_l_equipe(self):
        with patch("Estimation_App.taches.assurer", side_effect=RuntimeError("boom")):
            r = self.client.get(reverse("resultat_generation", args=[self.p.pk, self.gen.pk]))
        self.assertEqual(r.status_code, 302)


# ==========================================================================================================
# Sécurité, navigation, compatibilité
# ==========================================================================================================
class AccesTests(Base):
    def test_isolation_entre_utilisateurs(self):
        e = Estimation.objects.create(projet=self.p, taux_journalier=D("1"), libelle="E1", etat="terminee")
        self.client.force_login(User.objects.create_user("bob", "b@x.fr", "pw12345678"))
        for url in (reverse("estimation_accueil", args=[self.p.pk]), reverse("estimation_detail", args=[self.p.pk, e.pk]),
                    reverse("estimation_export", args=[self.p.pk, e.pk]), reverse("estimation_statut", args=[self.p.pk, e.pk]),
                    reverse("estimation_historique", args=[self.p.pk])):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        for url in (reverse("estimation_valider", args=[self.p.pk, e.pk]), reverse("estimation_relancer", args=[self.p.pk])):
            self.assertEqual(self.client.post(url).status_code, 404, url)

    def test_connexion_requise(self):
        self.client.logout()
        r = self.page()
        self.assertEqual(r.status_code, 302)
        self.assertIn(resolve_url(settings.LOGIN_URL), r["Location"])

    def test_lien_menu_et_help_seulement_dans_estimation(self):
        r = self.client.get(reverse("projet_detail", args=[self.p.pk]))
        self.assertContains(r, reverse("estimation_accueil", args=[self.p.pk]))
        for url in (reverse("dashboard"), reverse("projet_detail", args=[self.p.pk]), reverse("besoin_list", args=[self.p.pk])):
            self.assertNotContains(self.client.get(url), "aide-bouton")
        self.assertContains(self.client.get(reverse("estimation_historique", args=[self.p.pk])), "aide-bouton")

    def test_ancienne_estimation_affichable(self):
        ancienne = Estimation.objects.create(
            projet=self.p, libelle="Ancienne", origine="manuelle", etat="terminee", taux_journalier=D("150"), cout_total=D("1000"),
            charge_jh=D("10"), duree_semaines=D("1"), detail={"repartition": [{"code": "must", "libelle": "Fonctionnalités Must", "points": 10,
                                                                               "montant": "1000.000", "pct": 100.0}], "completude": 50, "niveau_risque": "moyen"})
        r = self.client.get(ancienne.get_absolute_url())
        self.assertContains(r, "ancienne méthode")

    def test_suppression_du_projet(self):
        Estimation.objects.create(projet=self.p, taux_journalier=D("1"))
        self.p.delete()
        self.assertFalse(Estimation.objects.exists())


# ==========================================================================================================
# Réclamations (bouton Help)
# ==========================================================================================================
class ReclamationTests(Base):
    def test_envoi_reclamation(self):
        depuis = reverse("estimation_historique", args=[self.p.pk])
        url = f"{reverse('reclamation_create')}?depuis={depuis}&projet={self.p.pk}"
        self.assertContains(self.client.get(url), "Objet de la réclamation")
        r = self.client.post(url, {"objet": "Calcul bloqué", "description": "L'estimation ne se met pas à jour sur mon projet."})
        self.assertRedirects(r, depuis)
        rec = Reclamation.objects.get()
        self.assertEqual((rec.utilisateur, rec.projet, rec.page_origine, rec.statut), (self.u, self.p, depuis, "nouvelle"))

    def test_envoi_en_tiroir_renvoie_du_json(self):
        r = self.client.post(reverse("reclamation_create"), {"objet": "Question", "description": "Comment exporter le rapport en PDF ?"},
                             HTTP_X_FRAGMENT="1")
        self.assertEqual(r.json(), {"ok": True, "redirect": reverse("reclamation_list")})

    def test_validation_et_securite(self):
        r = self.client.post(reverse("reclamation_create"), {"objet": "abc", "description": "court"})
        self.assertEqual(set(r.context["form"].errors), {"objet", "description"})
        autre = Projet.objects.create(nom="Secret", proprietaire=User.objects.create_user("bob", "b@x.fr", "pw12345678"))
        r = self.client.post(f"{reverse('reclamation_create')}?depuis=https://pirate.example/&projet={autre.pk}",
                             {"objet": "Problème", "description": "Une description suffisamment longue."})
        self.assertRedirects(r, reverse("reclamation_list"))
        rec = Reclamation.objects.get()
        self.assertEqual((rec.projet, rec.page_origine), (None, ""))

    def test_suivi_et_reponse_admin(self):
        Reclamation.objects.create(utilisateur=self.u, objet="Export", description="L'export CSV est vide chez moi.",
                                   statut="traitee", reponse_admin="Corrigé dans la dernière version.")
        Reclamation.objects.create(utilisateur=User.objects.create_user("bob", "b@x.fr", "pw12345678"), objet="Autre", description="x" * 25)
        r = self.client.get(reverse("reclamation_list"))
        self.assertContains(r, "Corrigé dans la dernière version.")
        self.assertNotContains(r, "Autre")

    def test_admin(self):
        admin = User.objects.create_superuser("root", "r@x.fr", "pw12345678")
        rec = Reclamation.objects.create(utilisateur=self.u, objet="Export", description="L'export CSV est vide chez moi.")
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse("admin:Estimation_App_reclamation_changelist")), "Export")
        r = self.client.post(reverse("admin:Estimation_App_reclamation_change", args=[rec.pk]),
                             {"statut": "traitee", "reponse_admin": "C'est corrigé."})
        self.assertEqual(r.status_code, 302)
        rec.refresh_from_db()
        self.assertEqual((rec.statut, rec.reponse_admin), ("traitee", "C'est corrigé."))
        self.assertEqual(self.client.get(reverse("admin:Estimation_App_estimation_changelist")).status_code, 200)
