"""
Validation du code PlantUML avec le plantuml.jar local (java -jar plantuml.jar -syntax).

Le jar est lancé hors-ligne : rien n'est envoyé à un serveur. Si Java ou le jar sont absents,
on retombe sur un contrôle structurel minimal et le résultat est marqué « non vérifié »
(le pipeline continue, mais l'utilisateur est prévenu dans les avertissements).
"""
import hashlib
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings


@dataclass
class Verification:
    valide: bool
    erreur: str = ""
    ligne: int | None = None
    verifie: bool = True          # False = contrôle réel impossible (pas de Java / de jar)


def jar_disponible():
    """Java installé ET jar présent et lisible (un téléchargement interrompu donne un zip invalide)."""
    jar = Path(settings.PLANTUML_JAR)
    return jar.is_file() and zipfile.is_zipfile(jar) and shutil.which(settings.PLANTUML_JAVA) is not None


def _controle_minimal(code):
    code = code.strip()
    if not code.startswith("@startuml") or not code.endswith("@enduml"):
        return Verification(False, "Le code doit commencer par @startuml et finir par @enduml.", None, False)
    return Verification(True, verifie=False)


def verifier(code):
    """Vérifie la syntaxe d'un diagramme PlantUML. Ne lève jamais d'exception."""
    minimal = _controle_minimal(code)
    if not minimal.valide or not jar_disponible():
        return minimal
    try:
        res = subprocess.run(
            [settings.PLANTUML_JAVA, "-Djava.awt.headless=true", "-jar", str(settings.PLANTUML_JAR), "-syntax"],
            input=code.encode("utf-8"), capture_output=True, timeout=settings.PLANTUML_TIMEOUT,
        )
    except (subprocess.TimeoutExpired, OSError) as e:
        return Verification(True, f"vérification impossible ({e})", None, False)
    sortie = res.stdout.decode("utf-8", "replace").strip().splitlines()
    # Sortie de -syntax : « ERROR », numéro de ligne, message  — ou le type de diagramme si tout va bien
    if sortie and sortie[0].strip() == "ERROR":
        # Le numéro renvoyé par -syntax est un index base 0 : la ligne réelle est n + 1
        ligne = int(sortie[1]) + 1 if len(sortie) > 1 and sortie[1].strip().isdigit() else None
        message = " ".join(sortie[2:]).strip() or "Erreur de syntaxe"
        return Verification(False, message, ligne)
    if not sortie:
        # Aucune sortie : jar illisible ou Java en erreur. On ne peut PAS conclure que le code est valide.
        detail = res.stderr.decode("utf-8", "replace").strip().splitlines()[:1]
        return Verification(True, f"vérification impossible ({detail[0] if detail else 'jar inutilisable'})", None, False)
    return Verification(True)


def formater_erreur(v: Verification, code=""):
    """Texte lisible pour l'utilisateur ou le LLM (avec la ligne fautive si connue)."""
    if v.ligne and code:
        lignes = code.splitlines()
        if 0 < v.ligne <= len(lignes):
            return f"ligne {v.ligne} : {v.erreur} → « {lignes[v.ligne - 1].strip()} »"
    return f"ligne {v.ligne} : {v.erreur}" if v.ligne else v.erreur


# ---------------------------------------------------------------------------
# Rendu (aperçu et exports) : jar local (Graphviz ou Smetana) puis plantuml.com en dernier secours
# ---------------------------------------------------------------------------

FORMATS = {"svg": "image/svg+xml", "png": "image/png", "pdf": "application/pdf"}
SERVEUR_PUBLIC = "https://www.plantuml.com/plantuml"
TAILLE_MAX_CODE = 100_000


@dataclass
class Rendu:
    ok: bool
    contenu: bytes = b""
    erreur: str = ""
    ligne: int | None = None
    moteur: str = ""          # "graphviz" | "smetana" | "plantuml.com"


def chemin_dot():
    """Chemin de l'exécutable Graphviz `dot`, ou None. Ordre : réglage GRAPHVIZ_DOT (chemin ou nom), PATH,
    puis les dossiers d'installation habituels de Windows (winget/installeur n'ajoutent pas toujours dot au PATH)."""
    reglage = getattr(settings, "GRAPHVIZ_DOT", "") or "dot"
    trouve = shutil.which(reglage)
    if trouve:
        return trouve
    for dossier in sorted(Path("C:/Program Files").glob("Graphviz*/bin"), reverse=True) +             sorted(Path("C:/Program Files (x86)").glob("Graphviz*/bin"), reverse=True):
        if (dossier / "dot.exe").is_file():
            return str(dossier / "dot.exe")
    return None


def graphviz_disponible():
    return chemin_dot() is not None


def moteur_local():
    """Graphviz s'il est installé (meilleure mise en page), sinon Smetana (moteur 100 % Java inclus dans le jar)."""
    choix = getattr(settings, "PLANTUML_LAYOUT", "auto")
    if choix == "graphviz" or (choix == "auto" and graphviz_disponible()):
        return "graphviz"
    return "smetana"


def _rendre_local(code, fmt, moteur):
    cmd = [settings.PLANTUML_JAVA, "-Djava.awt.headless=true", "-jar", str(settings.PLANTUML_JAR),
           "-pipe", f"-t{fmt}", "-stdrpt:2", "-charset", "UTF-8"]
    if moteur == "graphviz":
        dot = chemin_dot()
        if not dot:
            raise OSError("Graphviz introuvable")
        cmd += ["-graphvizdot", dot]
    elif "!pragma layout" not in code:
        cmd.append("-Playout=smetana")      # option de ligne de commande : ne décale pas les numéros de ligne
    res = subprocess.run(cmd, input=code.encode("utf-8"), capture_output=True, timeout=settings.PLANTUML_TIMEOUT)
    rapport = res.stderr.decode("utf-8", "replace")
    # Code de sortie 200 ou rapport « fichier:ligne:error:message » = erreur de syntaxe
    trouve = re.search(r":(\d+):error:(.+)", rapport)
    if trouve or res.returncode == 200:
        ligne = int(trouve.group(1)) if trouve else None
        return Rendu(False, erreur=(trouve.group(2).strip() if trouve else "Erreur de syntaxe"), ligne=ligne, moteur=moteur)
    if not res.stdout:
        raise OSError(rapport.strip()[:200] or "aucune sortie du jar")
    if moteur == "graphviz" and (b"Cannot find Graphviz" in res.stdout or b"Dot executable" in res.stdout[:4000]):
        raise OSError("Graphviz inutilisable")      # le jar affiche l'erreur dans l'image : on bascule sur Smetana
    return Rendu(True, res.stdout, moteur=moteur)


def _rendre_serveur(code, fmt):
    import requests
    if fmt not in ("svg", "png"):
        return Rendu(False, erreur="Ce format n'est pas disponible sans plantuml.jar local.", moteur="plantuml.com")
    url = f"{SERVEUR_PUBLIC}/{fmt}/~h{code.encode('utf-8').hex()}"
    rep = requests.get(url, timeout=20)
    if rep.status_code == 400:
        return Rendu(False, erreur="Erreur de syntaxe (détail indisponible sans plantuml.jar local).", moteur="plantuml.com")
    rep.raise_for_status()
    return Rendu(True, rep.content, moteur="plantuml.com")


_cache = {}


def rendre(code, fmt="svg"):
    """Rend un diagramme (svg, png ou pdf). Ne lève jamais d'exception : renvoie un Rendu(ok=False, erreur=...).

    Ordre : plantuml.jar local (Graphviz si présent, sinon Smetana) ; si le jar est absent ou plante,
    serveur public plantuml.com (svg/png seulement). Les derniers rendus sont gardés en cache mémoire."""
    if fmt not in FORMATS:
        return Rendu(False, erreur=f"Format inconnu : {fmt}")
    code = code.strip()
    if len(code) > TAILLE_MAX_CODE:
        return Rendu(False, erreur="Le code est trop long.")
    minimal = _controle_minimal(code)
    if not minimal.valide:
        return Rendu(False, erreur=minimal.erreur)
    cle = (hashlib.sha1(code.encode("utf-8")).hexdigest(), fmt, moteur_local())
    if cle in _cache:
        return _cache[cle]
    resultat = None
    if jar_disponible():
        # Graphviz d'abord, puis Smetana si Graphviz est absent ou en échec, puis plantuml.com
        for moteur in dict.fromkeys([moteur_local(), "smetana"]):
            try:
                resultat = _rendre_local(code, fmt, moteur)
                break
            except (subprocess.TimeoutExpired, OSError):
                resultat = None             # moteur suivant, puis serveur public
    if resultat is None:
        try:
            resultat = _rendre_serveur(code, fmt)
        except Exception as e:  # noqa: BLE001 - réseau coupé, etc.
            return Rendu(False, erreur=f"Rendu impossible : {e}")
    if resultat.ok:
        if len(_cache) > 64:
            _cache.pop(next(iter(_cache)))
        _cache[cle] = resultat
    return resultat
