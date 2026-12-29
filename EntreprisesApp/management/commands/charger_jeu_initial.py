"""
Charge le jeu de données initial (voir EntreprisesApp/jeu_initial.py), en deux temps.

    python manage.py charger_jeu_initial --apercu DOSSIER     interroge les sources, n'écrit rien en base ;
                                                             crée DOSSIER/apercu.csv, a_verifier.txt et instantane.json
    python manage.py charger_jeu_initial --importer DOSSIER   importe exactement cet aperçu, sans rappeler les sources

Pour écarter des organisations de l'aperçu : mettez leurs noms, un par ligne, dans DOSSIER/exclusions.txt.
"""
import csv
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from EntreprisesApp.jeu_initial import appliquer, lignes_apercu, preparer
from EntreprisesApp.normalisation import cle_nom
from EntreprisesApp.qualite import rapport
from EntreprisesApp.sources.base import OptionInvalide
from EntreprisesApp.sources.http import SourceIndisponible, SourceRefusee


def _titre(journal):
    options = ", ".join(f"{v}" if c != "enrichir" else "enrichissement" for c, v in journal.options.items())
    return f"{journal.source} ({options})"


class Command(BaseCommand):
    help = "Prépare un aperçu du jeu de données initial, puis l'importe."

    def add_arguments(self, parser):
        groupe = parser.add_mutually_exclusive_group(required=True)
        groupe.add_argument("--apercu", metavar="DOSSIER")
        groupe.add_argument("--importer", metavar="DOSSIER")

    def handle(self, *args, **o):
        dossier = Path(o["apercu"] or o["importer"])
        if o["apercu"]:
            dossier.mkdir(parents=True, exist_ok=True)
            try:
                instantane = preparer(suivi=lambda e: self.stdout.write(f"  … {e['source']} {e['options']} : {len(e['fiches'])} fiches"))
            except (OptionInvalide, SourceIndisponible, SourceRefusee) as e:
                raise CommandError(f"{e} Rien n'a été enregistré : relancez la commande.")
            (dossier / "instantane.json").write_text(json.dumps(instantane, ensure_ascii=False), encoding="utf-8")
        else:
            try:
                instantane = json.loads((dossier / "instantane.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise CommandError(f"Aucun aperçu lisible dans {dossier} : lancez d'abord --apercu.")
        self._exclure(instantane, dossier)

        try:
            journaux, (bilan, lignes) = appliquer(instantane, simulation=bool(o["apercu"]),
                                                  bilan=lambda: (rapport(), list(lignes_apercu())))
        except ValueError as e:
            raise CommandError(str(e))
        for j in journaux:
            self.stdout.write(f"{_titre(j)} : " + (", ".join(f"{n} {c}" for c, n in j.compteurs.items() if n) or "rien"))
        if o["apercu"]:
            self._ecrire(dossier, lignes, journaux)
        self.stdout.write(json.dumps(bilan, ensure_ascii=False, indent=1))
        self.stdout.write(self.style.SUCCESS(
            f"Aperçu de {bilan['total']} organisations dans {dossier}. Rien n'a été enregistré en base." if o["apercu"]
            else f"Import terminé : {bilan['total']} organisations en base."))

    @staticmethod
    def _exclure(instantane, dossier):
        fichier = dossier / "exclusions.txt"
        if fichier.is_file():
            exclus = {cle_nom(ligne) for ligne in fichier.read_text(encoding="utf-8-sig").splitlines() if ligne.strip()}
            for etape in instantane["etapes"]:
                etape["fiches"] = [f for f in etape["fiches"] if cle_nom(f["champs"]["nom"]) not in exclus]

    @staticmethod
    def _ecrire(dossier, lignes, journaux):
        if lignes:
            with open(dossier / "apercu.csv", "w", encoding="utf-8-sig", newline="") as f:      # BOM et « ; » : Excel français
                ecrivain = csv.DictWriter(f, lignes[0], delimiter=";")
                ecrivain.writeheader()
                # Une cellule qui commence par = + - @ serait exécutée comme une formule par Excel
                ecrivain.writerows({c: f"'{v}" if v[:1] in ("=", "+", "-", "@") else v for c, v in x.items()} for x in lignes)
        with open(dossier / "a_verifier.txt", "w", encoding="utf-8") as f:
            for j in journaux:
                f.write(f"== {_titre(j)}\n" + "".join(f"{m}\n" for m in j.messages))
