"""
Compare les recommandations à des réponses écrites à l'avance (donnees/evaluation_recommandations.json).

    python manage.py evaluer_recommandations                     projets de mise au point : ils ont servi à régler les règles
    python manage.py evaluer_recommandations --jeu evaluation    projets gardés à part : ils n'ont jamais servi à régler les règles
    ... --detail                                                 montre chaque erreur

Compté comme proposé : force forte ou moyenne. Juste : attendu ou acceptable. Manqué : attendu mais absent ou faible.
    précision   part des propositions qui sont justes            (peu de fausses propositions)
    rappel      part des organisations attendues retrouvées      (peu d'oublis)
    F1          moyenne harmonique des deux
"""
import json
from collections import defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand

from EntreprisesApp import recommandation as reco, scenarios_fictifs
from EntreprisesApp.models import Entreprise
from EntreprisesApp.profil_organisation import lire_toutes

FICHIER = Path(__file__).resolve().parents[2] / "donnees" / "evaluation_recommandations.json"
ETABLISSEMENTS = "ETABLISSEMENTS"
ORDRE = [reco.CONCURRENT, reco.CLIENT, reco.PARTENAIRE, reco.PRESTATAIRE, reco.INVESTISSEUR, ETABLISSEMENTS]


def jeu(nom):
    """{code: (scénario, réponses)}"""
    contenu = json.loads(FICHIER.read_text(encoding="utf-8"))
    scenarios = {**scenarios_fictifs.CALIBRAGE, **scenarios_fictifs.CONTROLE, **scenarios_fictifs.FINAL, **scenarios_fictifs.NEGATIFS}
    # Les premiers projets de mise au point n'ont ici que leurs réponses : leur texte est dans scenarios_fictifs.py
    return {c: ((x["nom"], x["description"], x["besoins"]), x["reponses"]) if "besoins" in x else (scenarios[c], x) for c, x in contenu[nom].items()}


def noter(projets, organisations, evaluer=reco.evaluer, projet=reco.Projet):
    """[(projet, relation, propositions justes, fausses, manquées {nom: « absente » ou « faible »})]"""
    lignes = []
    for code, (scenario, reponses) in projets.items():
        resultat, vus = evaluer(projet(scenarios_fictifs.passages(scenario)), organisations), defaultdict(dict)
        for categorie, liste in resultat.par_categorie.items():
            for x in liste:
                cle = ETABLISSEMENTS if x.entreprise.type_organisation == "ENSEIGNEMENT" else categorie
                if x.force != reco.FAIBLE or x.entreprise.nom not in vus[cle]:
                    vus[cle][x.entreprise.nom] = x.force
        for categorie in ORDRE:
            attendus, acceptables = (reponses.get(categorie, {}).get(k, []) for k in ("attendus", "acceptables"))
            proposes = [n for n, force in vus[categorie].items() if force != reco.FAIBLE]
            justes = [n for n in proposes if n in attendus or acceptables == "*" or n in acceptables]
            manques = {n: "faible" if n in vus[categorie] else "absente" for n in attendus if n not in proposes}
            lignes.append((code, categorie, justes, [n for n in proposes if n not in justes], manques, len(attendus)))
    return lignes


class Command(BaseCommand):
    help = "Mesure les recommandations sur des projets fictifs dont les réponses ont été écrites à l'avance."

    def add_arguments(self, parser):
        parser.add_argument("--jeu", choices=["developpement", "evaluation"], default="developpement")
        parser.add_argument("--detail", action="store_true")

    def handle(self, *args, **options):
        lignes = noter(jeu(options["jeu"]), lire_toutes(Entreprise.objects.all()))
        self.stdout.write(f"{'relation':16}{'proposées':>10}{'justes':>8}{'fausses':>9}{'précision':>11}{'attendues':>11}{'trouvées':>10}{'rappel':>8}{'F1':>7}")
        for categorie in [*ORDRE, None]:
            du = [l for l in lignes if categorie in (None, l[1])]
            justes, fausses, manques, attendus = (sum(f(l) for l in du) for f in (lambda l: len(l[2]), lambda l: len(l[3]), lambda l: len(l[4]), lambda l: l[5]))
            pc = lambda n, total: f"{n / total:.0%}" if total else "-"
            precision, rappel = (justes / (justes + fausses) if justes + fausses else 0), ((attendus - manques) / attendus if attendus else 0)
            f1 = f"{2 * precision * rappel / (precision + rappel):.0%}" if attendus and precision + rappel else "-"
            self.stdout.write(f"{categorie or 'TOTAL':16}{justes + fausses:10}{justes:8}{fausses:9}{pc(justes, justes + fausses):>11}{attendus:11}{attendus - manques:10}{pc(attendus - manques, attendus):>8}{f1:>7}")
        if options["detail"]:
            for code, categorie, justes, fausses, manques, _ in lignes:
                if justes or fausses or manques:
                    self.stdout.write(f"\n{code} / {categorie}\n  justes   : {', '.join(justes)}\n  FAUSSES  : {', '.join(fausses)}\n  MANQUÉES : {', '.join(f'{n} ({e})' for n, e in manques.items())}")
