# SmartProjects

Plateforme Django : l'utilisateur décrit son projet dans un **chat** ; SmartProjects génère les
**besoins fonctionnels / non fonctionnels**, le **diagramme de cas d'utilisation** et le **diagramme de classes**
(pipeline IA avec Groq + PlantUML). Tout est ensuite consultable, recherchable, modifiable
(éditeur PlantUML avec aperçu en direct, historique des versions, export PNG/SVG/PDF) et supprimable.

## Fonctionnalités

- **Comptes** : inscription, connexion, déconnexion ; chaque utilisateur ne voit que ses projets.
- **Projets, besoins, diagrammes** : CRUD complet, confirmation par fenêtre modale avant toute suppression.
- **Tableau de bord** : statistiques (projets, BF, BNF, diagrammes), projets récents, répartition des BNF par catégorie.
- **Recherche et filtres** : recherche globale (en-tête), filtres combinables par mot-clé, type, catégorie ISO 25010,
  priorité, période, tri, pagination (projets, besoins, recherche).
- **Pipeline IA** : analyse → besoins (ISO 25010, MoSCoW) → diagrammes ; sortie structurée validée (Pydantic),
  compilation PlantUML avec boucle de correction, contrôles de cohérence, questions de clarification si le prompt est vague,
  barre de progression, générateur historique conservé comme secours.
- **Éditeur de diagrammes** : CodeMirror 6 (coloration, autocomplétion, erreurs soulignées), aperçu en direct,
  zoom / plein écran, fonctionne **hors ligne** (CodeMirror est hébergé dans `static/vendor/codemirror/`), sauvegarde automatique, historique des versions avec restauration, « Améliorer avec l'IA »,
  export PNG / SVG / PDF / `.puml`.
- **Interface** : design system (tokens CSS), mode clair / sombre mémorisé, menu latéral repliable, fil d'Ariane,
  toasts, états vides / erreur / chargement, vue tableau ou cartes des besoins avec **édition inline**,
  responsive (bureau en priorité, tablette OK), accessibilité (lien d'évitement, focus visible, ARIA, clavier).

## Prérequis

| Outil | Rôle | Obligatoire ? |
|---|---|---|
| Python 3.12+ | Django 5.2 | oui |
| Dépendances `requirements.txt` | `django`, `python-dotenv`, `requests`, `pydantic` | oui |
| Clé API Groq (gratuite) | génération IA | non (sans elle, tout fonctionne sauf le chat IA) |
| Java 11+ et `tools/plantuml.jar` | rendu local, validation, exports PNG/PDF | recommandé (sinon repli sur plantuml.com, SVG/PNG seulement) |
| Graphviz (`dot`) | mise en page PlantUML optimale | non : ordre de rendu **Graphviz → Smetana (intégré au jar) → plantuml.com** ; `dot` est cherché via `GRAPHVIZ_DOT`, le PATH, puis `C:\Program Files\Graphviz*/bin` |

## Installation et lancement

```bash
# 1. Environnement et dépendances
uv sync                              # avec uv
#    ou, sans uv :
python -m venv .venv
.venv\Scripts\activate               # Windows  (source .venv/bin/activate sous Linux/Mac)
pip install -r requirements.txt

# 2. Configuration : fichier .env
copy .env.example .env               # Windows  (cp sous Linux/Mac)
#    puis renseigner GROQ_API_KEY (clé sur https://console.groq.com/keys)
#    GROQ_MODELS : modèles essayés dans l'ordre (fallback). Retirez ceux que Groq a supprimés
#    (une erreur 404 « model not found » dans les logs indique un modèle retiré).

# 3. PlantUML (rendu local) : télécharger le jar dans tools/
mkdir tools
curl -L -o tools/plantuml.jar https://github.com/plantuml/plantuml/releases/latest/download/plantuml.jar
#    PowerShell : Invoke-WebRequest -Uri https://github.com/plantuml/plantuml/releases/latest/download/plantuml.jar -OutFile tools/plantuml.jar

# 4. Base de données et serveur
python manage.py migrate
python manage.py createsuperuser     # optionnel : accès à /admin
python manage.py runserver
```

Ouvrir http://127.0.0.1:8000, créer un compte, puis un projet.

### Variables d'environnement (`.env`)

| Variable | Rôle | Défaut |
|---|---|---|
| `GROQ_API_KEY` | clé API Groq | (vide) |
| `GROQ_MODELS` | modèles Groq séparés par des virgules (fallback dans l'ordre) | voir `.env.example` |
| `GROQ_REASONING_EFFORT` | effort de raisonnement des modèles gpt-oss | `low` |
| `GROQ_TIMEOUT` | délai d'attente de l'API (s) | voir `config/settings.py` |
| `PLANTUML_LAYOUT` | `auto` (Graphviz si présent, sinon Smetana), `smetana`… | `auto` |
| `GRAPHVIZ_DOT` | chemin complet de `dot` (utilisez des `/` : `C:/Program Files/Graphviz/bin/dot.exe`) | `dot` (auto-détection) |

## Tests

```bash
python manage.py test                 # tous les tests (LLM simulé : aucun appel réseau, aucune clé nécessaire)
python manage.py test tests.test_ui   # un seul fichier
EVAL_PAUSE_S=60 python scripts/evaluer_ia.py   # (PowerShell : $env:EVAL_PAUSE_S=60) pause entre prompts, évaluation avec la VRAIE API Groq (4 prompts) -> scripts/resultats/
python scripts/evaluer_ia.py hotel    # un seul prompt
```

| Fichier | Contenu |
|---|---|
| `tests/test_existant.py` | non-régression : comptes, projets, chat, besoins, diagrammes |
| `tests/test_recherche.py` | recherche globale, filtres, pagination |
| `tests/test_ia.py` | pipeline IA, schémas, cohérence, fallback, progression |
| `tests/test_editeur.py` | éditeur, versions, API de sauvegarde, rendu et exports |
| `tests/test_ui.py` | tableau de bord, édition inline, câblage des modales, pages |

## Structure

```
SmartProjects/
├── config/              settings.py, urls.py
├── Compte_App/          inscription + connexion/déconnexion
├── Projet_App/          Projet + CRUD, tableau de bord, recherche globale
│   ├── mixins.py        ProjetCourantMixin : récupère le projet depuis l'URL
│   └── templatetags/    ui.py (icônes SVG), recherche.py (url_params)
├── Besoin_App/          Besoin + CRUD, édition inline (besoins/<id>/inline/)
├── Diagramme_App/       Diagramme + versions, éditeur, API (aperçu, sauvegarde, export, IA)
├── Chat_App/            Message, Generation (progression), appel Groq, générateur historique
├── ai/                  pipeline IA indépendant de Django
│   ├── prompts/         prompts versionnés (VERSION) + exemples few-shot
│   ├── schemas.py       schémas Pydantic       pipeline.py   orchestration + auto-correction
│   ├── coherence.py     contrôles BF/acteurs/classes   rendu.py   JSON -> PlantUML
│   ├── plantuml.py      compilation locale, rendu, cache   amelioration.py   « Améliorer avec l'IA »
├── scripts/             evaluer_ia.py + prompts de test (résultats dans scripts/resultats/)
├── tools/plantuml.jar   à télécharger (étape 3)
├── templates/           base.html (layout) + un dossier par app + partials/
├── static/css/          style.css (design system), editeur.css
├── static/vendor/       codemirror/ : CodeMirror 6 en un seul fichier local (voir LISEZMOI.txt)
├── static/js/           app.js (thème, menu, toasts, modales, inline), editeur.js (+ cm-adapter, plantuml-lang)
└── tests/
```

## URLs principales

| URL | Rôle |
|---|---|
| `/` → `/tableau-de-bord/` | accueil |
| `/projets/` | liste des projets (filtres `?q=&type=&categorie=&periode=&tri=`) |
| `/recherche/?q=` | recherche globale |
| `/projets/<id>/` | aperçu d'un projet |
| `/projets/<id>/chat/` | chat + génération |
| `/projets/<id>/besoins/` | besoins (tableau / cartes, filtres, édition inline) |
| `/projets/<id>/diagrammes/` | diagrammes ; `modifier/<id>/` ouvre l'éditeur |

## Comment marche la génération

1. **Analyse** : domaine, acteurs, entités, actions, contraintes (JSON validé par Pydantic).
   Prompt trop vague → questions de clarification dans le chat.
2. **Besoins** : BF « Le système doit… », BNF classés ISO 25010 et mesurables, priorité MoSCoW.
3. **Diagrammes** : JSON → PlantUML par code Python, compilation avec `plantuml.jar`, correction par le LLM (3 essais max),
   contrôles de cohérence.
4. Si le pipeline échoue, le **générateur historique** (`Chat_App/generateur.py`) prend le relais.
5. Une nouvelle génération remplace les éléments marqués « IA » et conserve ceux ajoutés à la main.

**Fallback de modèles** : `GROQ_MODELS` liste plusieurs modèles ; en cas de quota, de panne ou de modèle retiré,
le suivant est essayé. Le modèle qui a répondu s'affiche sous chaque message du chat.

## Fichiers de sauvegarde

Les fichiers `*.bak`, `*.phase3.bak` et `db.sqlite3.bak-*` sont des copies de sécurité créées pendant l'évolution du projet
(copies des fichiers avant modification, copies de la base avant chaque migration). Ils peuvent être supprimés quand vous
n'en avez plus besoin ; l'application ne les utilise pas.

## Série v3 : vitesse IA, recherche instantanée, éditeur visuel
- **Bibliothèques locales** (aucun CDN) : `static/vendor/maxgraph/` (éditeur visuel, maxGraph 0.25.2, Apache-2.0, bundle esbuild), Inter (`static/fonts/`), icônes Lucide (inlinées par les template tags `ui`).
- **Recherche instantanée** : `static/js/recherche.js` ; le serveur renvoie un fragment HTML quand l'en-tête `X-Fragment: 1` est présent. Sans JavaScript, le formulaire fonctionne avec un bouton « Filtrer » (`<noscript>`).
- **Éditeur visuel** : `static/js/diagramme-visuel.js` + `static/js/editeur.js`. Le modèle JSON (champ `Diagramme.modele`, migration réversible `0004_modele_visuel`) est converti en PlantUML par `ai/modele_diagramme.py`. Sauvegardez la base avant `migrate`.
- **IA** : `GROQ_MODELS` (le plus rapide d'abord), `GROQ_TIMEOUT=30`. Mesure des durées par modèle : `python scripts/mesurer_modeles.py`. Évaluation réelle : `python scripts/evaluer_ia.py`.
- **Tests** : `python manage.py test tests` (nouveaux : `test_ia_vitesse`, `test_recherche_instantanee`, `test_modele_diagramme`).
