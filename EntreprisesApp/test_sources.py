"""Connecteurs, imports et qualité. Aucun appel réseau : toutes les réponses sont simulées, les organisations fictives."""
import json
import os
import ssl
import tempfile
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

import requests
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from . import jeu_initial
from .fiches import Fiche
from .fusion import integrer
from .importation import ImportInterrompu, importer, simuler, synchroniser
from .models import Entreprise, JournalImport, SourceEntreprise
from .qualite import anomalies, rapport
from .sources import CONNECTEURS
from .sources import http, sites
from .sources.base import OptionInvalide, seule

LEI = "529900T8BM49AURSDO55"


def reponse(contenu, code=200, **entetes):
    r = requests.Response()
    r.status_code = code
    r._content = contenu if isinstance(contenu, bytes) else json.dumps(contenu).encode()
    r.headers.update(entetes)
    return r


def reseau(*reponses):
    """Remplace le réseau : une réponse (ou une exception) par appel, dans l'ordre."""
    return mock.patch("EntreprisesApp.sources.http._session.get", side_effect=list(reponses))


def sans_attente():
    return mock.patch("EntreprisesApp.sources.http.time.sleep")


# ---------------------------------------------------------------- Réponses simulées
def gleif(*lignes, page=1, derniere=1):
    donnees = [{"id": lei, "attributes": {"entity": {
        "legalName": {"name": nom}, "otherNames": [{"name": nom + " Autre"}], "category": categorie, "status": statut,
        "registeredAs": "0012357S", "legalAddress": {"country": "TN", "city": "TUNIS", "addressLines": ["1 rue X", "Lac 2"]}}}}
        for lei, nom, categorie, statut in lignes]
    return reponse({"data": donnees, "meta": {"pagination": {"currentPage": page, "lastPage": derniere}}})


def wd(*triplets):
    e = "http://www.wikidata.org/entity/"
    lignes = []
    for q, k, v, *langue in triplets:
        valeur = {"value": v}
        lignes.append({"c": {"value": e + q}, "k": {"value": k}, "v": valeur, **({"l": {"value": langue[0]}} if langue else {})})
    return reponse({"results": {"bindings": lignes}})


def wd_liste(*qids):
    return reponse({"results": {"bindings": [{"c": {"value": f"http://www.wikidata.org/entity/{q}"}} for q in qids]}})


def ror(*organismes, total=None):
    items = [{"id": f"https://ror.org/{i}", "status": statut, "types": types, "external_ids": [{"type": "wikidata", "all": qids, "preferred": None}],
              "links": [{"type": "website", "value": "http://univ.example.com"}],
              "locations": [{"geonames_details": {"country_code": "TN", "name": "Tunis"}}],
              "names": [{"lang": "en", "types": ["ror_display"], "value": "Example University"}, {"lang": "fr", "types": ["label"], "value": "Université Exemple"}]}
             for i, statut, types, qids in organismes]
    return reponse({"number_of_results": total or len(items), "items": items})


def pmn(*lignes):
    catalogue = {"result": {"metadata_modified": "2025-01-01T00:00", "resources": [
        {"format": "CSV", "url": "https://catalog.data.gov.tn/f.csv", "last_modified": "2025-03-11T20:00"}]}}
    texte = "   ;ENTREPRISE;CODE_SEC;VILLE_SIEGE;ADRESSE;TEL;FAX\n" + "\n".join(
        f"{i};{nom};{code};{ville};Rue Saîd;71 000 000;" for i, (nom, code, ville) in enumerate(lignes, 1))
    return [reponse(catalogue), reponse(texte.encode("cp1252"))]


class HttpTests(SimpleTestCase):
    def test_reessaie_apres_une_limite_de_debit(self):
        with reseau(reponse({}, 429, **{"Retry-After": "7"}), requests.Timeout(), reponse({"ok": 1})), sans_attente() as dormir:
            self.assertEqual(http.lire_json("https://a.example.com"), {"ok": 1})
        self.assertEqual([a.args[0] for a in dormir.call_args_list], [7, 2])

    def test_abandonne_apres_plusieurs_echecs_ou_une_attente_trop_longue(self):
        with reseau(*[reponse({}, 503)] * http.TENTATIVES) as get, sans_attente(), self.assertRaises(http.SourceIndisponible):
            http.lire_json("https://a.example.com")
        self.assertEqual(get.call_count, http.TENTATIVES)
        with reseau(reponse({}, 429, **{"Retry-After": "3600"})) as get, sans_attente(), self.assertRaises(http.SourceIndisponible):
            http.lire_json("https://a.example.com")
        self.assertEqual(get.call_count, 1)

    def test_refus_definitif_sans_nouvel_essai_et_sans_fuite_de_cle(self):
        with reseau(reponse({}, 401)) as get, self.assertRaises(http.SourceRefusee) as e:
            http.lire_json("https://a.example.com/x", {"api_token": "SECRET"})
        self.assertEqual(get.call_count, 1)
        self.assertNotIn("SECRET", str(e.exception))

    def test_json_coupe_traite_comme_une_panne(self):
        with reseau(reponse(b'{"a": [1, TimeoutException'), reponse({"ok": 1})), sans_attente():
            self.assertEqual(http.lire_json("https://a.example.com"), {"ok": 1})


class ConnecteurTests(TestCase):
    def test_gleif(self):
        with reseau(gleif((LEI, "ALPHA SA", "GENERAL", "ACTIVE"), ("X", "Mme Y", "SOLE_PROPRIETOR", "ACTIVE"), ("Z", "Fermée", "GENERAL", "INACTIVE"))):
            j = importer("gleif", {"pays": "TN"})
        e = Entreprise.objects.get()
        self.assertEqual((e.nom, e.lei, e.pays, e.ville, e.adresse, e.identifiant_legal), ("ALPHA SA", LEI, "TN", "Tunis", "1 rue X, Lac 2", "0012357S"))
        self.assertEqual((e.secteur, e.site_web), ("", ""))                       # GLEIF ne les donne pas
        self.assertEqual(j.compteurs["écartées"], 2)
        self.assertNotIn("Mme Y", str(j.messages))                                # une personne : pas même dans le journal

    def test_wikidata(self):
        with reseau(wd_liste("Q1", "Q2", "Q3"), wd(
                ("Q1", "nom", "Alpha", "fr"), ("Q1", "nom", "Alpha Inc", "en"), ("Q1", "description", "éditeur", "fr"),
                ("Q1", "pays", "US"), ("Q1", "pays", "FR"), ("Q1", "pays_siege", "FR"), ("Q1", "ville", "Paris"), ("Q1", "ville", "Lyon"),
                ("Q1", "site", "https://alpha.example.de/"), ("Q1", "site", "https://alpha.example.fr/"), ("Q1", "site", "https://alpha.example.fr/a"),
                ("Q1", "secteur", "logiciel"), ("Q1", "secteur", "conseil"), ("Q1", "produit", "ERP"),
                ("Q1", "type", "http://www.wikidata.org/entity/Q4830453"), ("Q1", "type", "http://www.wikidata.org/entity/Q3487908"),
                ("Q2", "nom", "Dissoute", "fr"), ("Q2", "fin", "2010-01-01"), ("Q3", "pays", "FR"))):
            j = importer("wikidata", {"domaine": "logiciel"})
        e = Entreprise.objects.get()
        self.assertEqual((e.nom, e.autres_noms, e.pays, e.secteur, e.site_web), ("Alpha", ["Alpha Inc"], "FR", "conseil, logiciel", "https://alpha.example.fr"))
        self.assertEqual(e.ville, "")                                             # deux villes : on ne choisit pas
        self.assertEqual(e.type_organisation, "INVESTISSEUR")
        self.assertEqual((e.capacites.get().libelle, e.capacites.get().preuve), ("ERP", "DECLAREE"))
        self.assertEqual(j.compteurs["écartées"], 2)                              # dissoute, sans nom

    def test_ror(self):
        with reseau(ror(("024mpte60", "active", ["funder", "education"], ["Q1"]), ("02j07fr50", "withdrawn", ["education"], []))):
            importer("ror", {"pays": "TN"})
        e = Entreprise.objects.get()
        self.assertEqual((e.nom, e.ror_id, e.wikidata_id, e.type_organisation), ("Université Exemple", "024mpte60", "Q1", "ENSEIGNEMENT"))

    def test_ror_decoupe_quand_une_page_ne_suffit_pas(self):
        vide = [ror()] * (len(CONNECTEURS["ror"].ALPHABET) - 2)
        with reseau(ror(("024mpte60", "active", ["education"], []), total=21), ror(("00abcde12", "active", ["education"], [])),
                    ror(("01abcde12", "active", ["facility"], [])), *vide) as get:
            j = importer("ror", {"pays": "TN"})
        requetes = [a.kwargs["params"]["query.advanced"][-3:] for a in get.call_args_list]
        self.assertEqual(requetes[:3], ["/0*", "00*", "01*"])
        # Même nom, même ville : la seconde fiche est un conflit d'identifiants, elle n'est pas perdue en silence
        self.assertEqual((j.compteurs["lues"], j.compteurs["créée"], j.compteurs["conflit"]), (2, 1, 1))

    def test_certificats_toujours_verifies(self):
        contexte = http._session.get_adapter("https://a.example.com").poolmanager.connection_pool_kw["ssl_context"]
        self.assertTrue(contexte.check_hostname and contexte.verify_mode == ssl.CERT_REQUIRED and http._session.verify)

    def test_data_gov_tn(self):
        lignes = [("STE ALPHA", "S.INF", "TUNIS"), ("ste alpha", "S.INF", "Tunis"), ("BETA", "S.INF", "AUCUN"), ("GAMMA", "ITH", "SFAX"), ("DELTA", "IS", "SFAX")]
        with reseau(*pmn(*lignes)):
            importer("data_gov_tn", {"domaine": "informatique"})
        self.assertEqual({(e.nom, e.ville, e.secteur, e.adresse) for e in Entreprise.objects.all()},
                         {("STE ALPHA", "Tunis", "Services informatiques", "Rue Saîd")})        # BETA : ni ville, ni site, ni identifiant
        self.assertEqual(Entreprise.objects.get().statut_verification, "ANCIENNE")
        self.assertIn("non datées", SourceEntreprise.objects.get().licence)       # la date de mise en ligne n'est pas celle des données
        self.assertNotIn("71 000 000", str(list(SourceEntreprise.objects.values())))
        with reseau(*pmn(*lignes)):
            importer("data_gov_tn", {})
        self.assertEqual(Entreprise.objects.get(nom="DELTA").secteur, "")         # code au sens incertain

    def test_format_change_signale(self):
        with reseau(pmn()[0], reponse(b"a;b\n1;2")), self.assertRaises(ImportInterrompu):
            importer("data_gov_tn", {})
        with reseau(reponse({"autre": 1})), self.assertRaises(ImportInterrompu) as e:
            importer("gleif", {"pays": "TN"})
        self.assertIn("format de réponse inattendu", str(e.exception))

    def test_opencorporates_desactive_sans_cle(self):
        with mock.patch.dict(os.environ, clear=False) as env, reseau() as get:
            os.environ.pop("OPENCORPORATES_API_TOKEN", None)
            with self.assertRaises(OptionInvalide):
                importer("opencorporates", {"pays": "TN"})
            get.assert_not_called()
        self.assertFalse(JournalImport.objects.exists())

    def test_opencorporates_avec_cle(self):
        societe = {"name": "Alpha", "company_number": "7", "jurisdiction_code": "us_ca", "opencorporates_url": "https://opencorporates.com/companies/us_ca/7"}
        with mock.patch.dict(os.environ, {"OPENCORPORATES_API_TOKEN": "SECRET"}), \
                reseau(reponse({"results": {"total_pages": 1, "companies": [{"company": societe}]}})):
            importer("opencorporates", {"pays": "US"})
        self.assertEqual((Entreprise.objects.get().pays, Entreprise.objects.get().identifiant_legal), ("US", "7"))
        self.assertNotIn("SECRET", str(list(JournalImport.objects.values())))

    def test_options_obligatoires(self):
        for source, options in (("wikidata", {}), ("gleif", {}), ("ror", {}), ("fichier", {}), ("wikidata", {"domaine": "inconnu"}), ("gleif", {"pays": "TN", "domaine": "x"})):
            with self.assertRaises(OptionInvalide):
                CONNECTEURS[source]().verifier_options(options)
        self.assertEqual((seule(["a", "a"]), seule(["a", "b"]), seule([])), ("a", "", ""))


class FichierTests(TestCase):
    def fichier(self, contenu, encodage="utf-8"):
        f = tempfile.NamedTemporaryFile("wb", suffix=".csv", delete=False)
        f.write(contenu.encode(encodage))
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_import(self):
        chemin = self.fichier("nom;pays;site_web;services;technologies;source_url;verifiee_le\nAlpha;Tunisie;https://alpha.example.com;Conseil|Formation;Python;"
                              "https://alpha.example.com;2026-12-01\nBeta;TN;;;;;\nGamma;TN;https://g.example.com;;;https://g.example.com;hier\n")
        j = importer("fichier", {"fichier": chemin})
        e = Entreprise.objects.get()
        self.assertEqual((e.pays, sorted(c.libelle for c in e.capacites.all())), ("TN", ["Conseil", "Formation", "Python"]))
        self.assertEqual(e.sources.get().url, "https://alpha.example.com")
        self.assertIn("ligne 3", j.messages[0])                                   # sans origine : écartée
        self.assertIn("Date de vérification invalide", j.messages[1])
        self.assertEqual((e.statut_verification, timezone.localdate(e.date_verification).isoformat()), ("VERIFIEE", "2026-12-01"))

    def test_fichiers_refuses(self):
        for contenu, encodage in (("nom\nA", "utf-8"), ("nom,source_url,typo\nA,https://a.example.com,x", "utf-8"), ("nom,source_url\né,x", "cp1252")):
            with self.assertRaises(OptionInvalide):
                importer("fichier", {"fichier": self.fichier(contenu, encodage)})


class RepriseTests(TestCase):
    PAGES = [((LEI, "Alpha", "GENERAL", "ACTIVE"),), (("213800WSGIIZCXF1P572", "Beta", "GENERAL", "ACTIVE"),)]

    def test_reprise_a_la_page_suivante(self):
        with reseau(gleif(*self.PAGES[0], derniere=2), *[reponse({}, 503)] * http.TENTATIVES), sans_attente(), self.assertRaises(ImportInterrompu):
            importer("gleif", {"pays": "TN"})
        j = JournalImport.objects.get()
        self.assertEqual((j.statut, j.curseur, Entreprise.objects.count()), ("interrompu", {"page": 2}, 1))
        with reseau(gleif(*self.PAGES[1], page=2, derniere=2)) as get:
            j = importer("gleif", {}, reprendre=True)
        self.assertEqual(get.call_args.kwargs["params"]["page[number]"], 2)
        self.assertEqual((j.statut, j.compteurs["lues"], Entreprise.objects.count(), JournalImport.objects.count()), ("termine", 2, 2, 1))
        with self.assertRaises(OptionInvalide):
            importer("gleif", {}, reprendre=True)                                 # plus rien à reprendre

    def test_une_page_en_echec_n_est_pas_enregistree_a_moitie(self):
        from . import importation
        vrai, appels = importation.integrer, []

        def panne(fiche, **options):
            appels.append(fiche)
            if len(appels) == 2:
                raise RuntimeError("coupure")
            return vrai(fiche, **options)
        with reseau(gleif(*self.PAGES[0], *self.PAGES[1])), mock.patch.object(importation, "integrer", panne), self.assertRaises(RuntimeError):
            importer("gleif", {"pays": "TN"})
        self.assertEqual((Entreprise.objects.count(), JournalImport.objects.get().statut, JournalImport.objects.get().compteurs), (0, "interrompu", {}))

    def test_wikidata_reprend_la_liste_gardee(self):
        qids = [f"Q{i}" for i in range(1, 61)]
        lots = [wd(*[x for q in lot for x in ((q, "nom", f"Société {q}", "fr"), (q, "pays", "TN"), (q, "site", f"https://{q}.example.com".lower()))]) for lot in (qids[:50], qids[50:])]
        with reseau(wd_liste(*qids), lots[0], *[reponse({}, 502)] * http.TENTATIVES), sans_attente(), self.assertRaises(ImportInterrompu):
            importer("wikidata", {"pays": "TN"})
        with reseau(lots[1]):
            importer("wikidata", {}, reprendre=True)
        self.assertEqual(Entreprise.objects.count(), 60)

    def test_limite_et_simulation(self):
        with reseau(gleif(*self.PAGES[0], *self.PAGES[1])):
            j = simuler("gleif", {"pays": "TN"})
        self.assertEqual((j.compteurs["créée"], Entreprise.objects.count(), JournalImport.objects.count()), (2, 0, 0))
        with reseau(gleif(*self.PAGES[0], *self.PAGES[1], derniere=5)):
            importer("gleif", {"pays": "TN", "limite": 1})
        self.assertEqual(Entreprise.objects.count(), 1)


class SynchronisationTests(TestCase):
    def setUp(self):
        with reseau(gleif(*RepriseTests.PAGES[0], *RepriseTests.PAGES[1])):
            importer("gleif", {"pays": "TN"})

    def test_relit_les_anciennes_sans_rien_supprimer(self):
        with reseau() as get:
            synchroniser("gleif")
        get.assert_not_called()                                                   # tout est récent
        SourceEntreprise.objects.update(date_collecte=timezone.now() - timedelta(days=40))
        with reseau(gleif((LEI, "Alpha Nouveau", "GENERAL", "ACTIVE"))):
            j = synchroniser("gleif")
        self.assertEqual((j.compteurs["mise à jour"], j.compteurs["introuvables"]), (1, 1))
        self.assertEqual(set(Entreprise.objects.values_list("nom", flat=True)), {"Alpha Nouveau", "Beta"})

    def test_commande_continue_si_une_source_echoue(self):
        SourceEntreprise.objects.update(date_collecte=timezone.now() - timedelta(days=40))
        sortie = StringIO()
        with reseau(*[reponse({}, 500)] * http.TENTATIVES), sans_attente(), self.assertRaises(CommandError):
            call_command("synchroniser_entreprises", stdout=sortie, stderr=StringIO())
        self.assertIn("wikidata : rien à importer", sortie.getvalue())


class QualiteEtCommandesTests(TestCase):
    def lancer(self, *args, **options):
        sortie = StringIO()
        call_command(*args, stdout=sortie, **options)
        return sortie.getvalue()

    def test_anomalies(self):
        with reseau(gleif(*RepriseTests.PAGES[0])):
            importer("gleif", {"pays": "TN"})
        self.assertEqual(anomalies(), [])
        Entreprise.objects.update(secteur="Inventé", lei="123")
        Entreprise.objects.create(nom="Sans origine")
        SourceEntreprise.objects.update(date_collecte=timezone.now() - timedelta(days=400))
        textes = " / ".join(t for _, t in anomalies())
        for attendu in ("valeur sans source : secteur", "lei ignoré", "non revue", "aucune source", "pays inconnu"):
            self.assertIn(attendu, textes)
        self.assertIn("aucune source", self.lancer("valider_entreprises"))

    def test_rapport_vide_et_rempli(self):
        self.assertEqual(rapport()["total"], 0)
        with reseau(gleif(*RepriseTests.PAGES[0])):
            self.assertIn("1 créée", self.lancer("importer_entreprises", "gleif", "--pays", "Tunisie"))
        r = json.loads(self.lancer("rapport_qualite", "--json"))
        self.assertEqual((r["remplissage"]["lei"], r["remplissage"]["secteur"], r["par_pays"], r["avec_identifiant_officiel"]), (100, 0, {"TN": 1}, 1))
        self.assertIn("Remplissage", self.lancer("rapport_qualite"))

    def test_erreurs_de_commande(self):
        for args in (["gleif"], ["gleif", "--pays", "Atlantide"], ["gleif", "--pays", "TN", "--limite", "0"], ["gleif", "--reprendre", "--pays", "TN"], ["gleif", "--reprendre"]):
            with self.assertRaises(CommandError):
                self.lancer("importer_entreprises", *args)


# ---------------------------------------------------------------- Fiabilité et identification minimale
class FiabiliteTests(TestCase):
    def fiche(self, source, identifiant="1", **options):
        champs = {"nom": "Alpha", "pays": "TN", "site_web": "https://alpha.example.com"}
        return Fiche(source=source, champs=champs, identifiant_externe=identifiant, **options)

    def test_la_meilleure_preuve_l_emporte(self):
        e = integrer(self.fiche("data_gov_tn", fiabilite="ANCIENNE")).entreprise
        self.assertEqual((e.statut_verification, e.date_verification), ("ANCIENNE", None))
        e = integrer(self.fiche("wikidata")).entreprise
        self.assertEqual(e.statut_verification, "NON_VERIFIEE")
        e = integrer(self.fiche("ror", fiabilite="VERIFIEE")).entreprise
        self.assertEqual(e.statut_verification, "VERIFIEE")
        self.assertIsNotNone(e.date_verification)
        e = integrer(self.fiche("ror")).entreprise                                # la source ne le garantit plus
        self.assertEqual((e.statut_verification, e.date_verification), ("NON_VERIFIEE", None))

    def test_revue_sans_changement_rafraichit_la_date(self):
        e = integrer(self.fiche("ror", fiabilite="VERIFIEE")).entreprise
        Entreprise.objects.update(date_verification=timezone.now() - timedelta(days=90))
        self.assertEqual(integrer(self.fiche("ror", fiabilite="VERIFIEE")).action, "inchangée")
        e.refresh_from_db()
        self.assertLess(timezone.now() - e.date_verification, timedelta(minutes=1))

    def test_le_choix_de_l_administrateur_l_emporte(self):
        e = integrer(self.fiche("ror", fiabilite="VERIFIEE")).entreprise
        SourceEntreprise.objects.create(entreprise=e, source="saisie_manuelle", date_collecte=timezone.now(), champs={"fiabilite": "NON_VERIFIEE"})
        self.assertEqual(integrer(self.fiche("ror", fiabilite="VERIFIEE", url="https://ror.org/1")).entreprise.statut_verification, "NON_VERIFIEE")

    def test_identification_minimale(self):
        def raison(**champs):
            return Fiche(source="wikidata", champs={"nom": "Alpha", **champs}).insuffisance()
        self.assertEqual(raison(site_web="https://a.example.com"), "pays inconnu")
        self.assertIn("ni site web", raison(pays="TN", ville="Tunis", wikidata_id="Q1"))      # Wikidata seul n'est pas un registre
        for champs in ({"site_web": "https://a.example.com"}, {"lei": LEI}, {"ville": "Tunis", "adresse": "1 rue X"}, {"identifiant_legal": "7"}):
            self.assertEqual(raison(pays="TN", **champs), "")

    def test_gleif_verifie_seulement_si_recoupe_et_a_jour(self):
        for corroboration, statut, attendu in (("FULLY_CORROBORATED", "ISSUED", "VERIFIEE"), ("FULLY_CORROBORATED", "LAPSED", "NON_VERIFIEE"),
                                               ("ENTITY_SUPPLIED_ONLY", "ISSUED", "NON_VERIFIEE")):
            brut = json.loads(gleif((LEI, "ALPHA", "GENERAL", "ACTIVE")).content)["data"][0]
            brut["attributes"]["registration"] = {"corroborationLevel": corroboration, "status": statut}
            self.assertEqual(CONNECTEURS["gleif"]()._fiche(brut, []).fiabilite, attendu)

    def test_enrichir_ne_cree_rien(self):
        with reseau(gleif((LEI, "ALPHA", "GENERAL", "ACTIVE"))):
            j = importer("gleif", {"pays": "TN", "enrichir": True})
        self.assertEqual((Entreprise.objects.count(), j.compteurs["écartées"], j.messages), (0, 1, []))
        integrer(self.fiche("wikidata"))
        with reseau(gleif((LEI, "ALPHA", "GENERAL", "ACTIVE"))):
            importer("gleif", {"pays": "TN", "enrichir": True})
        self.assertEqual((Entreprise.objects.get().lei, Entreprise.objects.get().site_web), (LEI, "https://alpha.example.com"))

    def test_ror_par_domaine(self):
        with reseau(ror(("024mpte60", "active", ["education"], []))) as get:
            importer("ror", {"pays": "TN", "domaine": "enseignement"})
        self.assertIn("AND types:education AND", get.call_args.kwargs["params"]["query.advanced"])


class SitesTests(SimpleTestCase):
    def verifier(self, page, robots=(404, "", ""), nom="Alpha Soft", adresse="https://www.alphasoft.example.com"):
        sites.probleme.cache_clear()
        with mock.patch.object(sites, "_texte", side_effect=[robots, page]):
            return sites.probleme(adresse, nom)

    def test_site_reconnu(self):
        ok = (200, "https://www.alphasoft.example.com/fr", "<title>AlphaSoft &amp; associés</title>")
        self.assertEqual(self.verifier(ok), "")
        self.assertEqual(self.verifier(ok, robots=(200, "", "User-agent: *\nDisallow: /admin")), "")

    def test_sites_refuses(self):
        a = "https://www.alphasoft.example.com"
        self.assertIn("robots.txt", self.verifier((200, a, "Alpha Soft"), robots=(200, "", "User-agent: *\nDisallow: /")))
        self.assertIn("code 404", self.verifier((404, a, "Alpha Soft")))
        self.assertIn("à vendre", self.verifier((200, a, "Alpha Soft : this domain is for sale. Buy this domain")))
        self.assertIn("ne mentionne pas", self.verifier((200, a, "Autre société")))
        self.assertIn("ne mentionne pas", self.verifier((200, a, "Bienvenue sur alphasoft.example.com")))      # l'adresse ne prouve rien
        self.assertIn("sans réponse", self.verifier(requests.ConnectionError()))


def startup(nom, secteur="EdTech", label="05/2021", site="https://{}.example.com", desc="Plateforme &amp; outils"):
    return {"name": nom, "sector": secteur, "industry": secteur, "label": label, "desc": desc, "creation_year": "2020", "logo": "x",
            "website": site and site.format(nom.split()[0].lower()), "founders": ["Personne Privée"], "email": "prive@example.com", "phone": "71000000"}


def controles(**soucis):
    return mock.patch("EntreprisesApp.sources.startup_tunisia.problemes", side_effect=lambda couples: [soucis.get(nom, "") for _, nom in couples])


class StartupTunisiaTests(TestCase):
    def test_import(self):
        lignes = [startup("Alpha : la plateforme"), startup("Beta", site=None), startup("Gamma"), startup("Delta", "Fintech")]
        with reseau(reponse(lignes)), controles(Gamma="site web sans réponse"):
            j = importer("startup_tunisia", {"domaine": "education"})
        e = Entreprise.objects.get()
        self.assertEqual((e.nom, e.autres_noms, e.pays, e.secteur, e.description, e.statut_verification),
                         ("Alpha", ["Alpha : la plateforme"], "TN", "Éducation numérique", "Plateforme & outils", "VERIFIEE"))
        self.assertEqual(j.compteurs["écartées"], 2)
        tout = str(list(SourceEntreprise.objects.values())) + str(j.messages)
        for prive in ("Personne Privée", "prive@example.com", "71000000"):
            self.assertNotIn(prive, tout)

    def test_ia_et_ordre(self):
        lignes = [startup("Ancienne", label="01/2019", desc="Outil d'IA"), startup("Récente", label="02/2025", desc="AI platform"),
                  startup("Hors", desc="J'ai une idée")]
        with reseau(reponse(lignes)), controles():
            importer("startup_tunisia", {"domaine": "ia", "limite": 1})
        self.assertEqual(Entreprise.objects.get().nom, "Récente")

    def test_plafond_par_secteur(self):
        lignes = [startup(f"Ed{i}") for i in range(4)] + [startup("Fin", "Fintech")]
        with reseau(reponse(lignes)), controles(Ed0="site web sans réponse"):
            importer("startup_tunisia", {"par_secteur": 2})
        self.assertEqual(set(Entreprise.objects.values_list("nom", flat=True)), {"Ed1", "Ed2", "Fin"})

    def test_structures_d_accompagnement(self):
        page = """<h3 class="program-title"> Hub Exemple </h3><div class="localisation"><i></i> <span>Sfax</span></div>
            <div class="desc"><p>Incubateur &amp; espace</p></div><a href="https://www.facebook.com/x"><i class="fa-facebook-f"></i></a>
            <a href="https://hub.example.com"><i class="fas fa-globe"></i></a><a href="mailto:prive@example.com"></a>
            <h3 class="program-title">Sans site</h3><a href="https://www.facebook.com/y"><i class="fa-facebook-f"></i></a>"""
        with reseau(reponse(page.encode()), reponse(b"<html></html>")), controles():
            importer("startup_tunisia", {"domaine": "accompagnement"})
        e = Entreprise.objects.get()
        self.assertEqual((e.nom, e.ville, e.site_web, e.type_organisation, e.description),
                         ("Hub Exemple", "Sfax", "https://hub.example.com", "INCUBATEUR", "Incubateur & espace"))

    def test_format_change_et_pays(self):
        with reseau(reponse([{"titre": "x"}])), self.assertRaises(ImportInterrompu):
            importer("startup_tunisia", {})
        with self.assertRaises(OptionInvalide):
            CONNECTEURS["startup_tunisia"]().verifier_options({"pays": "FR"})


class JeuInitialTests(TestCase):
    PLAN = [("wikidata", {"domaine": "logiciel"}), ("gleif", {"pays": "TN", "enrichir": True})]

    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.dossier = Path(dossier.name)

    def lancer(self, *args):
        sortie = StringIO()
        call_command("charger_jeu_initial", *args, str(self.dossier), stdout=sortie)
        return sortie.getvalue()

    def apercu(self):
        def lire(url, params=None, **options):                                    # sources lues en parallèle : l'ordre varie
            if "gleif" in url:
                return json.loads(gleif((LEI, "ALPHA", "GENERAL", "ACTIVE"), ("X", "SEULE", "GENERAL", "ACTIVE")).content)
            details = [("Q1", "nom", "Alpha", "fr"), ("Q1", "pays", "TN"), ("Q1", "site", "https://alpha.example.com"), ("Q2", "nom", "=Beta", "fr"),
                       ("Q2", "pays", "FR"), ("Q2", "site", "https://beta.example.com"), ("Q3", "nom", "Sans pays", "fr")]
            return json.loads((wd(*details) if "?k" in params["query"] else wd_liste("Q1", "Q2", "Q3")).content)
        with mock.patch("EntreprisesApp.jeu_initial.PLAN", self.PLAN), mock.patch("EntreprisesApp.sources.gleif.lire_json", lire), \
                mock.patch("EntreprisesApp.sources.wikidata.lire_json", lire):
            return self.lancer("--apercu")

    def test_apercu_puis_import_identique_sans_reseau(self):
        self.assertIn("Rien n'a été enregistré", self.apercu())
        self.assertEqual((Entreprise.objects.count(), JournalImport.objects.count()), (0, 0))
        contenu = (self.dossier / "apercu.csv").read_text(encoding="utf-8-sig")
        self.assertIn("Alpha;", contenu)
        self.assertIn("'=Beta;", contenu)                                         # pas de formule dans Excel
        self.assertIn("Sans pays : pays inconnu", (self.dossier / "a_verifier.txt").read_text(encoding="utf-8"))
        with reseau() as get:
            self.lancer("--importer")
        get.assert_not_called()
        self.assertEqual(dict(Entreprise.objects.values_list("nom", "lei")), {"Alpha": LEI, "=Beta": ""})
        self.assertEqual(JournalImport.objects.filter(statut="termine").count(), 2)
        lu_le = datetime.fromisoformat(json.loads((self.dossier / "instantane.json").read_text(encoding="utf-8"))["date"])
        self.assertEqual(set(SourceEntreprise.objects.values_list("date_collecte", flat=True)), {lu_le})      # lecture, pas import
        self.lancer("--importer")                                                 # relancer ne crée pas de doublon
        self.assertEqual(Entreprise.objects.count(), 2)

    def test_exclusions_et_apercu_perime(self):
        self.apercu()
        (self.dossier / "exclusions.txt").write_text("alpha\n", encoding="utf-8")
        self.lancer("--importer")
        self.assertEqual(Entreprise.objects.get().nom, "=Beta")
        chemin = self.dossier / "instantane.json"
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
        donnees["date"] = (timezone.now() - timedelta(days=8)).isoformat()
        chemin.write_text(json.dumps(donnees), encoding="utf-8")
        with self.assertRaises(CommandError):
            self.lancer("--importer")

    def test_import_sans_apercu(self):
        with self.assertRaises(CommandError):
            self.lancer("--importer")

    def test_corrections_apres_relecture(self):
        fiches = [Fiche("wikidata", {"nom": "B3", "pays": "BE"}), Fiche("ror", {"nom": "Hôpital", "site_web": "http://www.tunisien.tn"})]
        rejets = []
        gardees = jeu_initial._relire(fiches, rejets)
        self.assertEqual([(f.get("nom"), f.get("site_web")) for f in gardees], [("Hôpital", "")])
        self.assertIn("B3", rejets[0])

    def test_fichier_fourni_valide(self):
        """Le fichier livré avec le projet : chaque ligne passe tous les contrôles, avec une origine et une date."""
        page, = CONNECTEURS["fichier"]().pages({"fichier": str(jeu_initial.FICHIER)}, {})
        self.assertEqual((page.rejets, [a for f in page.fiches for a in f.avertissements]), ([], []))
        for f in page.fiches:
            self.assertEqual((f.insuffisance(), f.fiabilite, bool(f.url and f.verifiee_le)), ("", "VERIFIEE", True), f.get("nom"))
