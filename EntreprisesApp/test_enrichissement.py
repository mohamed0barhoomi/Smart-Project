"""Lecture des sites, contrôle d'appartenance et capacités. Aucun appel réseau : pages simulées, organisations fictives."""
import csv
import json
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

import requests
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from . import controle_site, enrichissement, extraction_capacites as x
from .fiches import Fiche
from .fusion import integrer
from .models import CapaciteEntreprise, Entreprise, SourceEntreprise
from .sources import lecture_site as ls

LU_LE = "2026-12-28T10:00:00+00:00"


class FauxSite:
    """Remplace requests.Session.get. `pages` : {chemin: (code, contenu) ou exception}."""

    def __init__(self, pages):
        self.pages, self.demandes = pages, []

    def __call__(self, session, adresse, **_):
        self.demandes.append(adresse)
        reponse = self.pages.get("/" + adresse.split("/", 3)[3], (404, ""))
        if isinstance(reponse, Exception):
            raise reponse
        r = requests.Response()
        r.status_code, r.url = reponse[0], adresse
        r.headers["Content-Type"] = "text/html; charset=utf-8"
        r._content = reponse[1].encode()
        r.close = lambda: None
        r.iter_content = lambda taille: iter([r._content])
        return r


def lire(pages, complet=True):
    faux = FauxSite(pages)
    with mock.patch.object(requests.Session, "get", lambda s, a, **k: faux(s, a, **k)), mock.patch.object(ls.time, "sleep"):
        return ls.lire("https://exemple.test/", complet), faux.demandes


class LectureSiteTests(SimpleTestCase):
    ACCUEIL = ('<html lang="fr"><head><title>Acme Soft</title><meta name="description" content="Éditeur de logiciels"></head><body>'
               '<nav><a href="/services">Nos services</a><a href="/blog/ia">Blog</a><a href="/carrieres">Carrières</a>'
               '<a href="/clients">Nos clients</a><a href="/cgu">CGU</a><a href="https://ailleurs.test/services">Autre</a></nav>'
               '<h2>Bienvenue</h2><p>Nous concevons<script>var Python;</script> des outils.</p><footer>© Acme Soft, Tunis</footer></body></html>')

    def test_lit_les_pages_utiles_seulement(self):
        site, demandes = lire({"/": (200, self.ACCUEIL), "/services": (200, "<h1>Services</h1><li>Cybersécurité</li>"), "/cgu": (200, "Texte")})
        self.assertEqual([p["type"] for p in site["pages"]], ["accueil", "services"])
        self.assertFalse([d for d in demandes if "blog" in d or "carrieres" in d or "clients" in d or "ailleurs" in d])
        accueil = site["pages"][0]
        self.assertEqual((accueil["titre"], accueil["meta"]["description"]), ("Acme Soft", "Éditeur de logiciels"))
        self.assertIn(["texte", "Bienvenue", "Nous concevons des outils."], accueil["blocs"])
        self.assertIn("Tunis", accueil["pied"])
        self.assertTrue(accueil["lue_le"])

    def test_robots_interdit(self):
        site, demandes = lire({"/robots.txt": (200, "User-agent: *\nDisallow: /"), "/": (200, self.ACCUEIL)})
        self.assertEqual((site["etat"], site["pages"]), (ls.ROBOTS, []))
        self.assertEqual(len(demandes), 1)

    def test_robots_interdit_une_page(self):
        site, demandes = lire({"/robots.txt": (200, "User-agent: *\nDisallow: /services"), "/": (200, self.ACCUEIL)})
        self.assertNotIn("https://exemple.test/services", demandes)
        self.assertEqual(site["echecs"], [["https://exemple.test/services", "interdite par robots.txt"]])

    def test_delai_demande_trop_long_ou_robots_en_erreur(self):
        self.assertEqual(lire({"/robots.txt": (200, "User-agent: *\nCrawl-delay: 60"), "/": (200, "x")})[0]["etat"], ls.ROBOTS)
        self.assertEqual(lire({"/robots.txt": (503, ""), "/": (200, "x")})[0]["etat"], ls.INJOIGNABLE)

    def test_conditions_d_utilisation(self):
        interdit = "<p>You may not use any robot, spider or scraper to access or copy content from this site.</p>"
        site, _ = lire({"/": (200, self.ACCUEIL), "/cgu": (200, interdit), "/services": (200, "x")})
        self.assertEqual((site["etat"], site["pages"]), (ls.CONDITIONS, []))
        self.assertEqual(ls.clause_interdite("Vos données personnelles sont collectées par des procédés automatisés sur le site."), "")
        self.assertEqual(ls.clause_interdite("Aspirateurs, accessoires et robots de cuisine"), "")

    def test_echecs_distingues(self):
        for pages, etat in (({"/": (403, "")}, ls.REFUSE), ({"/": (404, "")}, ls.INJOIGNABLE), ({"/": (200, "This domain is for sale")}, ls.A_VENDRE)):
            self.assertEqual(lire(pages)[0]["etat"], etat)
        site, _ = lire({"/robots.txt": requests.exceptions.SSLError("x")})
        self.assertEqual((site["etat"], site["detail"]), (ls.INJOIGNABLE, "certificat de sécurité invalide"))


def page(titre="", blocs=(), type_="accueil", **meta):
    return {"type": type_, "url": f"https://acme.test/{type_}", "lue_le": LU_LE, "titre": titre, "meta": meta, "jsonld": [], "alts": [], "pied": "",
            "blocs": [list(b) for b in blocs]}


def site(*pages, finale="https://acme.test/", entreprise=0):
    return {"entreprise": entreprise, "adresse": "https://acme.test/", "finale": finale, "etat": ls.LU, "detail": "", "pages": list(pages), "echecs": []}


class AppartenanceTests(SimpleTestCase):
    def controler(self, s, partage=False, **champs):
        return controle_site.controler(s, Entreprise(**{"nom": "Acme Soft", "pays": "FR", "autres_noms": [], **champs}), [], partage)[0]

    def test_confirme(self):
        s = site(page("Acme Soft – logiciels"), finale="https://acmesoft.test/")
        s["adresse"] = s["finale"]
        self.assertEqual(self.controler(s), controle_site.CONFIRME)

    def test_nom_absent(self):
        self.assertEqual(self.controler(site(page("Boulangerie du port"), finale="https://port.test/")), controle_site.NON_CONFIRME)

    def test_domaine_rachete(self):
        s = site(page("Casino en ligne : guide", **{"og:site_name": "Acme Soft"}), finale="https://acmesoft.test/")
        self.assertEqual(self.controler(s), controle_site.NON_CONFIRME)

    def test_cas_douteux(self):
        simple = site(page("Acme Soft"))
        self.assertEqual(self.controler(simple, partage=True), controle_site.A_CONFIRMER)
        self.assertEqual(self.controler(site(page("Acme Soft"), finale="https://autre.test/")), controle_site.A_CONFIRMER)
        self.assertEqual(self.controler(simple, pays="TN"), controle_site.A_CONFIRMER)          # homonyme étranger possible


class ExtractionTests(SimpleTestCase):
    def niveau(self, texte, libelle, genre="texte", section="", page="accueil", **options):
        trouvees = [t for t in x.extraire([[genre, section, texte]], ["Acme Soft"], page=page, **options) if t.libelle == libelle]
        self.assertTrue(trouvees, f"{libelle} non repéré")
        return trouvees[0].niveau

    def test_offre_explicite(self):
        for texte, libelle in (("Nous proposons des services de cybersécurité.", "Cybersécurité"), ("Acme Soft develops computer vision software.", "Vision par ordinateur"),
                               ("Nous sommes spécialisés dans le développement web.", "Développement web")):
            with self.subTest(texte):
                self.assertEqual(self.niveau(texte, libelle), x.EXPLICITE)

    def test_offre_deduite(self):
        self.assertEqual(self.niveau("Nous développons des chatbots pour les banques.", "Traitement du langage naturel"), x.DEDUITE)
        self.assertEqual(self.niveau("Notre solution, propulsée par l'IA, aide les écoles.", "Intelligence artificielle"), x.DEDUITE)

    def test_simple_mention_refusee(self):
        for texte, libelle, section in (
                ("Nous cherchons un développeur Python en CDI.", "Python", ""), ("Notre site est fait avec WordPress.", "WordPress", ""),
                ("Nous utilisons Django et PostgreSQL.", "Django", ""), ("Intelligence artificielle", "Intelligence artificielle", "Nos clients"),
                ("Nous proposons nos produits sans intelligence artificielle.", "Intelligence artificielle", ""),
                ("We help eCommerce teams sell more.", "Commerce en ligne", ""), ("Nous développons un réseau pour un monde porté par la croissance de l'IA : support a growing AI world",
                                                                                   "Intelligence artificielle", "Actualités")):
            with self.subTest(texte):
                self.assertEqual(self.niveau(texte, libelle, section=section), "")

    def test_mots_trompeurs_non_reperes(self):
        blocs = [["texte", "", t] for t in ("Il est recommandé d'arriver tôt.", "Ajouter au panier", "Visitez notre site web", "Imagerie médicale", "Offre SaaS", "J'ai adoré")]
        self.assertEqual(x.extraire(blocs), [])

    def test_intitule_de_service(self):
        blocs = [["titre", "", "Nos services"], ["liste", "Nos services", "Cybersécurité"]]
        self.assertEqual([t.niveau for t in x.extraire(blocs, page="services")], [x.EXPLICITE])
        self.assertEqual([t.niveau for t in x.extraire(blocs[1:], page="a_propos")], [""])

    def test_preuve_complete(self):
        t = x.extraire([["texte", "", "Nous proposons des services de cybersécurité."]], url="https://acme.test/s", page="services", lue_le=LU_LE)[0]
        self.assertEqual((t.phrase, t.url, t.lue_le, t.methode), ("Nous proposons des services de cybersécurité.", "https://acme.test/s", LU_LE, x.METHODE_SITE))


class EnrichissementTests(TestCase):
    def setUp(self):
        self.e = integrer(Fiche("fichier", {"nom": "Acme Soft", "pays": "TN", "site_web": "https://acme.test", "type_organisation": "ENTREPRISE",
                                            "description": "Acme Soft développe des chatbots."}, url="https://annuaire.test/acme",
                                capacites=[{"type": "SERVICE", "libelle": "Cybersécurité", "extrait": "relu"}], fiabilite="VERIFIEE")).entreprise
        self.site = site(page("Acme Soft, Tunis", [["texte", "", "Nous proposons des services de cybersécurité et de développement mobile."]]), entreprise=self.e.pk)
        self.dossier = Path(tempfile.mkdtemp())
        (self.dossier / "sites.jsonl").write_text(json.dumps(self.site) + "\n", encoding="utf-8")

    def commande(self, *args):
        sortie = StringIO()
        call_command("apercu_enrichissement", str(self.dossier), *args, stdout=sortie)
        return sortie.getvalue()

    def decider(self, decision):
        chemin = self.dossier / "propositions.csv"
        with open(chemin, encoding="utf-8-sig", newline="") as f:
            lignes = list(csv.DictReader(f, delimiter=";"))
        for ligne in lignes:
            ligne["decision"] = decision
        with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
            sortie = csv.DictWriter(f, lignes[0], delimiter=";")
            sortie.writeheader()
            sortie.writerows(lignes)
        return lignes

    def test_apercu_n_ecrit_rien(self):
        avant = list(SourceEntreprise.objects.values()), list(CapaciteEntreprise.objects.values())
        self.commande()
        self.assertEqual(avant, (list(SourceEntreprise.objects.values()), list(CapaciteEntreprise.objects.values())))

    def test_sans_decision_refuse(self):
        self.commande()
        with self.assertRaises(CommandError):
            self.commande("--appliquer")

    def test_decision_conservee(self):
        self.commande()
        self.decider("écarter")
        self.commande()
        self.assertEqual({p["decision"] for p in self.decider("garder")}, {"garder"})

    def test_applique_sans_toucher_l_existant(self):
        sources = list(self.e.sources.values())
        existante = CapaciteEntreprise.objects.filter(libelle="Cybersécurité").values().get()
        self.e.refresh_from_db()
        champs = {f.name: getattr(self.e, f.name) for f in Entreprise._meta.fields if f.name != "date_modification"}
        self.commande()
        lignes = self.decider("garder")
        self.assertEqual({p["libelle"] for p in lignes}, {"Développement mobile", "Traitement du langage naturel"})
        self.commande("--appliquer")
        self.assertEqual(sources, list(self.e.sources.filter(source="fichier").values()))
        self.assertEqual(existante, CapaciteEntreprise.objects.filter(libelle="Cybersécurité").values().get())
        apres = Entreprise.objects.get(pk=self.e.pk)
        self.assertEqual(champs, {k: getattr(apres, k) for k in champs})
        mobile = CapaciteEntreprise.objects.get(libelle="Développement mobile")
        self.assertEqual((mobile.preuve, mobile.source.source, mobile.source.url), ("DECLAREE", "site_officiel", "https://acme.test/accueil"))
        self.assertEqual(mobile.source.date_collecte.isoformat(), LU_LE)
        langage = CapaciteEntreprise.objects.get(libelle="Traitement du langage naturel")
        self.assertEqual((langage.preuve, langage.source.source, langage.source.url), ("DEDUITE", "analyse_description", "https://annuaire.test/acme"))
        self.commande("--appliquer")                     # relancer ne change rien
        self.assertEqual(CapaciteEntreprise.objects.count(), 3)

    def test_capacite_exclue_par_un_administrateur(self):
        SourceEntreprise.objects.create(entreprise=self.e, source="saisie_manuelle", date_collecte=timezone.now(),
                                        champs={"capacites_exclues": [["SERVICE", CapaciteEntreprise.cle("Développement mobile")]]})
        self.commande()
        self.assertNotIn("Développement mobile", {p["libelle"] for p in self.decider("garder")})

    def test_site_douteux_ou_hors_perimetre_non_exploite(self):
        self.site["pages"][0]["titre"] = "Boulangerie"
        bilans, propositions, _ = enrichissement.proposer([self.site])
        self.assertNotIn("site_officiel", {p["methode"] for p in propositions})
        Entreprise.objects.update(type_organisation="INVESTISSEUR")
        self.assertEqual(enrichissement.proposer([self.site])[1], [])
