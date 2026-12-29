"""Présentations et adresses lues sur les sites officiels (organisations et pages fictives)."""
import csv
import json
import tempfile
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from . import enrichissements_relus as relus, presentations as p, profil_organisation as po
from .fiches import Fiche
from .fusion import integrer
from .models import Entreprise, SourceEntreprise
from .test_enrichissement import LU_LE, page, site

PHRASE = "Acme Soft est une société tunisienne spécialisée dans la gestion des stocks pour les pharmacies."


class ChoixTests(SimpleTestCase):
    def candidates(self, *blocs, **meta):
        return [c["texte"] for c in p.candidates(site(page("Acme Soft", [["texte", "", b] for b in blocs], **meta)), Entreprise(nom="Acme Soft", autres_noms=[]))]

    def test_la_phrase_qui_dit_le_metier_passe_avant(self):
        self.assertEqual(self.candidates("Découvrez toutes les offres du moment et profitez de nos services pour la rentrée.", PHRASE)[0], PHRASE)

    def test_textes_de_modele_refuses(self):
        self.assertEqual(self.candidates("Lorem ipsum dolor sit amet, le texte de la page est en cours de rédaction pour vous.",
                                         description="Emart - Multi-purpose WooCommerce Theme for the modern store and the shop"), [])

    def test_phrases_entieres(self):
        longue = PHRASE + " " + "Elle accompagne les pharmacies de la commande à la livraison. " * 12
        texte = self.candidates(longue)[0]
        self.assertTrue(texte.endswith(".") and texte in longue and len(texte) <= p.LONGUEUR_MAX)

    def lieu(self, *textes):
        trouve = p.localisation(site(page("Acme", [["texte", "", t] for t in textes])))
        return trouve and (trouve["ville"], trouve["adresse"])

    def test_adresse(self):
        self.assertEqual(self.lieu("Adresse : 12 rue de Marseille, 1001 Tunis +216 71 123 456"), ("Tunis", "12 rue de Marseille, 1001 Tunis"))
        self.assertEqual(self.lieu("Route de Tunis km 10, Technopole, 3021 Sfax"), ("Sfax", "Route de Tunis km 10, Technopole, 3021 Sfax"))

    def test_adresse_absente_ou_ambigue(self):
        self.assertIsNone(self.lieu("Nous livrons à Tunis en 24 heures."))
        self.assertIsNone(self.lieu("12 rue de Marseille, 1001 Tunis", "5 avenue de la République, 3000 Sfax"))


class CommandeTests(TestCase):
    def setUp(self):
        self.e = integrer(Fiche("wikidata", {"nom": "Acme Soft", "pays": "TN", "site_web": "https://acmesoft.test", "type_organisation": "ENTREPRISE", "description": "entreprise tunisienne"},
                                identifiant_externe="Q1", url="https://annuaire.test/acme", fiabilite="ANCIENNE")).entreprise
        s = site(page("Acme Soft, Tunis", [["texte", "", PHRASE], ["texte", "", "12 rue de Marseille, 1001 Tunis"]]), finale="https://acmesoft.test/", entreprise=self.e.pk)
        self.dossier = Path(tempfile.mkdtemp())
        (self.dossier / "sites.jsonl").write_text(json.dumps({**s, "adresse": s["finale"]}) + "\n", encoding="utf-8")

    def commande(self, *args):
        call_command("apercu_presentations", str(self.dossier), *args, stdout=StringIO())

    def relire(self, **changements):
        with open(self.dossier / "presentations.csv", encoding="utf-8-sig", newline="") as f:
            lignes = list(csv.DictReader(f, delimiter=";"))
        for ligne in lignes:
            ligne.update({"decision": "garder"} | (changements if ligne["champ"] == "presentation" else {}))
        with open(self.dossier / "presentations.csv", "w", encoding="utf-8-sig", newline="") as f:
            sortie = csv.DictWriter(f, lignes[0], delimiter=";")
            sortie.writeheader()
            sortie.writerows(lignes)
        return lignes

    def test_apercu_sans_ecriture_puis_decision_obligatoire(self):
        self.commande()
        self.assertEqual(SourceEntreprise.objects.count(), 1)
        with self.assertRaises(CommandError):
            self.commande("--appliquer")

    def test_texte_invente_refuse(self):
        self.commande()
        self.relire(valeur="Acme Soft est le numéro un mondial de la gestion des stocks pour les pharmacies.")
        with self.assertRaisesMessage(CommandError, "texte absent de la page"):
            self.commande("--appliquer")
        self.assertEqual(SourceEntreprise.objects.count(), 1)

    def test_applique_sans_toucher_l_existant(self):
        avant = SourceEntreprise.objects.values().get()
        self.commande()
        self.assertEqual({l["champ"] for l in self.relire()}, {"presentation", "localisation"})
        self.commande("--appliquer")
        etat = lambda: (list(Entreprise.objects.values()), list(SourceEntreprise.objects.values()))
        apres = etat()
        self.commande("--appliquer")                             # relancer n'écrit rien, pas même une date
        self.assertEqual(etat(), apres)
        e = Entreprise.objects.get()
        self.assertEqual((e.description, e.statut_verification, e.ville), ("entreprise tunisienne", Entreprise.ANCIENNE, "Tunis"))
        self.assertEqual(e.presentation.champs["presentation"], PHRASE)
        self.assertEqual(SourceEntreprise.objects.filter(pk=avant["id"]).values().get(), avant)
        ajoutees = SourceEntreprise.objects.exclude(pk=avant["id"])
        self.assertEqual({(s.url, s.date_collecte.isoformat()) for s in ajoutees}, {("https://acme.test/accueil", LU_LE)})
        self.assertEqual(ajoutees.count(), 2)

    def test_ville_connue_conservee(self):
        self.commande()
        self.relire()
        integrer(Fiche("gleif", {"nom": "Acme Soft", "pays": "TN", "site_web": "https://acmesoft.test", "ville": "Sousse"}, identifiant_externe="L1"))
        self.commande("--appliquer")
        self.assertEqual(Entreprise.objects.get().ville, "Sousse")

    def test_ville_videe_par_un_administrateur_reste_vide(self):
        self.commande()
        self.relire()
        SourceEntreprise.objects.create(entreprise=self.e, source=SourceEntreprise.SAISIE_MANUELLE, identifiant_externe="", champs={"ville": ""}, date_collecte=timezone.now())
        self.commande("--appliquer")
        self.assertEqual(Entreprise.objects.get().ville, "")
        self.assertFalse(SourceEntreprise.objects.filter(identifiant_externe__startswith="localisation").exists())

    def test_site_non_confirme_ignore(self):
        s = site(page("Boulangerie du port", [["texte", "", PHRASE.replace("Acme Soft", "Le port")]]), finale="https://port.test/", entreprise=self.e.pk)
        (self.dossier / "sites.jsonl").write_text(json.dumps(s) + "\n", encoding="utf-8")
        self.commande()
        self.assertEqual((self.dossier / "presentations.csv").read_text(encoding="utf-8-sig").count("\n"), 1)

    def test_lue_par_le_moteur_et_affichee(self):
        self.commande()
        self.relire()
        self.commande("--appliquer")
        org = po.lire_toutes(Entreprise.objects.all())[0]
        self.assertTrue(org.renseignee)
        self.assertIn((PHRASE, po.PRESENTATION), [(i.texte, i.origine) for i in org.indices])
        self.client.force_login(get_user_model().objects.create_user("lecteur"))
        self.assertContains(self.client.get(self.e.get_absolute_url()), PHRASE)
        # Adresse reprise par un tiers : la présentation n'est plus ni affichée ni utilisée
        Entreprise.objects.update(domaine_suspect="acmesoft.test")
        self.assertNotContains(self.client.get(self.e.get_absolute_url()), PHRASE)
        self.assertFalse(po.lire_toutes(Entreprise.objects.all())[0].renseignee)


class EnrichissementsRelusTests(TestCase):
    """Une base neuve reprend ce qui a été relu, sans rien écraser."""

    def setUp(self):
        self.fiche = Fiche("wikidata", {"nom": "Acme Soft", "pays": "TN", "site_web": "https://acmesoft.test"}, identifiant_externe="Q1", url="https://annuaire.test/acme")
        e = integrer(self.fiche).entreprise
        ajout = lambda identifiant, champs: SourceEntreprise.objects.create(entreprise=e, source="site_officiel", identifiant_externe=identifiant, url="https://acmesoft.test/a", champs=champs, date_collecte=LU_LE)
        ajout("presentation:acmesoft.test", {"presentation": PHRASE})
        ajout("localisation:acmesoft.test", {"ville": "Tunis", "adresse": "12 rue de Marseille, 1001 Tunis"})
        ajout("capacites:acmesoft.test", {"capacites": [{"type": "SERVICE", "libelle": "Cybersécurité", "preuve": "DEDUITE", "extrait": "Texte."}]})
        self.export = json.loads(json.dumps(relus.exporter()))
        Entreprise.objects.all().delete()

    def test_base_neuve_puis_relance(self):
        e = integrer(self.fiche).entreprise
        self.assertEqual(relus.charger(self.export)["ajoutees"], 3)
        e.refresh_from_db()
        self.assertEqual((e.ville, e.presentation.champs["presentation"], e.capacites.get().preuve), ("Tunis", PHRASE, "DEDUITE"))
        self.assertEqual(e.presentation.date_collecte.isoformat(), LU_LE)
        avant = list(Entreprise.objects.values()), list(SourceEntreprise.objects.values())
        self.assertEqual(relus.charger(self.export)["deja"], 3)
        self.assertEqual((list(Entreprise.objects.values()), list(SourceEntreprise.objects.values())), avant)

    def test_lieu_connu_conserve_et_organisation_absente_signalee(self):
        self.assertEqual(relus.charger(self.export)["absentes"], ["Acme Soft"])
        self.fiche.champs["ville"] = "Sousse"
        integrer(self.fiche)
        self.assertEqual(relus.charger(self.export)["ignorees"], 1)
        self.assertEqual(Entreprise.objects.get().ville, "Sousse")

    def test_correction_d_administrateur_reprise(self):
        corrigee, brute = "Accélérateur de jeunes entreprises", "Accélérateur de jeunes entreprises fondé par Une Personne"
        self.fiche.champs["description"] = brute
        e = integrer(self.fiche).entreprise
        manuelle = SourceEntreprise.objects.create(entreprise=e, source=SourceEntreprise.SAISIE_MANUELLE, champs={"description": corrigee}, url="https://annuaire.test/acme", date_collecte=LU_LE)
        export = json.loads(json.dumps(relus.exporter()))
        self.assertNotIn("Une Personne", json.dumps(export, ensure_ascii=False))
        Entreprise.objects.all().delete()
        # Base neuve : la source redonne le nom, le fichier relu le retire, et un nouvel import ne le remet pas
        self.assertEqual(integrer(self.fiche).entreprise.description, brute)
        self.assertEqual(relus.charger(export)["corrigees"], 1)
        self.fiche.champs["description"] = brute + " en 2006"
        integrer(self.fiche)
        self.assertEqual(Entreprise.objects.get().description, corrigee)
        reprise = SourceEntreprise.objects.get(source=SourceEntreprise.SAISIE_MANUELLE)
        self.assertEqual((reprise.url, reprise.date_collecte.isoformat()), (manuelle.url, LU_LE))
        self.assertEqual((relus.charger(export)["corrigees"], relus.charger(export)["deja"]), (0, 1))
        # La correction propre à cette base l'emporte
        reprise.champs = {"description": "Autre choix"}
        reprise.save()
        self.assertEqual(relus.charger(export)["ignorees"], 1)

    def test_fichier_du_depot_lisible(self):
        organisations = json.loads(relus.FICHIER.read_text(encoding="utf-8"))
        self.assertTrue(all(len(o["cle"]) == 3 and all(s["identifiant"].startswith(relus.PREFIXES) and s["lue_le"] for s in o["sources"]) for o in organisations))
