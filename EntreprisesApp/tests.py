from io import StringIO

from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from Projet_App.models import Projet
from UtilisateursApp.models import User

from . import correspondance, normalisation
from .doublons import CERTAIN, PROBABLE, comparer, detecter
from .fiches import Fiche, FicheInvalide
from .fusion import FusionImpossible, fusionner, integrer
from .models import CapaciteEntreprise, Entreprise, SourceEntreprise

# Données fictives, réservées aux tests automatiques
DONNEES = {
    "nom": "TechCorp",
    "type_organisation": "ENTREPRISE",
    "secteur": "Informatique",
    "pays": "TN",
    "ville": "Tunis",
    "description": "",
    "site_web": "https://techcorp.example.com",
    "statut_verification": "NON_VERIFIEE",
    "technologies": "Python, Django, SQL",
}


def creer(technologies=("Python", "Django", "SQL"), **champs):
    champs = {"nom": "TechCorp", "secteur": "Informatique", "pays": "TN", "ville": "Tunis", **champs}
    e = Entreprise.objects.create(**champs)
    for t in technologies:
        CapaciteEntreprise.objects.create(entreprise=e, type_capacite="TECHNOLOGIE", libelle=t)
    return e


class EntrepriseCrudTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin1', 'admin1@gmail.com', 'MotDePasse!123', role='ADMIN')
        self.client_user = User.objects.create_user('cli1', 'cli1@gmail.com', 'MotDePasse!123', role='USER')
        self.client.force_login(self.admin)

    # ---- Ajouter
    def test_ajouter_valide(self):
        r = self.client.post(reverse('entreprise:entreprise_create'), DONNEES)
        self.assertRedirects(r, reverse('entreprise:entreprise_list'))
        self.assertEqual(Entreprise.objects.count(), 1)

    def test_ajouter_nom_vide_refuse(self):
        r = self.client.post(reverse('entreprise:entreprise_create'), {**DONNEES, "nom": ""})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Entreprise.objects.count(), 0)

    def test_nom_unique(self):
        creer()
        r = self.client.post(reverse('entreprise:entreprise_create'), DONNEES)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Entreprise.objects.count(), 1)

    def test_site_web_invalide_refuse(self):
        r = self.client.post(reverse('entreprise:entreprise_create'), {**DONNEES, "site_web": "pas-un-lien"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Entreprise.objects.count(), 0)

    # ---- Afficher
    def test_liste_vide_et_remplie(self):
        r = self.client.get(reverse('entreprise:entreprise_list'))
        self.assertContains(r, 'Aucune entreprise')
        creer()
        r = self.client.get(reverse('entreprise:entreprise_list'))
        self.assertContains(r, 'TechCorp')
        self.assertContains(r, 'data-confirm=')       # fenêtre de confirmation de base.html

    def test_detail_et_404(self):
        e = creer()
        self.assertContains(self.client.get(reverse('entreprise:entreprise_detail', args=[e.pk])), 'Django')
        self.assertEqual(self.client.get(reverse('entreprise:entreprise_detail', args=[999])).status_code, 404)

    # ---- Modifier
    def test_modifier(self):
        e = creer()
        r = self.client.get(reverse('entreprise:entreprise_update', args=[e.pk]))
        self.assertContains(r, 'TechCorp')            # formulaire pré-rempli
        r = self.client.post(reverse('entreprise:entreprise_update', args=[e.pk]), {**DONNEES, "ville": "Sfax"})
        self.assertRedirects(r, reverse('entreprise:entreprise_list'))
        e.refresh_from_db()
        self.assertEqual(e.ville, "Sfax")

    def test_modifier_sans_changer_le_nom_est_accepte(self):
        e = creer()
        r = self.client.post(reverse('entreprise:entreprise_update', args=[e.pk]), DONNEES)
        self.assertRedirects(r, reverse('entreprise:entreprise_list'))

    # ---- Supprimer
    def test_supprimer_page_confirmation_puis_post(self):
        e = creer()
        url = reverse('entreprise:entreprise_delete', args=[e.pk])
        self.assertContains(self.client.get(url), 'Oui, supprimer')
        self.assertEqual(Entreprise.objects.count(), 1)   # un simple GET ne supprime rien
        self.assertRedirects(self.client.post(url), reverse('entreprise:entreprise_list'))
        self.assertEqual(Entreprise.objects.count(), 0)

    def test_supprimer_inexistant_404(self):
        self.assertEqual(self.client.post(reverse('entreprise:entreprise_delete', args=[999])).status_code, 404)

    # ---- Accès
    def test_visiteur_redirige_vers_connexion(self):
        self.client.logout()
        e = creer()
        for nom, args in [('entreprise_list', []), ('entreprise_detail', [e.pk]),
                          ('entreprise_create', []), ('entreprise_update', [e.pk]), ('entreprise_delete', [e.pk])]:
            for methode in (self.client.get, self.client.post):
                r = methode(reverse(f'entreprise:{nom}', args=args))
                self.assertEqual(r.status_code, 302, nom)
                self.assertIn(reverse('utilisateur:login'), r.url, nom)
        self.assertEqual(Entreprise.objects.count(), 1)

    def test_client_consulte_liste_et_fiche(self):
        # Un client consulte la liste, la recherche et la fiche, sans aucune action de gestion.
        self.client.force_login(self.client_user)
        e = creer()
        gestion = [reverse('entreprise:entreprise_create'), reverse('entreprise:entreprise_update', args=[e.pk]),
                   reverse('entreprise:entreprise_delete', args=[e.pk])]
        r = self.client.get(reverse('entreprise:entreprise_list'), {"capacite": "Python"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'href="%s"' % reverse('entreprise:entreprise_detail', args=[e.pk]))
        r_fiche = self.client.get(reverse('entreprise:entreprise_detail', args=[e.pk]))
        self.assertEqual(r_fiche.status_code, 200)
        self.assertContains(r_fiche, 'Django')
        for reponse in (r, r_fiche):
            for url in gestion:
                self.assertNotContains(reponse, url)
        self.assertEqual(self.client.get(reverse('entreprise:entreprise_detail', args=[999])).status_code, 404)

    def test_client_non_admin_refuse(self):
        # Accès direct aux URL de gestion (GET et POST) : refusé, aucune donnée modifiée.
        self.client.force_login(self.client_user)
        e = creer()
        for nom, args in [('entreprise_create', []), ('entreprise_update', [e.pk]), ('entreprise_delete', [e.pk])]:
            url = reverse(f'entreprise:{nom}', args=args)
            self.assertEqual(self.client.get(url).status_code, 403, nom)
            self.assertEqual(self.client.post(url, {**DONNEES, "nom": "Piratée"}).status_code, 403, nom)
        self.assertEqual(Entreprise.objects.count(), 1)
        e.refresh_from_db()
        self.assertEqual(e.nom, "TechCorp")

    def test_admin_voit_les_actions_sur_la_fiche(self):
        e = creer()
        r = self.client.get(reverse('entreprise:entreprise_detail', args=[e.pk]))
        self.assertContains(r, reverse('entreprise:entreprise_update', args=[e.pk]))
        self.assertContains(r, reverse('entreprise:entreprise_delete', args=[e.pk]))

    # ---- Menu
    def test_navigation_admin_et_client(self):
        lien = 'href="%s"' % reverse('entreprise:entreprise_list')
        # Admin : lien « Entreprises » du menu Gestion (une seule fois)
        r = self.client.get(reverse('utilisateur:dashboard'))
        self.assertContains(r, lien, count=1)
        self.assertNotContains(r, 'Les organisations qui correspondent')
        self.assertContains(self.client.get(reverse('dashboard')), lien, count=1)   # tableau de bord des projets
        # Client : lien « Recommandations » (choix du projet) du menu latéral (toutes les pages) + carte du tableau de bord
        lien = 'href="%s"' % reverse('entreprise:recommandations_projets')
        self.client.force_login(self.client_user)
        r = self.client.get(reverse('utilisateur:dashboard'))
        self.assertContains(r, lien, count=2)                     # menu latéral + carte
        self.assertContains(r, 'Les organisations qui correspondent')
        self.assertNotContains(r, reverse('utilisateur:utilisateur_list'))
        r = self.client.get(reverse('dashboard'))                 # /tableau-de-bord/ (Projet_App) : menu latéral
        self.assertContains(r, lien, count=1)
        self.assertContains(r, '<span class="nav-text">Recommandations</span>')   # même forme que les autres liens (icône + texte)
        r = self.client.get(reverse('entreprise:entreprise_list'))
        self.assertContains(r, 'class="nav-link active" title="Recommandations"')   # lien actif sur la page

# =====================================================================================
# Recommandation avancée (US 14 à 18)


class NormalisationEtCorrespondanceTests(SimpleTestCase):
    def test_normalisation_casse_accents_pluriels(self):
        self.assertEqual(correspondance.normaliser("  RÉSEAUX  "), "reseau")
        self.assertEqual(correspondance.normaliser("Bases de Données"), "base de donnee")
        self.assertEqual(correspondance.normaliser("Sécurité-Informatique"), "securite informatique")
        self.assertEqual(correspondance.normaliser("C++"), "c++")
        self.assertEqual(correspondance.normaliser("Node.js"), "node.js")
        self.assertEqual(correspondance.normaliser("AWS"), "aws")                     # mot court : pas de « pluriel »
        self.assertEqual(correspondance.normaliser(""), "")

    def test_correspondance_exacte(self):
        self.assertEqual(correspondance.comparer("python", "Python"), correspondance.EXACTE)
        self.assertEqual(correspondance.comparer("Bases de données", "base de donnée"), correspondance.EXACTE)

    def test_correspondance_synonyme(self):
        self.assertEqual(correspondance.comparer("JS", "JavaScript"), correspondance.SYNONYME)
        self.assertEqual(correspondance.comparer("Postgres", "PostgreSQL"), correspondance.SYNONYME)
        self.assertEqual(correspondance.comparer("IA", "Intelligence Artificielle"), correspondance.SYNONYME)
        self.assertEqual(correspondance.comparer("K8s", "kubernetes"), correspondance.SYNONYME)

    def test_correspondance_liee_et_symetrique(self):
        self.assertEqual(correspondance.comparer("Django", "Python"), correspondance.LIEE)
        self.assertEqual(correspondance.comparer("Python", "Django"), correspondance.LIEE)
        self.assertEqual(correspondance.comparer("ReactJS", "JS"), correspondance.LIEE)   # via synonymes des deux côtés

    def test_correspondance_partielle(self):
        self.assertEqual(correspondance.comparer("Kubern", "Kubernetes"), correspondance.PARTIELLE)
        self.assertEqual(correspondance.comparer("Excel avancé", "Excel"), correspondance.PARTIELLE)
        # « Postgre » se normalise comme « Postgres » (pluriel retiré) : synonyme de PostgreSQL
        self.assertEqual(correspondance.comparer("Postgre", "PostgreSQL"), correspondance.SYNONYME)
        self.assertEqual(correspondance.comparer("Analyse financière", "Analyse de risques"), correspondance.PARTIELLE)

    def test_pas_de_fausse_correspondance(self):
        self.assertIsNone(correspondance.comparer("Java", "JavaScript"))
        self.assertIsNone(correspondance.comparer("Cobol", "Python"))      # 16.5 compétence inconnue
        self.assertIsNone(correspondance.comparer("", "Python"))

    def test_poids_differents_selon_le_type(self):
        n = correspondance.NOTES_CORRESPONDANCE
        self.assertGreater(n[correspondance.EXACTE], n[correspondance.SYNONYME])
        self.assertGreater(n[correspondance.SYNONYME], n[correspondance.LIEE])
        self.assertGreater(n[correspondance.LIEE], n[correspondance.PARTIELLE])
        self.assertGreater(n[correspondance.PARTIELLE], 0)

    def test_dictionnaire_synonymes_charge(self):
        self.assertEqual(correspondance.canonique(correspondance.normaliser("ECMAScript")), correspondance.normaliser("JavaScript"))


LEI_A, LEI_B = "529900T8BM49AURSDO55", "213800WSGIIZCXF1P572"      # clés de contrôle valides


def fiche(source="wikidata", identifiant="Q1", capacites=(), autres_noms=(), **champs):
    return Fiche(source=source, identifiant_externe=identifiant, capacites=list(capacites), autres_noms=list(autres_noms),
                 champs={"nom": "TechCorp", "pays": "TN", **champs})


class MiseEnFormeTests(SimpleTestCase):
    def test_noms_et_formes_juridiques(self):
        for nom, attendu in {
            "STE Telnet S.A.": ("telnet", {"sa"}), "TELNET": ("telnet", set()), "S.A.R.L. Alpha": ("alpha", {"sarl"}),
            "Acme Limited": ("acme", {"ltd"}), "Société Générale": ("societe generale", set()),
            "Société Tunisienne de Banque": ("tunisienne de banque", set()), "SA": ("sa", set()),
            "Leasing & Factoring": ("leasing et factoring", set()), "Leasing and Factoring": ("leasing et factoring", set()), "شركة تونس": ("شركة تونس", set()),
        }.items():
            self.assertEqual(normalisation.analyser_nom(nom), attendu, nom)

    def test_pays(self):
        for texte, code in {"tn": "TN", "Tunisie": "TN", "TUNISIA": "TN", "UK": "GB", "États-Unis": "US", "تونس": "TN",
                            "Atlantide": "", "": "", None: ""}.items():
            self.assertEqual(normalisation.code_pays(texte), code, texte)

    def test_adresses_web(self):
        self.assertEqual(normalisation.url("WWW.Exemple.com/"), "https://www.exemple.com")
        self.assertEqual(normalisation.url("http://exemple.com/A?b=1#c"), "http://exemple.com/A?b=1")
        for invalide in ("", None, "contact@exemple.com", "javascript:alert(1)", "pas un lien", "http://[1", "ftp://exemple.com"):
            self.assertEqual(normalisation.url(invalide), "", invalide)
        self.assertEqual(normalisation.domaine("https://www.exemple.com/fr"), "exemple.com")
        self.assertEqual(normalisation.domaine("https://fr-fr.facebook.com/exemple"), "")      # site partagé

    def test_identifiants(self):
        self.assertEqual(normalisation.lei(LEI_A.lower()), LEI_A)
        self.assertEqual(normalisation.lei(LEI_A[:-1] + "6"), "")                              # clé de contrôle fausse
        self.assertEqual(normalisation.wikidata_id("http://www.wikidata.org/entity/Q42"), "Q42")
        self.assertEqual(normalisation.ror_id("https://ror.org/024mpte60"), "024mpte60")
        self.assertEqual((normalisation.wikidata_id("P42"), normalisation.ror_id("x")), ("", ""))

    def test_fiche_valeur_invalide_videe_et_signalee(self):
        f = fiche(pays="Atlantide", site_web="pas un lien", ville="TUNIS", secteur="", lei="123")
        self.assertEqual(f.champs, {"nom": "TechCorp", "ville": "Tunis"})
        self.assertEqual(len(f.avertissements), 3)                                             # secteur vide : normal

    def test_fiche_refusee(self):
        for mauvaise in ({"nom": " "}, {"nom": "!!!"}, {"inconnu": "x"}):
            with self.assertRaises(FicheInvalide):
                fiche(**mauvaise)
        with self.assertRaises(FicheInvalide):
            fiche(source="ailleurs")


class ComparaisonTests(SimpleTestCase):
    def niveau(self, a, b):
        aller, retour = comparer(fiche(**a), fiche(**b)), comparer(fiche(**b), fiche(**a))
        self.assertEqual(aller, retour)                                                        # l'ordre ne compte pas
        return aller and aller.niveau

    def test_certains(self):
        self.assertEqual(self.niveau({"nom": "ABC", "lei": LEI_A}, {"nom": "Autre", "lei": LEI_A}), CERTAIN)
        self.assertEqual(self.niveau({"nom": "STE Telnet SA"}, {"nom": "TELNET"}), CERTAIN)
        self.assertEqual(self.niveau({"site_web": "a.tn", "pays": ""}, {"site_web": "http://www.a.tn/fr"}), CERTAIN)

    def test_probables_jamais_fusionnes(self):
        self.assertEqual(self.niveau({"nom": "Alpha SA"}, {"nom": "Alpha SARL"}), PROBABLE)
        self.assertEqual(self.niveau({"ville": "Tunis"}, {"ville": "Sfax"}), PROBABLE)
        self.assertEqual(self.niveau({"site_web": "a.tn"}, {"site_web": "b.tn"}), PROBABLE)
        self.assertEqual(self.niveau({"pays": ""}, {}), PROBABLE)
        self.assertEqual(self.niveau({"nom": "Groupe", "site_web": "a.tn"}, {"nom": "Filiale", "site_web": "a.tn"}), PROBABLE)
        self.assertEqual(self.niveau({"lei": LEI_A, "wikidata_id": "Q1"}, {"lei": LEI_A, "wikidata_id": "Q2"}), PROBABLE)

    def test_organisations_differentes(self):
        self.assertIsNone(self.niveau({"lei": LEI_A}, {"lei": LEI_B}))
        self.assertIsNone(self.niveau({"pays": "TN", "site_web": "a.com"}, {"pays": "FR", "site_web": "a.com"}))   # filiales
        self.assertIsNone(self.niveau({"nom": "Alpha"}, {"nom": "Alpha Conseil"}))
        self.assertIsNone(self.niveau({"nom": "A", "site_web": "facebook.com/a"}, {"nom": "B", "site_web": "facebook.com/b"}))


class IntegrationFicheTests(TestCase):
    def test_reimport_identique_ne_change_rien(self):
        self.assertEqual(integrer(fiche(ville="Tunis")).action, "créée")
        r = integrer(fiche(ville="Tunis"))
        self.assertEqual((r.action, Entreprise.objects.count(), SourceEntreprise.objects.count()), ("inchangée", 1, 1))

    def test_sources_complementaires_et_priorite(self):
        integrer(fiche(wikidata_id="Q1", lei=LEI_A, secteur="Banque", ville="Sfax"))
        r = integrer(fiche("gleif", LEI_A, nom="TECHCORP SA", lei=LEI_A, ville="Tunis"))
        e = r.entreprise
        self.assertEqual(r.action, "mise à jour")
        # Ville : GLEIF l'emporte ; nom usuel : Wikidata ; secteur : seule Wikidata le connaît
        self.assertEqual((e.nom, e.ville, e.secteur, e.autres_noms), ("TechCorp", "Tunis", "Banque", ["TECHCORP SA"]))
        self.assertEqual(e.sources.get(source="wikidata").champs["ville"], "Sfax")             # rien n'est perdu

    def test_l_ordre_des_imports_ne_change_pas_le_resultat(self):
        fiches = [lambda: fiche(lei=LEI_A, ville="Sfax"), lambda: fiche("gleif", LEI_A, nom="TECHCORP SA", lei=LEI_A, ville="Tunis")]
        etats = []
        for ordre in (fiches, fiches[::-1]):
            Entreprise.objects.all().delete()
            for f in ordre:
                integrer(f())
            e = Entreprise.objects.get()
            etats.append((e.nom, e.ville, e.lei, e.autres_noms))
        self.assertEqual(*etats)

    def test_valeur_retiree_par_la_source(self):
        integrer(fiche(secteur="Banque", ville="Tunis", capacites=[{"type": "SERVICE", "libelle": "Conseil"}]))
        e = integrer(fiche(ville="Tunis")).entreprise
        self.assertEqual((e.secteur, e.ville, e.capacites.count()), ("", "Tunis", 0))

    def test_capacite_meilleure_preuve_puis_repli(self):
        cap = lambda preuve: [{"type": "TECHNOLOGIE", "libelle": "JS", "preuve": preuve}]
        integrer(fiche(lei=LEI_A, capacites=cap("DEDUITE")))
        e = integrer(fiche("gleif", LEI_A, lei=LEI_A, capacites=cap("VERIFIEE"))).entreprise
        self.assertEqual((e.capacites.get().preuve, e.capacites.get().source.source), ("VERIFIEE", "gleif"))
        integrer(fiche("gleif", LEI_A, lei=LEI_A))
        self.assertEqual((e.capacites.get().preuve, e.capacites.get().source.source), ("DEDUITE", "wikidata"))

    def test_doublon_probable_garde_deux_fiches_et_le_signale(self):
        integrer(fiche(nom="Alpha SA"))
        r = integrer(fiche("gleif", "L2", nom="Alpha SARL"))
        self.assertEqual((r.action, Entreprise.objects.count(), len(r.a_verifier)), ("créée", 2, 1))

    def test_conflits_sans_ecriture(self):
        integrer(fiche(ville="Tunis"))
        r = integrer(fiche("data_gov_tn", "7", ville="Sfax"))                                  # même nom exact, autre ville
        self.assertEqual((r.action, Entreprise.objects.count(), SourceEntreprise.objects.count()), ("conflit", 1, 1))
        integrer(fiche(identifiant="Q2", nom="Beta", lei=LEI_A))
        r = integrer(fiche(identifiant="Q1", ville="Tunis", lei=LEI_A))                        # LEI d'une autre entreprise
        self.assertEqual(r.action, "conflit")
        self.assertEqual(Entreprise.objects.get(nom="TechCorp").lei, "")

    def test_la_correction_d_un_administrateur_survit_aux_imports(self):
        caps = [{"type": "TECHNOLOGIE", "libelle": "Python"}, {"type": "TECHNOLOGIE", "libelle": "Cobol"}]
        e = integrer(fiche(ville="Sfax", site_web="https://faux.example.com", capacites=caps)).entreprise
        self.client.force_login(User.objects.create_superuser("chef", "chef@gmail.com", "MotDePasse!123"))
        r = self.client.post(reverse("entreprise:entreprise_update", args=[e.pk]), {
            "nom": "TechCorp", "pays": "TN", "ville": "Tunis", "site_web": "", "technologies": "Python",
            "statut_verification": "NON_VERIFIEE"})
        self.assertEqual(r.status_code, 302)
        integrer(fiche(ville="Sousse", site_web="https://faux.example.com", capacites=caps))   # nouvel import
        e.refresh_from_db()
        self.assertEqual((e.ville, e.site_web), ("Tunis", ""))
        self.assertEqual([c.libelle for c in e.capacites.all()], ["Python"])


    def test_correction_dans_l_admin_django_conservee(self):
        e = integrer(fiche(ville="Sfax")).entreprise
        self.client.force_login(User.objects.create_superuser("chef", "chef@gmail.com", "MotDePasse!123"))
        vides = {f"{p}-{c}": 0 for p in ("sources", "capacites") for c in ("TOTAL_FORMS", "INITIAL_FORMS")}
        r = self.client.post(reverse("admin:EntreprisesApp_entreprise_change", args=[e.pk]),
                             {"nom": "TechCorp", "pays": "TN", "ville": "Tunis", "statut_verification": "NON_VERIFIEE", **vides})
        self.assertEqual(r.status_code, 302)
        integrer(fiche(ville="Sousse"))
        e.refresh_from_db()
        self.assertEqual(e.ville, "Tunis")


class FusionTests(TestCase):
    def setUp(self):
        self.a = integrer(fiche(identifiant="Q1", nom="Alpha SA", ville="Tunis")).entreprise
        self.b = integrer(fiche("gleif", LEI_A, nom="Alpha SARL", lei=LEI_A, adresse="1 rue X",
                                capacites=[{"type": "SERVICE", "libelle": "Conseil"}])).entreprise

    def lancer(self, commande, *args):
        sortie = StringIO()
        call_command(commande, *args, stdout=sortie)
        return sortie.getvalue()

    def test_fusion_conserve_tout(self):
        e = fusionner(self.a, self.b)
        e.refresh_from_db()
        self.assertEqual(Entreprise.objects.get(), e)
        self.assertEqual((e.nom, e.ville, e.lei, e.adresse), ("Alpha SA", "Tunis", LEI_A, "1 rue X"))
        self.assertEqual(e.autres_noms, ["Alpha SARL"])
        self.assertEqual({s.source for s in e.sources.all()}, {"wikidata", "gleif"})
        self.assertEqual(e.capacites.get().source.source, "gleif")

    def test_fusion_de_deux_saisies_manuelles(self):
        a, b = (integrer(fiche("saisie_manuelle", "", nom=nom, ville=ville)).entreprise for nom, ville in (("Un", "Tunis"), ("Deux", "Sfax")))
        fusionner(a, b)
        a.refresh_from_db()
        self.assertEqual((a.ville, a.autres_noms, a.sources.count()), ("Tunis", ["Deux"], 1))

    def test_fusion_refusee_si_identifiants_differents(self):
        self.a.lei = LEI_B
        self.a.save()
        with self.assertRaises(FusionImpossible):
            fusionner(self.a, self.b)
        with self.assertRaises(FusionImpossible):
            fusionner(self.a, self.a)
        self.assertEqual(Entreprise.objects.count(), 2)

    def test_commandes(self):
        self.assertIn("[probable]", self.lancer("detecter_doublons"))
        self.assertIn("Fusion prévue", self.lancer("fusionner_entreprises", self.a.pk, self.b.pk))
        self.assertEqual(Entreprise.objects.count(), 2)                                        # simulation
        self.assertIn("Fusion faite", self.lancer("fusionner_entreprises", self.a.pk, self.b.pk, "--confirmer"))
        self.assertIn("0 doublon(s)", self.lancer("detecter_doublons"))
        with self.assertRaises(CommandError):
            self.lancer("fusionner_entreprises", self.a.pk, 9999)

    def test_detection_sans_requete_par_paire(self):
        for i in range(30):
            Entreprise.objects.create(nom=f"Gamma {i}", site_web="https://gamma.example.com")
        with self.assertNumQueries(1):
            self.assertEqual(len(detecter()), 30 * 29 // 2 + 1)


class ModeleTests(TestCase):
    def test_seul_le_nom_est_obligatoire(self):
        e = Entreprise(nom="Organisation peu documentée")
        e.full_clean()
        e.save()
        self.assertEqual((e.lieu, e.statut_verification), ("", "NON_VERIFIEE"))
        self.assertContains(self._fiche(e), "Activité non renseignée")

    def _fiche(self, e):
        self.client.force_login(User.objects.create_user("lecteur", "lecteur@gmail.com", "MotDePasse!123", role="USER"))
        return self.client.get(e.get_absolute_url())

    def test_ancien_concept_retire(self):
        champs = {f.name for f in Entreprise._meta.get_fields()}
        self.assertFalse(champs & {"type_opportunite", "competences", "localisation"})
        # La relation avec un projet se calcule : elle n'est jamais un attribut de l'entreprise
        self.assertFalse(champs & {"relation", "type_relation", "score"})

    def test_homonymes_acceptes_dans_deux_pays_seulement(self):
        creer(pays="TN")
        creer(pays="FR")
        with self.assertRaises(IntegrityError), transaction.atomic():
            creer(pays="TN")

    def test_identifiants_uniques_seulement_si_connus(self):
        for champ in ("lei", "wikidata_id", "ror_id"):
            Entreprise.objects.create(nom=f"A {champ}")
            Entreprise.objects.create(nom=f"B {champ}")                     # deux identifiants vides : accepté
            Entreprise.objects.create(nom=f"C {champ}", **{champ: "X1"})
            with self.assertRaises(IntegrityError), transaction.atomic():
                Entreprise.objects.create(nom=f"D {champ}", **{champ: "X1"})

    def test_nom_normalise_garde_l_arabe_et_suit_les_modifications(self):
        e = Entreprise.objects.create(nom="Société Générale")
        self.assertEqual(e.nom_normalise, "societe generale")
        e.nom = "شركة تونس"
        e.save(update_fields=["nom"])
        e.refresh_from_db()
        self.assertEqual(e.nom_normalise, "شركة تونس")

    def test_capacite_synonyme_refusee_en_double(self):
        e = creer(technologies=["JavaScript"])
        with self.assertRaises(IntegrityError), transaction.atomic():
            CapaciteEntreprise.objects.create(entreprise=e, type_capacite="TECHNOLOGIE", libelle="JS")

    def test_supprimer_une_source_conserve_la_capacite(self):
        e = creer(technologies=[])
        s = SourceEntreprise.objects.create(entreprise=e, source="wikidata", identifiant_externe="Q1", date_collecte=timezone.now())
        c = CapaciteEntreprise.objects.create(entreprise=e, type_capacite="SERVICE", libelle="Conseil", source=s)
        s.delete()
        c.refresh_from_db()
        self.assertIsNone(c.source)


class FormulaireTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("chef", "chef@gmail.com", "MotDePasse!123"))
        self.url = reverse("entreprise:entreprise_create")

    def test_nom_seul_suffit(self):
        self.assertRedirects(self.client.post(self.url, {"nom": "Minimale", "statut_verification": "NON_VERIFIEE"}),
                             reverse("entreprise:entreprise_list"))

    def test_provenance_enregistree(self):
        self.client.post(self.url, {**DONNEES, "source_url": "https://techcorp.example.com/a-propos"})
        e = Entreprise.objects.get()
        s = e.sources.get()
        self.assertEqual((s.source, s.url), ("saisie_manuelle", "https://techcorp.example.com/a-propos"))
        self.assertEqual(s.champs["ville"], "Tunis")
        self.assertNotIn("description", s.champs)                           # champ vide : rien n'est attribué à la source
        self.assertEqual({(c.preuve, c.source_id) for c in e.capacites.all()}, {("DECLAREE", s.pk)})

    def test_fiche_verifiee_exige_une_page_consultee(self):
        r = self.client.post(self.url, {**DONNEES, "statut_verification": "VERIFIEE"})
        self.assertContains(r, "Indiquez la page consultée")
        self.client.post(self.url, {**DONNEES, "statut_verification": "VERIFIEE", "source_url": "https://techcorp.example.com"})
        self.assertIsNotNone(Entreprise.objects.get().date_verification)

    def test_modifier_conserve_l_origine_des_capacites_importees(self):
        e = integrer(fiche(capacites=[{"type": "TECHNOLOGIE", "libelle": "Python", "preuve": "VERIFIEE"},
                                      {"type": "PRODUIT", "libelle": "Logiciel X"}])).entreprise
        self.client.post(reverse("entreprise:entreprise_update", args=[e.pk]), {**DONNEES, "technologies": "Python, Django"})
        origines = {c.libelle: (c.preuve, c.source.source) for c in e.capacites.all()}
        self.assertEqual(origines, {"Python": ("VERIFIEE", "wikidata"), "Django": ("DECLAREE", "saisie_manuelle"),
                                    "Logiciel X": ("DECLAREE", "wikidata")})

    def test_doublon_a_la_casse_et_aux_accents_pres(self):
        creer(nom="Société Générale")
        r = self.client.post(self.url, {**DONNEES, "nom": "SOCIETE GENERALE"})
        self.assertContains(r, "Une entreprise porte déjà ce nom dans ce pays.")
        self.client.post(self.url, {**DONNEES, "nom": "SOCIETE GENERALE", "pays": "FR"})
        self.assertEqual(Entreprise.objects.count(), 2)


class AnnuaireTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user("cli", "cli@gmail.com", "MotDePasse!123", role="USER"))
        creer(nom="Société Alpha", type_organisation="ENTREPRISE")
        creer(nom="Beta", technologies=["JavaScript"], secteur="Finance", pays="FR", ville="Paris")
        creer(nom="Gamma", technologies=[], secteur="", pays="", ville="", type_organisation="ENSEIGNEMENT")

    def noms(self, **criteres):
        r = self.client.get(reverse("entreprise:entreprise_list"), criteres)
        self.assertEqual(r.status_code, 200)
        return [e.nom for e in r.context["liste"]]

    def test_filtres(self):
        self.assertEqual(self.noms(), ["Beta", "Gamma", "Société Alpha"])
        self.assertEqual(self.noms(q="societe"), ["Société Alpha"])
        self.assertEqual(self.noms(pays="FR"), ["Beta"])
        self.assertEqual(self.noms(secteur="Finance"), ["Beta"])
        self.assertEqual(self.noms(type_organisation="ENSEIGNEMENT"), ["Gamma"])
        self.assertEqual(self.noms(capacite="js"), ["Beta"])                # synonyme
        self.assertEqual(self.noms(capacite="java"), [])                    # et non « javascript »
        self.assertEqual(self.noms(pays="FR", capacite="python"), [])       # les critères se combinent

    def test_critere_invalide_ou_ancien_ignore(self):
        self.assertEqual(len(self.noms(pays="ZZ")), 3)
        self.assertEqual(len(self.noms(type_opportunite="STAGE", score_min="80")), 3)

    def test_nombre_de_requetes_constant(self):
        url = reverse("entreprise:entreprise_list")
        avant = self._requetes(url)
        for i in range(5):
            creer(nom=f"Delta {i}")
        self.assertEqual(self._requetes(url), avant)

    def _requetes(self, url):
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as c:
            self.client.get(url)
        return len(c)


class PurgeDemoTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("demo_client", "demo.client.smartproject@gmail.com", "MotDePasse!123", role="USER")
        Projet.objects.create(nom="Projet du compte démo", proprietaire=self.user)
        creer(nom="Altis Data (démo)", description="[DÉMO] Entreprise fictive")
        creer(nom="Vraie (démo)", description="Une vraie entreprise")          # un seul des deux marqueurs
        creer(nom="Réelle", description="[DÉMO] cité dans une vraie description")
        creer(nom="TECHAI")

    def lancer(self, *args):
        sortie = StringIO()
        call_command("purger_entreprises_demo", *args, stdout=sortie)
        return sortie.getvalue()

    def test_sans_confirmation_rien_n_est_supprime(self):
        self.assertIn("1 entreprise(s) fictive(s) à supprimer, 3 conservée(s)", self.lancer())
        self.assertEqual(Entreprise.objects.count(), 4)

    def test_supprime_seulement_les_fictives_et_jamais_les_comptes(self):
        self.assertIn("1 entreprise(s) fictive(s) supprimée(s), 3 conservée(s)", self.lancer("--confirmer"))
        self.assertEqual(set(Entreprise.objects.values_list("nom", flat=True)), {"Vraie (démo)", "Réelle", "TECHAI"})
        self.assertTrue(Projet.objects.filter(proprietaire=self.user).exists())


class MigrationTests(TransactionTestCase):
    """Passage de l'ancien schéma au nouveau avec des données, puis retour."""

    ANCIEN, NOUVEAU = [("EntreprisesApp", "0002_profilrecommandation")], [("EntreprisesApp", "0006_cles_de_rapprochement")]

    def migrer(self, cible):
        executeur = MigrationExecutor(connection)
        executeur.migrate(cible)
        return MigrationExecutor(connection).loader.project_state(cible).apps

    def tearDown(self):
        self.migrer(MigrationExecutor(connection).loader.graph.leaf_nodes("EntreprisesApp"))

    def test_donnees_reprises_puis_restaurees(self):
        Ancienne = self.migrer(self.ANCIEN).get_model("EntreprisesApp", "Entreprise")
        Ancienne.objects.create(nom="Réelle", secteur="IA", competences="JS, JavaScript, Python", localisation="Tunis", type_opportunite="STAGE")
        Ancienne.objects.create(nom="X (démo)", secteur="IA", competences="SQL", localisation="Sfax", type_opportunite="EMPLOI",
                                description="[DÉMO] fictive")

        apps = self.migrer(self.NOUVEAU)
        reelle = apps.get_model("EntreprisesApp", "Entreprise").objects.get(nom="Réelle")
        self.assertEqual((reelle.nom_normalise, reelle.ville, reelle.pays), ("reelle", "Tunis", ""))
        self.assertEqual([c.libelle for c in reelle.capacites.order_by("pk")], ["JS", "Python"])      # synonyme fusionné
        self.assertEqual({c.preuve for c in reelle.capacites.all()}, {"DECLAREE"})
        self.assertEqual(reelle.sources.get().champs, {
            "nom": "Réelle", "secteur": "IA", "ville": "Tunis",
            "capacites": [{"type": "TECHNOLOGIE", "libelle": x, "preuve": "DECLAREE", "extrait": ""} for x in ("JS", "Python")]})
        self.assertEqual(reelle.cle_nom, "reelle")
        fictive = apps.get_model("EntreprisesApp", "Entreprise").objects.get(nom="X (démo)")
        self.assertFalse(fictive.sources.exists())                          # jamais présentée comme une donnée sourcée

        Ancienne = self.migrer(self.ANCIEN).get_model("EntreprisesApp", "Entreprise")
        e = Ancienne.objects.get(nom="Réelle")
        self.assertEqual((e.localisation, e.competences), ("Tunis", "JS, Python"))
