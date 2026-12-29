"""Pages liées à un projet, corrections de l'utilisateur et fiche entreprise. Organisations et projets fictifs ; IA simulée."""
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from Projet_App.models import Projet
from UtilisateursApp.models import User

from . import corrections as corr, profil_ia, profil_projet as pp, qualite, recommandation as reco
from .models import CapaciteEntreprise, Entreprise, ProfilProjet, SourceEntreprise

DECLAREE, DEDUITE = CapaciteEntreprise.DECLAREE, CapaciteEntreprise.DEDUITE


def organisation(nom, description, capacites=(), **champs):
    e = Entreprise.objects.create(nom=nom, description=description, **{"pays": "TN", "type_organisation": "ENTREPRISE", "statut_verification": "VERIFIEE", **champs})
    for libelle, preuve, extrait in capacites:
        CapaciteEntreprise.objects.create(entreprise=e, type_capacite="SERVICE", libelle=libelle, preuve=preuve, extrait=extrait)
    return e


class Base(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("porteur", "porteur@example.com", "MotDePasse!123")
        self.client.force_login(self.user)

    def projet(self, description, nom="Projet fictif", **champs):
        return Projet.objects.create(nom=nom, description=description, proprietaire=champs.get("proprietaire", self.user))

    def url(self, nom, projet):
        return reverse(f"entreprise:{nom}", args=[projet.pk])

    def relation(self, projet, categorie, **criteres):
        return self.client.get(reverse("entreprise:recommandations_relation", args=[projet.pk, categorie.lower()]), criteres)

    def corriger(self, projet, action, categorie, libelle, note=""):
        return corr.corriger(pp.obtenir(projet), action, categorie, libelle, note)

    def noms(self, projet, categorie):
        return {x.entreprise.nom: x.force for x in reco.recommander(projet).par_categorie[categorie]}


class ReglesCorrigeesTests(Base):
    """Trois erreurs vues sur des projets d'évaluation : même nom de compétence, simple intitulé, projet qui est lui-même une boutique."""

    def test_lire_un_texte_n_est_pas_lire_une_radiographie(self):
        vision = "We develop specialized Computer Vision and Optical Character Recognition products."
        organisation("LitTexte", f"Startup d'intelligence artificielle. {vision}", [("Vision par ordinateur", DECLAREE, vision)])
        organisation("LitImage", "Éditeur de logiciels de vision par ordinateur.", [("Vision par ordinateur", DECLAREE, "Our software finds tumours in medical images for hospitals.")])
        organisation("Generaliste", "Éditeur de logiciels de vision par ordinateur.", [("Vision par ordinateur", DECLAREE, "Our software recognises objects in any photo.")])
        medical = self.projet("Web application that helps doctors read medical images of patients.", "Imagerie")
        trouves = self.noms(medical, reco.PRESTATAIRE)
        self.assertNotIn("LitTexte", trouves)
        self.assertIn("LitImage", trouves)
        self.assertNotEqual(trouves.get("Generaliste"), reco.FORTE)
        documents = self.projet("Une application qui extrait le nom et l'adresse d'un document scanné avec l'OCR.", "Documents")
        self.assertIn("LitTexte", self.noms(documents, reco.PRESTATAIRE))

    def test_un_simple_intitule_ne_suffit_pas(self):
        for nom, extrait in (("Intitule", "Analyse de données"), ("Decrite", "Nous analysons les données de vente de nos clients et leur livrons des rapports.")):
            organisation(nom, "Solution de supervision électrique pour les usines.", [("Analyse de données", DECLAREE, extrait), ("Développement web", DECLAREE, "Développement web")])
        projet = self.projet("Traiter les données des enquêtes et croiser les données des régions.")
        trouves = self.noms(projet, reco.PRESTATAIRE)
        self.assertEqual((trouves["Intitule"], trouves["Decrite"]), (reco.FAIBLE, reco.MOYENNE))

    def test_le_site_d_une_boutique_ne_vise_pas_les_boutiques(self):
        organisation("Superette", "Grande distribution en Tunisie.", secteur="grande distribution")
        for texte in ("Site internet d'une boutique de jeux : catalogue de produits et présentation du magasin.", "Vente en ligne pour notre magasin de jeux, avec un panier."):
            self.assertEqual(self.noms(self.projet(texte, texte[:40]), reco.CLIENT), {}, texte)
        for texte in ("Logiciel de vente en ligne pour les magasins et les commerçants.", "Online store tool for merchants. Our shop owners follow their orders."):
            self.assertIn("Superette", self.noms(self.projet(texte, texte[:40]), reco.CLIENT), texte)


class CorrectionsTests(Base):
    def test_retirer_puis_retablir_change_les_recommandations(self):
        organisation("Payo", "Éditeur d'une solution de paiement en ligne.", [("Paiement en ligne", DECLAREE, "Notre solution de paiement en ligne accepte toutes les cartes.")])
        projet = self.projet("Les clients peuvent payer leur commande en ligne par carte.")
        self.assertIn("Payo", self.noms(projet, reco.PRESTATAIRE))
        self.corriger(projet, "retirer", "competences", "Paiement en ligne")
        self.assertNotIn("Payo", self.noms(projet, reco.PRESTATAIRE))
        self.corriger(projet, "annuler", "competences", "Paiement en ligne")
        self.assertIn("Payo", self.noms(projet, reco.PRESTATAIRE))

    def test_mots_inconnus_puis_profil_complete(self):
        organisation("Capto", "Éditeur de logiciels pour objets connectés.", [("Internet des objets", DECLAREE, "Nous concevons des capteurs connectés pour les machines industrielles.")])
        projet = self.projet("Les techniciens reçoivent les relevés de vibration des moteurs.")
        page = self.client.get(self.url("recommandations", projet))
        self.assertContains(page, "des mots que notre analyse ne connaît pas")
        self.assertContains(page, "les relevés de vibration des moteurs")
        self.assertContains(page, "Ce qu'il faut ajouter")
        self.corriger(projet, "ajouter", "competences", "Internet des objets", "capteurs de vibration")
        profil = pp.obtenir(projet)
        self.assertTrue(profil.suffisant)
        self.assertEqual(profil.competences[0]["preuves"], [{"lieu": corr.LIEU, "extrait": "capteurs de vibration"}])
        page = self.relation(projet, reco.PRESTATAIRE)
        self.assertContains(page, "Capto")

    def test_mot_general_ajoute_ne_suffit_pas(self):
        projet = self.projet("Une plateforme innovante.")
        self.corriger(projet, "ajouter", "competences", "Cloud")
        self.assertFalse(pp.obtenir(projet).suffisant)

    def test_domaine_fonction_et_public_corriges(self):
        organisation("Clinique du Lac", "Clinique privée.", secteur="Santé")
        organisation("Rendezo", "Plateforme de téléconsultation et de rendez-vous médical.", secteur="Logiciels")
        projet = self.projet("Un outil pour réserver un créneau.")
        for categorie, libelle in (("domaines", "Santé"), ("besoins", "Téléconsultation ou rendez-vous médical"), ("publics", "Professionnels et établissements de santé")):
            self.corriger(projet, "ajouter", categorie, libelle)
        self.assertIn("Rendezo", self.noms(projet, reco.CONCURRENT))
        self.assertIn("Clinique du Lac", self.noms(projet, reco.CLIENT))
        self.corriger(projet, "annuler", "publics", "Professionnels et établissements de santé")
        self.assertNotIn("Clinique du Lac", self.noms(projet, reco.CLIENT))

    def test_public_lu_puis_retire(self):
        organisation("Clinique du Lac", "Clinique privée.", secteur="Santé")
        projet = self.projet("Application de rendez-vous médical pour les médecins et les cliniques.")
        self.assertIn("Clinique du Lac", self.noms(projet, reco.CLIENT))
        self.corriger(projet, "retirer", "publics", "Professionnels et établissements de santé")
        self.assertNotIn("Clinique du Lac", self.noms(projet, reco.CLIENT))

    def test_contradiction_tranchee(self):
        organisation("Payo", "Éditeur d'une solution de paiement en ligne.", [("Paiement en ligne", DECLAREE, "Notre solution de paiement en ligne accepte toutes les cartes.")])
        projet = self.projet("Les clients peuvent payer leur commande en ligne par carte. Le paiement en ligne n'est pas inclus.")
        self.assertEqual(self.noms(projet, reco.PRESTATAIRE), {"Payo": reco.FAIBLE})
        self.assertContains(self.client.get(self.url("recommandations", projet)), "à un endroit et l'exclut à un autre")
        self.corriger(projet, "trancher_oui", "contradictions", "Paiement en ligne")
        self.assertEqual(pp.obtenir(projet).contradictions, [])
        self.assertNotEqual(self.noms(projet, reco.PRESTATAIRE)["Payo"], reco.FAIBLE)
        self.corriger(projet, "annuler", "competences", "Paiement en ligne")
        self.corriger(projet, "trancher_non", "contradictions", "Paiement en ligne")
        self.assertNotIn("Payo", self.noms(projet, reco.PRESTATAIRE))

    def test_corrections_gardees_quand_le_projet_change(self):
        projet = self.projet("Les étudiants suivent des cours en ligne.")
        self.corriger(projet, "confirmer", "domaines", "Éducation et formation")
        self.corriger(projet, "ajouter", "technologies", "django")
        projet.description = "Tout autre chose."
        projet.save()
        profil = pp.obtenir(projet)
        self.assertEqual([t["libelle"] for t in profil.technologies], ["Django"])
        self.assertIn("cours en ligne", profil.domaines[0]["preuves"][0]["extrait"])          # la preuve d'origine est conservée

    def test_valeurs_refusees(self):
        projet = self.projet("Les étudiants suivent des cours en ligne.")
        avant = pp.obtenir(projet)
        for action, categorie, libelle in (("ajouter", "competences", "Télépathie"), ("ajouter", "inconnue", "Santé"), ("retirer", "domaines", "Santé"), ("pirater", "domaines", "Santé"),
                                           ("accepter", "competences", "Cloud"), ("annuler", "domaines", "Santé"), ("ajouter", "technologies", "x" * 200), ("ajouter", "domaines", ""),
                                           ("trancher_oui", "contradictions", "Cloud")):
            with self.subTest(action=action, libelle=libelle[:20]), self.assertRaises(ValueError):
                self.corriger(projet, action, categorie, libelle)
        self.assertEqual((pp.obtenir(projet).corrections, pp.obtenir(projet).analyse), ({}, avant.analyse))

    def test_texte_saisi_echappe(self):
        projet = self.projet("Les étudiants suivent des cours en ligne.")
        self.corriger(projet, "ajouter", "technologies", "<script>x</script>", "<img src=x>")
        page = self.client.get(self.url("recommandations", projet))
        self.assertContains(page, "&lt;script&gt;x&lt;/script&gt;")
        self.assertNotContains(page, "<script>x</script>")
        self.assertNotContains(page, "<img src=x>")


@override_settings(GROQ_API_KEY="cle-de-test")
class PropositionsIATests(Base):
    TEXTE = "Le robot répond aux visiteurs du musée. Le malade raconte sa journée au soignant."

    def proposer(self, projet, **propositions):
        reponse = profil_ia.Reponse(**{c: [{"libelle": a, "citation": b} for a, b in x] for c, x in propositions.items()})
        with mock.patch.object(profil_ia, "appeler_structure", return_value=(reponse, "modele-test")) as self.appel:
            return profil_ia.enrichir(projet)[0]

    def test_en_attente_puis_acceptee_ou_refusee(self):
        projet = self.projet(self.TEXTE)
        profil = self.proposer(projet, competences=[("Traitement du langage naturel", "Le robot répond aux visiteurs du musée")], publics=[("Patients", "Le malade raconte sa journée au soignant")],
                             besoins=[("Billetterie", "vendre des billets de concert")])
        self.assertEqual(sum(map(len, corr.en_attente(profil).values())), 2)                    # la citation inventée est rejetée
        self.assertEqual((pp.obtenir(projet).competences, pp.obtenir(projet).suffisant), ([], False))
        self.corriger(projet, "accepter", "competences", "Traitement du langage naturel")
        self.corriger(projet, "refuser", "publics", "Patients")
        profil = pp.obtenir(projet)
        self.assertEqual([(e["libelle"], e["par"], e["preuves"][0]["lieu"]) for e in profil.competences], [("Traitement du langage naturel", "ia", "Description")])
        self.assertEqual((profil.publics, corr.en_attente(profil)), ([], {}))

    def test_l_ia_ne_remplace_jamais_une_decision(self):
        projet = self.projet(self.TEXTE)
        citation = "Le robot répond aux visiteurs du musée"
        self.proposer(projet, competences=[("Traitement du langage naturel", citation)])
        self.corriger(projet, "refuser", "competences", "Traitement du langage naturel")
        self.corriger(projet, "ajouter", "competences", "Cloud", "choix de l'équipe")
        avant = pp.obtenir(projet).corrections
        self.proposer(projet, competences=[("Traitement du langage naturel", citation), ("Cloud", citation)])
        profil = pp.obtenir(projet)
        self.assertEqual((profil.corrections, corr.en_attente(profil)), (avant, {}))

    def test_aucun_envoi_sans_clic(self):
        projet = self.projet(self.TEXTE)
        with mock.patch.object(profil_ia, "appeler_structure") as appel:
            self.client.get(self.url("recommandations", projet))
            appel.assert_not_called()

    def test_panne_et_ia_non_configuree(self):
        projet = self.projet(self.TEXTE)
        with mock.patch.object(profil_ia, "appeler_structure", side_effect=profil_ia.ErreurLLM("quota")), self.assertLogs(profil_ia.logger, "WARNING"):
            self.assertIn("IA indisponible", profil_ia.enrichir(projet)[1])
        with override_settings(GROQ_API_KEY=""):
            self.assertIn("IA non configurée", profil_ia.enrichir(projet)[1])


class PagesTests(Base):
    def test_acces_reserve_au_proprietaire(self):
        autre = self.projet("Les étudiants suivent des cours en ligne.", proprietaire=User.objects.create_user("autre", "autre@example.com", "MotDePasse!123"))
        self.assertEqual(self.client.get(self.url("recommandations", autre)).status_code, 404)
        self.assertFalse(ProfilProjet.objects.exists())
        self.assertNotContains(self.client.get(reverse("entreprise:recommandations_projets")), "Projet fictif")
        self.client.logout()
        self.assertEqual(self.client.get(self.url("recommandations", autre)).status_code, 302)

    def test_cinq_relations_et_preuves_des_deux_cotes(self):
        organisation("Jobix", "Site d'emploi : offres de stage, dépôt de CV et suivi des candidatures.", secteur="Recrutement en ligne")
        projet = self.projet("Plateforme web d'offres de stage : dépôt de CV et suivi des candidatures pour les recruteurs.")
        page = self.client.get(self.url("recommandations", projet))
        for code, titre in reco.CATEGORIES.items():
            self.assertContains(page, titre)
            self.assertContains(page, reverse("entreprise:recommandations_relation", args=[projet.pk, code.lower()]))
        self.assertNotContains(page, "Nous n'avons pas assez compris")
        comptes = {r["code"]: r["solides"] for r in page.context["relations"]}
        self.assertEqual((comptes["concurrent"], comptes["client"], page.context["nb_solides"]), (1, 0, 1))
        page = self.relation(projet, reco.CONCURRENT)
        for texte in ("Jobix", "dépôt de CV et suivi des candidatures", "1 résultat"):
            self.assertContains(page, texte)
        self.assertNotContains(page, "Votre projet")            # seule la preuve de l'organisation est montrée
        self.assertContains(self.relation(projet, reco.CLIENT), "Aucune correspondance forte ou moyenne")

    def test_le_profil_deplie_ne_repete_aucune_etiquette(self):
        projet = self.projet("Plateforme web d'offres de stage avec Django : dépôt de CV, suivi des candidatures, mise en relation des candidats et des recruteurs, plan de carrière, paiement en ligne, messagerie, intelligence artificielle, système de recommandation, cybersécurité et analyse de données.")
        page = self.client.get(self.url("recommandations", projet))
        attendues = [e["libelle"] for e in [*page.context["profil"].domaines, *page.context["besoins"], *page.context["competences"], *page.context["profil"].technologies]]
        for liste in ("besoins", "competences"):
            self.assertGreater(len(page.context[liste]), 3, page.context[liste])
        for libelle in attendues:
            self.assertContains(page, f"<span>{escape(libelle)}</span>", count=1)

    def test_relation_inconnue_projet_vague_ou_d_un_autre(self):
        projet = self.projet("Une plateforme innovante.")
        for code in ("fournisseur", "CLIENT"):
            self.assertEqual(self.client.get(f"{self.url('recommandations', projet)}{code}/").status_code, 404)
        self.assertRedirects(self.relation(projet, reco.CLIENT), self.url("recommandations", projet))
        autre = self.projet("Les étudiants suivent des cours en ligne.", proprietaire=User.objects.create_user("autre", "autre@example.com", "MotDePasse!123"))
        self.assertEqual(self.relation(autre, reco.CLIENT).status_code, 404)

    def test_fiche_explique_la_recommandation(self):
        e = organisation("Jobix", "Site d'emploi : offres de stage, dépôt de CV et suivi des candidatures.", secteur="Recrutement en ligne")
        projet = self.projet("Plateforme web d'offres de stage : dépôt de CV et suivi des candidatures pour les recruteurs.")
        adresse = reverse("entreprise:entreprise_detail", args=[e.pk])
        page = self.client.get(adresse, {"projet": projet.pk, "relation": "concurrent"})
        attendue = next(x for x in reco.recommander(projet).par_categorie[reco.CONCURRENT] if x.entreprise == e)
        self.assertEqual((page.context["reco"].categorie, page.context["reco"].score, page.context["reco"].force), (reco.CONCURRENT, attendue.score, attendue.force))
        self.assertContains(page, "Pourquoi cette recommandation ?")
        self.assertContains(page, f"Correspondance {attendue.force}")
        titres = [r["titre"] for r in page.context["reco"].raisons]
        self.assertEqual((len(titres), sum(len(r["valeurs"]) for r in page.context["reco"].raisons)), (len(set(titres)), len(attendue.motifs)))     # regroupées, aucune perdue
        self.assertIsNotNone(self.client.get(adresse, {"projet": projet.pk, "relation": "<x>"}).context["reco"])      # relation inconnue : la meilleure
        self.assertNotContains(self.client.get(adresse), "Pourquoi cette recommandation ?")

    def test_initiales(self):
        for nom, attendu in (("Sofrecom Tunisie", "ST"), ("GOMYCODE", "GO"), ("Institut Supérieur d'Informatique de Mahdia", "IS"), ("Think-it", "TH"), ("3S", "3S"), ("!!", "")):
            self.assertEqual(Entreprise(nom=nom).initiales, attendu, nom)

    def test_filtres_et_tri(self):
        texte = "Site d'emploi : offres de stage, dépôt de CV et suivi des candidatures."
        zeta = organisation("Zeta", texte, secteur="Recrutement en ligne")
        organisation("Alpha", texte, secteur="Emploi", pays="FR", statut_verification="NON_VERIFIEE")
        SourceEntreprise.objects.create(entreprise=zeta, source="startup_tunisia", champs={}, date_collecte=timezone.now())
        projet = self.projet("Plateforme web d'offres de stage : dépôt de CV et suivi des candidatures pour les recruteurs.")

        def noms(**criteres):
            c = self.relation(projet, reco.CONCURRENT, **criteres).context
            return [x.entreprise.nom for x in [*c["premieres"], *c["suivantes"], *c["faibles"]]]
        self.assertEqual(set(noms()), {"Zeta", "Alpha"})
        self.assertEqual(noms(tri="nom"), ["Alpha", "Zeta"])
        self.assertEqual(noms(tri="-nom"), ["Zeta", "Alpha"])
        self.assertEqual(noms(tri="recent"), ["Zeta", "Alpha"])
        self.assertEqual(noms(pays="FR"), ["Alpha"])
        self.assertEqual(noms(secteur="Recrutement en ligne"), ["Zeta"])
        self.assertEqual(noms(identite="VERIFIEE"), ["Zeta"])
        self.assertEqual(set(noms(pays="<script>", force="999")), {"Zeta", "Alpha"})        # valeurs inconnues : ignorées
        self.assertContains(self.relation(projet, reco.CONCURRENT, pays="FR", identite="VERIFIEE"), "avec ces filtres")

    def test_fiche_separe_declare_et_deduit(self):
        e = organisation("Mixte", "Éditeur de logiciels de gestion pour les petites entreprises tunisiennes.", [("Paiement en ligne", DECLAREE, "Nous vendons une solution de paiement."),
                                                                                                                  ("Machine learning", DEDUITE, "Notre logiciel prédit les ventes.")])
        SourceEntreprise.objects.create(entreprise=e, source="startup_tunisia", url="https://exemple.tn/", champs={"description": e.description, "nom": e.nom}, date_collecte=timezone.now())
        r = self.client.get(reverse("entreprise:entreprise_detail", args=[e.pk]))
        self.assertEqual(([c.libelle for c in r.context["declarees"]], [c.libelle for c in r.context["deduites"]]), (["Paiement en ligne"], ["Machine learning"]))
        self.assertContains(r, "Machine learning (à confirmer)")
        self.assertNotContains(r, "Paiement en ligne (à confirmer)")
        self.assertNotContains(r, "Origine des informations")
        self.assertNotContains(r, "<th>Source</th>")
        self.assertNotContains(r, "Déclarée, non vérifiée")
        self.assertContains(r, e.description, count=1)
        self.assertEqual((r.context["identite"]["libelle"], r.context["informations"]["libelle"]), ("vérifiée", "détaillées"))
        self.assertContains(r, "pas vérifiées une par une")
        self.assertNotContains(r, "Source :")
        self.assertNotContains(r, "Confiance")

    def test_identite_et_informations_separees(self):
        sources = [mock.Mock(date_collecte=timezone.now())]
        longue = "Éditeur de logiciels de gestion pour les petites entreprises tunisiennes."
        juger = lambda e, sources=sources: (qualite.identite(e)["libelle"], qualite.informations(e, list(e.capacites.all()), sources)["libelle"])
        # Une identité vérifiée sans service connu ne donne jamais une fiche « détaillée »
        self.assertEqual(juger(organisation("Vérifiée", longue)), ("vérifiée", "partielles"))
        self.assertEqual(juger(organisation("Vide", "entreprise")), ("vérifiée", "très limitées"))
        self.assertEqual(juger(organisation("Déduite", longue, [("Machine learning", DEDUITE, "")])), ("vérifiée", "partielles"))
        # Et une fiche détaillée ne rend pas l'identité vérifiée
        self.assertEqual(juger(organisation("Inconnue", longue, [("Paiement en ligne", DECLAREE, "")], statut_verification="NON_VERIFIEE")), ("non vérifiée", "détaillées"))
        self.assertEqual(juger(organisation("Ancienne", "", statut_verification="ANCIENNE"), []), ("à confirmer", "très limitées"))

    def test_informations_attendues_selon_le_type(self):
        sources = [mock.Mock(date_collecte=timezone.now())]
        fonds = organisation("Fonds", "Fonds qui investit dans les jeunes entreprises technologiques en Tunisie.", type_organisation="INVESTISSEUR")
        i = qualite.informations(fonds, [], sources)
        self.assertEqual(i["libelle"], "détaillées")
        self.assertFalse(any("service" in m for m in i["manques"]))
        ecole = organisation("Faculté de médecine", "", type_organisation="ENSEIGNEMENT")
        self.assertEqual(qualite.informations(ecole, [], sources)["libelle"], "partielles")

    def test_retour_au_projet_seulement_s_il_est_a_l_utilisateur(self):
        e, mien = organisation("Fiche", "Texte."), self.projet("Description.", "Mon projet")
        autre = self.projet("Description.", "Projet secret", proprietaire=User.objects.create_user("autre", "autre@example.com", "MotDePasse!123"))
        adresse = reverse("entreprise:entreprise_detail", args=[e.pk])
        self.assertContains(self.client.get(f"{adresse}?projet={mien.pk}"), "Recommandations pour Mon projet")
        for valeur in (autre.pk, "abc", "9" * 40, "²"):
            self.assertNotContains(self.client.get(adresse, {"projet": valeur}), "Recommandations pour")

    def test_menu_client_mene_au_choix_du_projet(self):
        self.projet("Description.", "Mon projet")
        page = self.client.get(reverse("entreprise:recommandations_projets"))
        self.assertContains(page, "Mon projet")
        self.assertContains(page, f'href="{reverse("entreprise:recommandations_projets")}" class="nav-link active"')
