from django.test import TestCase
from django.urls import reverse

from UtilisateursApp.models import User

from .models import Entreprise

DONNEES = {
    "nom": "TechCorp",
    "secteur": "Informatique",
    "competences": "Python, Django, SQL",
    "localisation": "Tunis",
    "type_opportunite": "STAGE",
    "description": "",
    "site_web": "https://techcorp.example.com",
}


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
        Entreprise.objects.create(**DONNEES)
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
        Entreprise.objects.create(**DONNEES)
        r = self.client.get(reverse('entreprise:entreprise_list'))
        self.assertContains(r, 'TechCorp')
        self.assertContains(r, 'data-confirm=')       # fenêtre de confirmation de base.html

    def test_detail_et_404(self):
        e = Entreprise.objects.create(**DONNEES)
        self.assertContains(self.client.get(reverse('entreprise:entreprise_detail', args=[e.pk])), 'Django')
        self.assertEqual(self.client.get(reverse('entreprise:entreprise_detail', args=[999])).status_code, 404)

    # ---- Modifier
    def test_modifier(self):
        e = Entreprise.objects.create(**DONNEES)
        r = self.client.get(reverse('entreprise:entreprise_update', args=[e.pk]))
        self.assertContains(r, 'TechCorp')            # formulaire pré-rempli
        r = self.client.post(reverse('entreprise:entreprise_update', args=[e.pk]), {**DONNEES, "localisation": "Sfax"})
        self.assertRedirects(r, reverse('entreprise:entreprise_list'))
        e.refresh_from_db()
        self.assertEqual(e.localisation, "Sfax")

    def test_modifier_sans_changer_le_nom_est_accepte(self):
        e = Entreprise.objects.create(**DONNEES)
        r = self.client.post(reverse('entreprise:entreprise_update', args=[e.pk]), DONNEES)
        self.assertRedirects(r, reverse('entreprise:entreprise_list'))

    # ---- Supprimer
    def test_supprimer_page_confirmation_puis_post(self):
        e = Entreprise.objects.create(**DONNEES)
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
        e = Entreprise.objects.create(**DONNEES)
        for nom, args in [('entreprise_list', []), ('entreprise_detail', [e.pk]), ('entreprise_preferences', []),
                          ('entreprise_create', []), ('entreprise_update', [e.pk]), ('entreprise_delete', [e.pk])]:
            for methode in (self.client.get, self.client.post):
                r = methode(reverse(f'entreprise:{nom}', args=args))
                self.assertEqual(r.status_code, 302, nom)
                self.assertIn(reverse('utilisateur:login'), r.url, nom)
        self.assertEqual(Entreprise.objects.count(), 1)

    def test_client_consulte_liste_et_fiche(self):
        # Un client consulte la liste, la recherche, les scores et la fiche, sans aucune action de gestion.
        self.client.force_login(self.client_user)
        e = Entreprise.objects.create(**DONNEES)
        gestion = [reverse('entreprise:entreprise_create'), reverse('entreprise:entreprise_update', args=[e.pk]),
                   reverse('entreprise:entreprise_delete', args=[e.pk])]
        r = self.client.get(reverse('entreprise:entreprise_list'), {"recherche": "1", "competences": "Python"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'data-score="100"')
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
        e = Entreprise.objects.create(**DONNEES)
        for nom, args in [('entreprise_create', []), ('entreprise_update', [e.pk]), ('entreprise_delete', [e.pk])]:
            url = reverse(f'entreprise:{nom}', args=args)
            self.assertEqual(self.client.get(url).status_code, 403, nom)
            self.assertEqual(self.client.post(url, {**DONNEES, "nom": "Piratée"}).status_code, 403, nom)
        self.assertEqual(Entreprise.objects.count(), 1)
        e.refresh_from_db()
        self.assertEqual(e.nom, "TechCorp")

    def test_admin_voit_les_actions_sur_la_fiche(self):
        e = Entreprise.objects.create(**DONNEES)
        r = self.client.get(reverse('entreprise:entreprise_detail', args=[e.pk]))
        self.assertContains(r, reverse('entreprise:entreprise_update', args=[e.pk]))
        self.assertContains(r, reverse('entreprise:entreprise_delete', args=[e.pk]))

    # ---- Menu
    def test_navigation_admin_et_client(self):
        lien = 'href="%s"' % reverse('entreprise:entreprise_list')
        # Admin : lien « Entreprises » du menu Gestion (une seule fois)
        r = self.client.get(reverse('utilisateur:dashboard'))
        self.assertContains(r, lien, count=1)
        self.assertNotContains(r, 'Les entreprises les plus adaptées')
        self.assertContains(self.client.get(reverse('dashboard')), lien, count=1)   # tableau de bord des projets
        # Client : lien « Recommandations » du menu latéral (toutes les pages) + carte du tableau de bord
        self.client.force_login(self.client_user)
        r = self.client.get(reverse('utilisateur:dashboard'))
        self.assertContains(r, lien, count=2)                     # menu latéral + carte
        self.assertContains(r, 'Les entreprises les plus adaptées')
        self.assertNotContains(r, reverse('utilisateur:utilisateur_list'))
        r = self.client.get(reverse('dashboard'))                 # /tableau-de-bord/ (Projet_App) : menu latéral
        self.assertContains(r, lien, count=1)
        self.assertContains(r, '<span class="nav-text">Recommandations</span>')   # même forme que les autres liens (icône + texte)
        r = self.client.get(reverse('entreprise:entreprise_list'))
        self.assertContains(r, 'class="nav-link active" title="Recommandations"')   # lien actif sur la page

# =====================================================================================
# Recommandation avancée (US 14 à 18)
# =====================================================================================
from django.test import SimpleTestCase  # noqa: E402

from . import scoring  # noqa: E402
from .filtres_entreprise import EntrepriseRechercheForm  # noqa: E402
from .models import ProfilRecommandation  # noqa: E402

JEU = [
    ("TechCorp", "Informatique", "Python, Django, SQL", "Tunis", "STAGE"),
    ("WebAgency", "Développement web", "JavaScript, React, HTML, CSS", "Sfax", "EMPLOI"),
    ("DataLab", "Informatique", "Machine learning, Pandas, PostgreSQL", "Tunis, Lac 2", "ALTERNANCE"),
    ("BankPlus", "Finance", "Comptabilité, Excel", "Sousse", "EMPLOI"),
    ("CloudOps", "Télécommunications", "Docker, Kubernetes, AWS", "Ariana", "FREELANCE"),
]


def creer_jeu():
    for nom, secteur, competences, localisation, type_ in JEU:
        Entreprise.objects.create(nom=nom, secteur=secteur, competences=competences,
                                  localisation=localisation, type_opportunite=type_)


class RechercheMixin:

    def setUp(self):
        self.url = reverse('entreprise:entreprise_list')
        self.user = User.objects.create_user('cand1', 'cand1@gmail.com', 'MotDePasse!123', role='USER')
        self.client.force_login(self.user)
        creer_jeu()

    def chercher(self, **criteres):
        return self.client.get(self.url, {"recherche": "1", **criteres})

    @staticmethod
    def noms(reponse):
        return [e.nom for e in reponse.context["liste"].object_list]

    def profil(self, **valeurs):
        return ProfilRecommandation.objects.create(user=self.user, **valeurs)


# ------------------------------------------------------------------ US 16 : normalisation et correspondances
class NormalisationEtCorrespondanceTests(SimpleTestCase):
    def test_normalisation_casse_accents_pluriels(self):                       # 16.2
        self.assertEqual(scoring.normaliser("  RÉSEAUX  "), "reseau")
        self.assertEqual(scoring.normaliser("Bases de Données"), "base de donnee")
        self.assertEqual(scoring.normaliser("Sécurité-Informatique"), "securite informatique")
        self.assertEqual(scoring.normaliser("C++"), "c++")
        self.assertEqual(scoring.normaliser("Node.js"), "node.js")
        self.assertEqual(scoring.normaliser("AWS"), "aws")                     # mot court : pas de « pluriel »
        self.assertEqual(scoring.normaliser(""), "")

    def test_correspondance_exacte(self):                                      # 16.3
        self.assertEqual(scoring.comparer_competences("python", "Python"), scoring.EXACTE)
        self.assertEqual(scoring.comparer_competences("Bases de données", "base de donnée"), scoring.EXACTE)

    def test_correspondance_synonyme(self):
        self.assertEqual(scoring.comparer_competences("JS", "JavaScript"), scoring.SYNONYME)
        self.assertEqual(scoring.comparer_competences("Postgres", "PostgreSQL"), scoring.SYNONYME)
        self.assertEqual(scoring.comparer_competences("IA", "Intelligence Artificielle"), scoring.SYNONYME)
        self.assertEqual(scoring.comparer_competences("K8s", "kubernetes"), scoring.SYNONYME)

    def test_correspondance_liee_et_symetrique(self):
        self.assertEqual(scoring.comparer_competences("Django", "Python"), scoring.LIEE)
        self.assertEqual(scoring.comparer_competences("Python", "Django"), scoring.LIEE)
        self.assertEqual(scoring.comparer_competences("ReactJS", "JS"), scoring.LIEE)   # via synonymes des deux côtés

    def test_correspondance_partielle(self):
        self.assertEqual(scoring.comparer_competences("Kubern", "Kubernetes"), scoring.PARTIELLE)
        self.assertEqual(scoring.comparer_competences("Excel avancé", "Excel"), scoring.PARTIELLE)
        # « Postgre » se normalise comme « Postgres » (pluriel retiré) : synonyme de PostgreSQL
        self.assertEqual(scoring.comparer_competences("Postgre", "PostgreSQL"), scoring.SYNONYME)
        self.assertEqual(scoring.comparer_competences("Analyse financière", "Analyse de risques"), scoring.PARTIELLE)

    def test_pas_de_fausse_correspondance(self):
        self.assertIsNone(scoring.comparer_competences("Java", "JavaScript"))
        self.assertIsNone(scoring.comparer_competences("Cobol", "Python"))      # 16.5 compétence inconnue
        self.assertIsNone(scoring.comparer_competences("", "Python"))

    def test_poids_differents_selon_le_type(self):                             # 16.4
        n = scoring.NOTES_CORRESPONDANCE
        self.assertGreater(n[scoring.EXACTE], n[scoring.SYNONYME])
        self.assertGreater(n[scoring.SYNONYME], n[scoring.LIEE])
        self.assertGreater(n[scoring.LIEE], n[scoring.PARTIELLE])
        self.assertGreater(n[scoring.PARTIELLE], 0)

    def test_dictionnaire_synonymes_charge(self):                              # 16.1
        self.assertEqual(scoring.canonique(scoring.normaliser("ECMAScript")), scoring.normaliser("JavaScript"))


# ------------------------------------------------------------------ US 15 : calcul du score
class ScoreTests(TestCase):
    def setUp(self):
        creer_jeu()
        self.tech = Entreprise.objects.get(nom="TechCorp")

    def test_score_parfait(self):
        ref = scoring.Reference(["Python", "Django"], "Informatique", "Tunis", "STAGE")
        self.assertEqual(scoring.calculer_score(self.tech, ref)["total"], 100)

    def test_formule_ponderee(self):                                           # 15.3 / 15.4
        # compétences : (exacte 1 + Java ✗ 0) / 2 = 0.5 ; secteur identique = 1
        # → (50 × 0.5 + 20 × 1) / (50 + 20) = 64.3 %
        ref = scoring.Reference(["Python", "Java"], "Informatique")
        r = scoring.calculer_score(self.tech, ref)
        self.assertEqual(r["total"], 64)
        notes = {c["cle"]: c["note"] for c in r["criteres"]}
        self.assertEqual(notes, {"competences": 50, "secteur": 100, "localisation": None, "type_opportunite": None})

    def test_exacte_mieux_notee_que_approchee(self):                          # 16.4
        exact = scoring.calculer_score(self.tech, scoring.Reference(["Python"]))["total"]
        liee = scoring.calculer_score(self.tech, scoring.Reference(["Flask"]))["total"]   # Flask ~ Django
        partielle = scoring.calculer_score(self.tech, scoring.Reference(["Sql server"]))["total"]
        self.assertEqual((exact, liee, partielle), (100, 60, 50))

    def test_localisation_partielle(self):
        datalab = Entreprise.objects.get(nom="DataLab")
        self.assertEqual(scoring.calculer_score(datalab, scoring.Reference(localisation="tunis"))["total"], 60)

    def test_profil_incomplet_reste_sur_100(self):
        ref = scoring.Reference(type_opportunite="STAGE")                      # un seul critère
        self.assertEqual(scoring.calculer_score(self.tech, ref)["total"], 100)

    def test_profil_sans_competences_et_competence_inconnue(self):             # 16.5
        r = scoring.calculer_score(self.tech, scoring.Reference(secteur="Informatique"))
        self.assertEqual(r["total"], 100)
        self.assertEqual(r["competences"], [])
        r = scoring.calculer_score(self.tech, scoring.Reference(["Cobol"]))
        self.assertEqual(r["total"], 0)
        self.assertIsNone(r["competences"][0]["type"])

    def test_sans_reference_pas_de_score(self):
        self.assertIsNone(scoring.calculer_score(self.tech, scoring.Reference())["total"])

    def test_tri_decroissant_et_egalites(self):                                # 15.5
        Entreprise.objects.create(nom="AlphaSoft", secteur="Informatique", competences="Python, Django, SQL",
                                  localisation="Tunis", type_opportunite="STAGE")
        ref = scoring.Reference(["Python"], "Informatique")
        classees = scoring.classer(Entreprise.objects.all(), ref)
        scores = [e.score for e in classees]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual([e.nom for e in classees[:2]], ["AlphaSoft", "TechCorp"])   # égalité → ordre alphabétique
        # même ordre quelle que soit la requête de départ
        self.assertEqual([e.nom for e in scoring.classer(Entreprise.objects.order_by("-nom"), ref)],
                         [e.nom for e in classees])


# ------------------------------------------------------------------ US 14 : recherche multicritère
class RechercheMulticritereTests(RechercheMixin, TestCase):
    def test_formulaire_tous_criteres_optionnels(self):                        # 14.2
        form = EntrepriseRechercheForm({})
        self.assertTrue(form.is_valid())
        self.assertEqual(form.criteres(), {})
        self.assertTrue(all(not f.required for f in form.fields.values()))

    def test_formulaire_affiche(self):                                         # 14.1
        r = self.client.get(self.url)
        for nom in ['name="competences"', 'name="secteur"', 'name="localisation"', 'name="type_opportunite"',
                    'name="score_min"', 'type="range"']:
            self.assertContains(r, nom)

    def test_filtre_secteur(self):                                             # 14.3
        self.assertCountEqual(self.noms(self.chercher(secteur="informatique")), ["TechCorp", "DataLab"])
        self.assertEqual(self.noms(self.chercher(secteur="telecom")), ["CloudOps"])   # sans accent, partiel

    def test_filtre_localisation(self):                                        # 14.4
        self.assertCountEqual(self.noms(self.chercher(localisation="TUNIS")), ["TechCorp", "DataLab"])

    def test_filtre_type(self):                                                # 14.5
        self.assertCountEqual(self.noms(self.chercher(type_opportunite="EMPLOI")), ["WebAgency", "BankPlus"])

    def test_filtre_competences_exacte_synonyme_liee(self):                    # 14.6
        self.assertEqual(self.noms(self.chercher(competences="Django")), ["TechCorp"])
        self.assertEqual(self.noms(self.chercher(competences="JS")), ["WebAgency"])
        # PostgreSQL chez DataLab (synonyme 80 %) puis SQL chez TechCorp (compétence liée 60 %)
        self.assertEqual(self.noms(self.chercher(competences="Postgres")), ["DataLab", "TechCorp"])
        self.assertEqual(self.noms(self.chercher(competences="Flask")), ["TechCorp"])
        self.assertCountEqual(self.noms(self.chercher(competences="Docker, Excel")), ["CloudOps", "BankPlus"])

    def test_combinaison_de_criteres(self):                                    # 14.7 / 14.9
        self.assertEqual(self.noms(self.chercher(secteur="Informatique", localisation="Tunis",
                                                 type_opportunite="STAGE")), ["TechCorp"])
        # Pandas : exacte chez DataLab, liée (Python) chez TechCorp → DataLab classée en premier
        self.assertEqual(self.noms(self.chercher(secteur="Informatique", competences="Pandas")),
                         ["DataLab", "TechCorp"])
        self.assertEqual(self.noms(self.chercher(secteur="Finance", competences="Pandas")), [])
        self.assertEqual(self.noms(self.chercher(type_opportunite="EMPLOI", localisation="Sfax",
                                                 competences="React")), ["WebAgency"])

    def test_criteres_vides_ignores(self):
        r = self.chercher(competences="", secteur="  ", localisation="", type_opportunite="")
        self.assertEqual(len(self.noms(r)), 5)

    def test_critere_invalide_ignore(self):
        r = self.chercher(type_opportunite="INCONNU", secteur="Finance")
        self.assertEqual(self.noms(r), ["BankPlus"])
        self.assertTrue(r.context["form"].errors)

    def test_aucun_resultat(self):                                             # 14.8
        r = self.chercher(secteur="Finance", type_opportunite="STAGE")
        self.assertEqual(self.noms(r), [])
        self.assertContains(r, "Aucun résultat")
        self.assertContains(r, "ne correspond à vos critères")
        self.assertContains(self.chercher(competences="Cobol"), "Aucun résultat")

    def test_visiteur_redirige(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)


# ------------------------------------------------------------------ US 15 : classement selon le profil
class ClassementProfilTests(RechercheMixin, TestCase):
    def test_profil_developpeur_python(self):                                  # 15.8
        self.profil(competences="Python, Django", secteur_prefere="Informatique",
                    localisation_preferee="Tunis", type_opportunite_prefere="STAGE")
        r = self.client.get(self.url)
        liste = r.context["liste"].object_list
        self.assertEqual(liste[0].nom, "TechCorp")
        self.assertEqual(liste[0].score, 100)
        self.assertEqual(liste[1].nom, "DataLab")
        self.assertEqual([e.score for e in liste], sorted((e.score for e in liste), reverse=True))

    def test_profil_developpeur_front(self):
        self.profil(competences="ReactJS, JS", localisation_preferee="Sfax", type_opportunite_prefere="EMPLOI")
        liste = self.client.get(self.url).context["liste"].object_list
        self.assertEqual(liste[0].nom, "WebAgency")
        self.assertEqual(liste[1].nom, "BankPlus")          # même type d'opportunité

    def test_profil_finance(self):
        self.profil(competences="Comptabilité", secteur_prefere="Finance")
        self.assertEqual(self.client.get(self.url).context["liste"].object_list[0].nom, "BankPlus")

    def test_score_et_detail_affiches(self):                                   # 15.6 / 15.7
        self.profil(competences="Python, JS", secteur_prefere="Informatique")
        r = self.client.get(self.url)
        self.assertContains(r, 'data-score="64"')
        self.assertContains(r, "Compétences : <strong>50 %</strong>")
        self.assertContains(r, "Secteur : <strong>100 %</strong>")
        self.assertContains(r, "(exacte)")
        self.assertContains(r, "(synonyme)")                 # JS → JavaScript chez WebAgency

    def test_sans_profil_pas_de_score(self):
        r = self.client.get(self.url)
        self.assertTrue(all(e.score is None for e in r.context["liste"].object_list))
        self.assertEqual(self.noms(r), ["BankPlus", "CloudOps", "DataLab", "TechCorp", "WebAgency"])
        self.assertContains(r, "vos compétences et préférences")


# ------------------------------------------------------------------ US 17 : score minimum
class ScoreMinimumTests(RechercheMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.profil(competences="Python, Django", secteur_prefere="Informatique",
                    localisation_preferee="Tunis", type_opportunite_prefere="STAGE")

    def test_curseur_affiche(self):                                            # 17.1
        r = self.client.get(self.url)
        self.assertContains(r, 'type="range"')
        self.assertContains(r, 'name="score_min"')

    def test_seuil_applique(self):                                             # 17.2
        tous = self.chercher(score_min="0").context["liste"].object_list
        r = self.chercher(score_min="70")
        retenus = r.context["liste"].object_list
        self.assertTrue(retenus)
        self.assertTrue(all(e.score >= 70 for e in retenus))
        self.assertEqual(len(retenus), sum(1 for e in tous if e.score >= 70))
        self.assertLess(len(retenus), len(tous))

    def test_seuil_combine_aux_criteres(self):
        self.assertEqual(self.noms(self.chercher(secteur="Informatique", score_min="90")), ["TechCorp"])

    def test_aucun_resultat_au_dessus_du_seuil(self):                          # 17.3
        ProfilRecommandation.objects.filter(user=self.user).update(competences="Cobol", secteur_prefere="",
                                                                   localisation_preferee="",
                                                                   type_opportunite_prefere="")
        r = self.chercher(score_min="50")
        self.assertEqual(self.noms(r), [])
        self.assertContains(r, "Aucun résultat")
        self.assertContains(r, "score minimum de 50")

    def test_seuil_invalide_ignore(self):
        r = self.chercher(score_min="150")
        self.assertEqual(len(self.noms(r)), 5)
        self.assertIn("score_min", r.context["form"].errors)

    def test_seuil_ignore_sans_reference(self):
        ProfilRecommandation.objects.filter(user=self.user).delete()
        r = self.chercher(score_min="80")
        self.assertEqual(len(self.noms(r)), 5)
        self.assertContains(r, "Score minimum ignoré")


# ------------------------------------------------------------------ US 18 : pré-remplissage depuis le profil
class PreRemplissageTests(RechercheMixin, TestCase):
    def valeurs(self, reponse):
        form = reponse.context["form"]
        return {n: form[n].value() for n in ("competences", "secteur", "localisation", "type_opportunite")}

    def test_profil_complet(self):                                             # 18.1 / 18.2 / 18.4
        self.profil(competences="Python, Django", secteur_prefere="Informatique",
                    localisation_preferee="Tunis", type_opportunite_prefere="STAGE")
        r = self.client.get(self.url)
        self.assertEqual(self.valeurs(r), {"competences": "Python, Django", "secteur": "Informatique",
                                           "localisation": "Tunis", "type_opportunite": "STAGE"})
        self.assertContains(r, 'value="Python, Django"')
        self.assertContains(r, "pré-remplis")
        self.assertEqual(len(self.noms(r)), 5)            # les préférences ne filtrent pas

    def test_profil_incomplet(self):
        self.profil(localisation_preferee="Tunis")
        r = self.client.get(self.url)
        self.assertEqual(self.valeurs(r), {"competences": None, "secteur": None,
                                           "localisation": "Tunis", "type_opportunite": None})
        scores = {e.nom: e.score for e in r.context["liste"].object_list}
        self.assertEqual(scores, {"TechCorp": 100, "DataLab": 60, "WebAgency": 0, "BankPlus": 0, "CloudOps": 0})

    def test_profil_vide_ou_absent(self):
        self.profil()                                      # tous les champs vides
        r = self.client.get(self.url)
        self.assertFalse(any(self.valeurs(r).values()))
        self.assertNotContains(r, "pré-remplis")

    def test_modifier_les_valeurs(self):                                       # 18.3
        self.profil(competences="Python", localisation_preferee="Tunis")
        r = self.chercher(competences="React", localisation="")
        self.assertEqual(self.noms(r), ["WebAgency"])     # la valeur saisie remplace le profil
        self.assertEqual(r.context["form"]["competences"].value(), "React")
        self.assertEqual(r.context["liste"].object_list[0].details_competences[0]["reference"], "React")

    def test_vider_les_valeurs(self):
        self.profil(competences="Python", localisation_preferee="Tunis")
        r = self.chercher()                               # recherche envoyée sans aucun critère
        self.assertEqual(len(self.noms(r)), 5)
        self.assertEqual(self.noms(r)[0], "TechCorp")     # le score utilise toujours le profil

    def test_reinitialiser(self):
        self.profil(competences="Python", localisation_preferee="Tunis")
        r = self.client.get(self.url, {"reinitialiser": "1"})
        self.assertFalse(any(self.valeurs(r).values()))
        self.assertNotContains(r, "pré-remplis")
        self.assertEqual(len(self.noms(r)), 5)
        self.assertContains(r, "?reinitialiser=1")


class PreferencesPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('cand2', 'cand2@gmail.com', 'MotDePasse!123', role='USER')
        self.client.force_login(self.user)
        self.url = reverse('entreprise:entreprise_preferences')

    def test_get_ne_cree_rien(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertFalse(ProfilRecommandation.objects.exists())

    def test_enregistrer_puis_modifier(self):
        r = self.client.post(self.url, {"competences": " Python ;Django,, SQL ", "secteur_prefere": "Informatique",
                                        "localisation_preferee": "", "type_opportunite_prefere": "STAGE"})
        self.assertRedirects(r, reverse('entreprise:entreprise_list'))
        p = ProfilRecommandation.objects.get(user=self.user)
        self.assertEqual(p.competences, "Python, Django, SQL")
        self.client.post(self.url, {"competences": "", "secteur_prefere": "", "localisation_preferee": "Sfax",
                                    "type_opportunite_prefere": ""})
        p.refresh_from_db()
        self.assertEqual((p.competences, p.localisation_preferee), ("", "Sfax"))
        self.assertEqual(ProfilRecommandation.objects.count(), 1)

    def test_type_invalide_refuse(self):
        r = self.client.post(self.url, {"type_opportunite_prefere": "INCONNU"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(ProfilRecommandation.objects.exists())

    def test_connexion_requise(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)


# ------------------------------------------------------------------ Revue : pagination et requêtes
class PaginationEtPerformanceTests(RechercheMixin, TestCase):
    def ajouter(self, n, depart=0):
        Entreprise.objects.bulk_create([
            Entreprise(nom=f"Gen{depart + i:03d}", secteur="Informatique", competences="Python" if i % 2 else "Excel",
                       localisation="Tunis" if i % 3 else "Sfax", type_opportunite="STAGE") for i in range(n)])

    def test_pagination_apres_filtre_et_tri(self):
        self.profil(competences="Python", localisation_preferee="Tunis")
        self.ajouter(20)                                         # 25 entreprises, 10 par page
        params = {"recherche": "1", "secteur": "Informatique", "score_min": "40"}
        p1 = self.chercher(**{k: v for k, v in params.items() if k != "recherche"})
        page1 = p1.context["liste"]
        attendu = page1.paginator.count
        vus = []
        for numero in range(1, page1.paginator.num_pages + 1):
            r = self.client.get(self.url, {**params, "page": numero})
            vus += list(r.context["liste"].object_list)
        self.assertEqual(len(vus), attendu)                      # aucun doublon ni oubli entre les pages
        self.assertEqual(len({e.pk for e in vus}), attendu)
        precis = [e.score_precis for e in vus]
        self.assertEqual(precis, sorted(precis, reverse=True))   # l'ordre continue d'une page à l'autre
        self.assertTrue(all(e.score >= 40 for e in vus))
        self.assertGreater(page1.paginator.num_pages, 1)
        self.assertContains(p1, "score_min=40")                  # les liens de page gardent la recherche
        self.assertContains(p1, "secteur=Informatique")

    def test_nombre_de_requetes_constant(self):
        self.profil(competences="Python, JS", secteur_prefere="Informatique")
        params = {"recherche": "1", "competences": "Python, Excel", "score_min": "10"}
        self.client.get(self.url, params)                        # préchauffage (session, cache)
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as petit:
            self.client.get(self.url, params)
        self.ajouter(60)
        with CaptureQueriesContext(connection) as grand:
            self.client.get(self.url, params)
        self.assertEqual(len(petit.captured_queries), len(grand.captured_queries))

    def test_scores_toujours_entre_0_et_100(self):
        self.profil(competences="Python, Cobol, JS, Postgre, Excel avancé", secteur_prefere="Info",
                    localisation_preferee="Tunis", type_opportunite_prefere="EMPLOI")
        self.ajouter(15)
        r = self.client.get(self.url, {"reinitialiser": "1"})
        scores = [e.score for e in r.context["liste"].paginator.object_list]
        self.assertTrue(all(0 <= s <= 100 for s in scores))


# ------------------------------------------------------------------ Démo : filtres corrigés
class CorrectionsFiltresTests(RechercheMixin, TestCase):
    def test_pas_de_faux_positif_sur_les_sous_chaines(self):
        Entreprise.objects.create(nom="RetailCo", secteur="Retail", competences="Excel", localisation="Venice",
                                  type_opportunite="EMPLOI")
        Entreprise.objects.create(nom="AiCo", secteur="AI", competences="Python", localisation="Nice",
                                  type_opportunite="EMPLOI")
        self.assertEqual(self.noms(self.chercher(secteur="AI")), ["AiCo"])            # pas « Retail »
        self.assertEqual(self.noms(self.chercher(localisation="Nice")), ["AiCo"])     # pas « Venice »
        self.assertFalse(scoring.texte_correspond("IT", "Hospitalité"))
        self.assertEqual(scoring.note_texte("Nice", "Venice"), 0.0)
        # les correspondances partielles légitimes restent reconnues
        self.assertTrue(scoring.texte_correspond("info", "Informatique"))
        self.assertTrue(scoring.texte_correspond("lac", "Tunis, Lac 2"))
        self.assertEqual(scoring.note_texte("Tunis", "Tunis, Lac 2"), 0.6)

    def test_criteres_dans_l_adresse_sans_marqueur_recherche(self):
        # ex. lien partagé ou retour arrière : ?type_opportunite=EMPLOI doit filtrer
        r = self.client.get(self.url, {"type_opportunite": "EMPLOI"})
        self.assertCountEqual(self.noms(r), ["WebAgency", "BankPlus"])
        r = self.client.get(self.url, {"secteur": "Finance", "page": "1"})
        self.assertEqual(self.noms(r), ["BankPlus"])

    def test_resume_des_filtres_appliques(self):
        r = self.chercher(type_opportunite="EMPLOI", localisation="Sfax")
        self.assertContains(r, "Filtres appliqués")
        self.assertContains(r, "<strong>Opportunité</strong> Emploi")
        self.assertContains(r, "<strong>Localisation</strong> Sfax")
        self.assertContains(r, "<strong>1</strong> résultat")
        self.assertContains(self.chercher(), "Aucun filtre : toutes les entreprises sont affichées.")
        self.assertNotContains(self.client.get(self.url), "Filtres appliqués")   # première visite

    def test_application_immediate_et_libelles(self):
        r = self.client.get(self.url)
        self.assertContains(r, 'querySelectorAll("select, input[type=range]")')      # envoi automatique
        self.assertContains(r, "triées par nom")                                      # sans score : tri par nom
        self.profil(competences="Python")
        self.assertContains(self.client.get(self.url), "classées par pertinence")


# ------------------------------------------------------------------ Démo : commande de données
import os  # noqa: E402
from io import StringIO  # noqa: E402
from unittest.mock import patch  # noqa: E402

from django.core.management import call_command  # noqa: E402
from django.core.management.base import CommandError  # noqa: E402

from .management.commands import demo_recommandation as demo  # noqa: E402


class CommandeDemoTests(TestCase):
    def lancer(self, *args):
        sortie = StringIO()
        call_command("demo_recommandation", *args, stdout=sortie)
        return sortie.getvalue()

    def setUp(self):
        self.reelle = Entreprise.objects.create(**DONNEES)                       # entreprise « réelle »
        self.autre = User.objects.create_user('hana2', 'hana2@gmail.com', 'MotDePasse!123', role='USER')

    def test_creation_idempotente_et_donnees_preservees(self):
        sortie = self.lancer("--password", "Demo-Test-2026!")
        self.assertIn("200 créée(s)", sortie)
        self.assertEqual(Entreprise.objects.count(), 201)
        self.lancer()                                                              # deuxième exécution
        self.assertEqual(Entreprise.objects.count(), 201)                          # aucun doublon
        self.reelle.refresh_from_db()
        self.assertEqual((self.reelle.nom, self.reelle.competences), ("TechCorp", "Python, Django, SQL"))
        self.assertTrue(User.objects.filter(pk=self.autre.pk).exists())
        types = set(Entreprise.objects.values_list("type_opportunite", flat=True))
        self.assertEqual(types, {code for code, _ in Entreprise.TYPES_OPPORTUNITE})
        self.assertGreaterEqual(Entreprise.objects.values("secteur").distinct().count(), 15)
        for e in Entreprise.objects.exclude(pk=self.reelle.pk):
            self.assertTrue(e.nom.endswith(" (démo)") and e.description.startswith("[DÉMO]"), e.nom)

    def test_compte_client_et_profil_complet(self):
        self.lancer("--password", "Demo-Test-2026!")
        u = User.objects.get(username=demo.DEMO_USERNAME)
        self.assertEqual(u.role, "USER")
        self.assertFalse(u.is_staff or u.is_superuser)
        self.assertTrue(u.check_password("Demo-Test-2026!"))
        p = u.profil_recommandation
        self.assertEqual(len(p.liste_competences()), 5)
        self.assertTrue(p.secteur_prefere and p.localisation_preferee and p.type_opportunite_prefere)
        # relancer ne change pas le mot de passe
        self.lancer("--password", "Autre-Mot-2026!")
        u.refresh_from_db()
        self.assertTrue(u.check_password("Demo-Test-2026!"))
        # sauf demande explicite
        self.lancer("--password", "Autre-Mot-2026!", "--reinitialiser-mot-de-passe")
        u.refresh_from_db()
        self.assertTrue(u.check_password("Autre-Mot-2026!"))

    def test_mot_de_passe_genere_si_absent(self):
        sortie = self.lancer()
        self.assertIn("Mot de passe : Demo-", sortie)

    def test_mot_de_passe_genere_toujours_valide(self):
        # Le mot de passe aléatoire doit toujours respecter les validateurs du projet (dont le chiffre obligatoire).
        commande, compte = demo.Command(), User(username=demo.DEMO_USERNAME, email=demo.DEMO_EMAIL)
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DEMO_CLIENT_PASSWORD", None)
            for _ in range(500):
                commande.mot_de_passe({}, compte)          # lève CommandError si un mot de passe est refusé

    def test_nom_deja_pris_par_une_entreprise_reelle(self):
        vraie = Entreprise.objects.create(nom="Atlas Data Science (démo)", secteur="X", competences="Y",
                                          localisation="Z", type_opportunite="EMPLOI")
        sortie = self.lancer("--password", "Demo-Test-2026!")
        self.assertIn("1 ignorée(s)", sortie)
        vraie.refresh_from_db()
        self.assertEqual((vraie.secteur, vraie.description), ("X", ""))           # jamais modifiée
        self.lancer("--supprimer")
        self.assertTrue(Entreprise.objects.filter(pk=vraie.pk).exists())          # ni supprimée

    def test_compte_homonyme_refuse(self):
        User.objects.create_user(demo.DEMO_USERNAME, 'quelquun@gmail.com', 'MotDePasse!123')
        with self.assertRaises(CommandError):
            self.lancer("--password", "Demo-Test-2026!")
        self.assertEqual(Entreprise.objects.count(), 1)                            # transaction annulée

    def test_supprimer_uniquement_la_demo(self):
        self.lancer("--password", "Demo-Test-2026!")
        self.lancer("--supprimer")
        self.assertEqual(list(Entreprise.objects.values_list("nom", flat=True)), ["TechCorp"])
        self.assertFalse(User.objects.filter(username=demo.DEMO_USERNAME).exists())
        self.assertFalse(ProfilRecommandation.objects.exists())
        self.assertTrue(User.objects.filter(pk=self.autre.pk).exists())

    def test_scenario_de_demonstration(self):
        self.lancer("--password", "Demo-Test-2026!")
        self.client.force_login(User.objects.get(username=demo.DEMO_USERNAME))
        url = reverse('entreprise:entreprise_list')
        r = self.client.get(url)                                                   # sans rien saisir
        self.assertContains(r, 'value="Python, Machine Learning, SQL, JavaScript, Power BI"')
        haut = [(e.nom, e.score) for e in r.context["liste"].object_list[:4]]
        self.assertEqual(haut, [("Atlas Data Science (démo)", 100), ("Lyra Data Lab (démo)", 94),
                                ("Orion Analytics (démo)", 92), ("Vega Insights (démo)", 80)])
        self.assertEqual(r.context["liste"].paginator.count, 201)                 # préférences non filtrantes
        self.assertContains(r, "(synonyme)")
        self.assertContains(r, "(liée)")
        r = self.client.get(url, {"recherche": "1", "score_min": "70"})
        self.assertTrue(all(e.score >= 70 for e in r.context["liste"].paginator.object_list))
        self.assertEqual(r.context["liste"].paginator.count, 8)
        r = self.client.get(url, {"recherche": "1", "secteur": "Data Science", "localisation": "Tunis",
                                  "type_opportunite": "STAGE"})
        self.assertTrue(all(e.secteur == "Data Science" and e.localisation.startswith("Tunis")
                            and e.type_opportunite == "STAGE" for e in r.context["liste"].paginator.object_list))
        r = self.client.get(url, {"recherche": "1", "competences": "Cobol"})
        self.assertContains(r, "Aucun résultat")
