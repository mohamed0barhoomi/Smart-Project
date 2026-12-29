"""
Refait donnees/specialites_etablissements.json : ce que chaque établissement étudie et enseigne. N'écrit rien en base.

    python manage.py lire_specialites                                 publications (OpenAlex, sans clé, 1 requête pour 50 établissements)
    python manage.py lire_specialites --sites apercu_enrichissement   ajoute les programmes, depuis les pages d'accueil DÉJÀ lues par lire_sites
"""
import csv
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from EntreprisesApp import specialites
from EntreprisesApp.correspondance import normaliser
from EntreprisesApp.importation import SourceIndisponible, SourceRefusee
from EntreprisesApp.models import Entreprise
from EntreprisesApp.sources.http import lire_json

API = "https://api.openalex.org/institutions"
CONTROLE_OK = "contrôle du site seulement"            # issue de l'étape 5 bis : site confirmé, capacités hors périmètre


class Command(BaseCommand):
    help = "Spécialités des établissements d'enseignement (publications et programmes)."

    def add_arguments(self, parser):
        parser.add_argument("--sites", metavar="DOSSIER", help="Dossier de lire_sites (sites.jsonl et sites.csv)")

    def handle(self, *args, **options):
        ecoles = {e.ror_id: e for e in Entreprise.objects.filter(type_organisation="ENSEIGNEMENT").exclude(ror_id="")}
        resultat, rors = {}, sorted(ecoles)
        for debut in range(0, len(rors), 50):
            try:
                reponse = lire_json(API, {"per-page": 50, "select": "id,ror,works_count,topics", "filter": "ror:" + "|".join(rors[debut:debut + 50])})
            except (SourceIndisponible, SourceRefusee) as e:
                raise CommandError(f"{e} Le fichier existant n'est pas modifié.")
            for x in reponse["results"]:
                sujets = {}
                for t in x.get("topics") or []:
                    cle = (t["field"]["display_name"], t["subfield"]["display_name"])
                    sujets[cle] = sujets.get(cle, 0) + t["count"]
                ror = x["ror"].rsplit("/", 1)[-1]
                resultat[ror] = {"nom": ecoles[ror].nom, "publications": x["works_count"], "url": x["id"],
                                 "recherche": [{"champ": c, "sous_champ": s, "publications": n} for (c, s), n in sorted(sujets.items(), key=lambda k: (-k[1], k[0]))]}
        if options["sites"]:
            self._programmes(Path(options["sites"]), {e.pk: e for e in ecoles.values()}, resultat)
        contenu = {"sources": {"recherche": "OpenAlex (CC0 1.0), institutions rapprochées par identifiant ROR ; au plus 25 sujets principaux par établissement",
                               "programmes": "page d'accueil de l'établissement, lue par lire_sites, site confirmé"},
                   "lu_le": timezone.localdate().isoformat(), "etablissements": dict(sorted(resultat.items()))}
        specialites.FICHIER.write_text(json.dumps(contenu, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        specialites.donnees.cache_clear()
        avec = sum(bool(x.get("recherche")) for x in resultat.values()), sum(bool(x.get("programmes")) for x in resultat.values())
        self.stdout.write(self.style.SUCCESS(f"{len(ecoles)} établissement(s) : {avec[0]} avec des publications, {avec[1]} avec des programmes."))

    @staticmethod
    def _programmes(dossier, ecoles, resultat):
        with open(dossier / "sites.csv", encoding="utf-8-sig") as f:
            confirmes = {int(l["entreprise"]) for l in csv.DictReader(f, delimiter=";") if l["issue_site"] == CONTROLE_OK}
        with open(dossier / "sites.jsonl", encoding="utf-8") as f:
            for site in map(json.loads, f):
                if site["entreprise"] not in confirmes or site["entreprise"] not in ecoles or not site["pages"]:
                    continue
                page, ecole = site["pages"][0], ecoles[site["entreprise"]]
                textes = specialites.programmes([page["meta"].get("description", ""), *(b[2] for b in page["blocs"])], normaliser)
                if textes:
                    resultat.setdefault(ecole.ror_id, {"nom": ecole.nom, "publications": 0, "recherche": []}).update(
                        {"programmes": textes, "url_programmes": page["url"], "programmes_lus_le": page["lue_le"][:10]})
