# Fonctionnalités existantes (checklist de non-régression)

Stack : Django 5.2, SQLite, templates Django + une feuille CSS, `requests`, API Groq (fallback 3 modèles),
rendu PlantUML via le serveur public plantuml.com (URL `~h<hex>`). Aucun test existant au départ.

## Compte
- [x] Inscription `/compte/inscription/`
- [x] Connexion `/compte/connexion/`
- [x] Déconnexion (POST) `/compte/deconnexion/`
- [x] Redirections : `/` → tableau de bord (phase 4 ; auparavant liste des projets, `/projets/` reste accessible) ; non connecté → login

## Projets (`/projets/`)
- [x] Liste des projets de l'utilisateur uniquement (isolation par propriétaire)
- [x] Recherche simple `?q=` sur le nom
- [x] Aperçu d'un projet (tableau de bord) : chiffres clés cliquables, répartition MoSCoW et BNF par catégorie ISO 25010, couverture des BF par les cas d'utilisation, 5 derniers besoins modifiés, vignettes des diagrammes, infos (création, modification, dernière génération IA), actions rapides, état vide
- [x] Création (redirige vers le chat), modification, suppression avec confirmation
- [x] Unicité du nom par utilisateur ; nom ≥ 3 caractères
- [x] 404 si le projet appartient à un autre utilisateur

## Chat (`/projets/<id>/chat/`)
- [x] Envoi d'un message utilisateur, réponse de l'assistant IA (nom du modèle affiché)
- [x] Message d'erreur clair si clé Groq absente / API en échec
- [x] Bouton « Générer » (POST) : besoins + 2 diagrammes ; remplace les éléments `source=ia`, conserve les `manuel`
- [x] « Vider » la conversation (POST)
- [x] Fallback entre modèles `GROQ_MODELS`

## Besoins (`/projets/<id>/besoins/`)
- [x] Liste avec filtre `?type=F|NF` et compteurs Tous / F / NF
- [x] Codes lisibles BF-01 / BNF-01 (calculés)
- [x] Détail, création (`?type=NF` pré-remplit), modification, suppression avec confirmation
- [x] Validation : titre ≥ 5 car. ; BNF exige une catégorie ; BF vide la catégorie
- [x] Badge « IA » pour les besoins générés ; priorité haute/moyenne/basse

## Diagrammes (`/projets/<id>/diagrammes/`)
- [x] Liste, détail (image + code PlantUML repliable + lien « Ouvrir l'image »)
- [x] Création (modèles de départ usecase / classe), modification avec aperçu en direct, suppression avec confirmation
- [x] Validation : le code doit commencer par `@startuml` et finir par `@enduml`
- [x] Génération JSON → PlantUML (usecase + classes)

## Divers
- [x] Messages flash, sidebar projet avec compteurs (repliable), fil d'Ariane, admin Django (4 modèles)

## Vérification finale (phase 5)
Toutes les cases ci-dessus ont été cochées après : suite de tests complète (134 tests, 100 %), parcours de toutes les pages
sur le serveur de développement, et vérification visuelle dans un vrai navigateur (Edge). Seule modification de comportement :
`/` et la redirection après connexion/inscription mènent au tableau de bord au lieu de la liste des projets.

## Série d'améliorations v3 (vitesse IA, recherche instantanée, UX, éditeur visuel)
- [x] IA : délai 30 s par appel (`GROQ_TIMEOUT`), bascule immédiate de modèle sur 429/lenteur, ordre `openai/gpt-oss-20b, openai/gpt-oss-120b, qwen/qwen3.8-27b`, message « Limite de l'API atteinte, nouvel essai dans X s… » dans la barre de progression
- [x] Recherche instantanée (globale, projets, besoins) : debounce 300 ms, fragment HTML (`X-Fragment`), AbortController, URL synchronisée, surlignage, puces de filtres retirables, « Tout effacer », panneau « Filtres » repliable, formulaire classique sans JS
- [x] Interface : Inter local, icônes Lucide, menus ⋯, lignes cliquables, tri par en-tête, tiroir de création rapide, annulation de suppression (toast), palette Ctrl+K, raccourci `/`
- [x] Éditeur visuel de diagrammes (classes et cas d'utilisation, maxGraph) : modèle JSON source de vérité → PlantUML généré ; onglet « Code PlantUML » secondaire synchronisé ; anciens diagrammes convertis, sinon mode code avec message ; « Améliorer avec l'IA », versions et exports (PNG/SVG/PDF/.puml) conservés

## Corrections v3.1
- [x] Liste des projets : filtres limités au nom/description, tri et date de création (anciens paramètres `contenu`, `type`, `categorie` ignorés)
- [x] Liste des besoins : filtre par date supprimé (anciens paramètres ignorés) ; « Catégorie » inactive sur l'onglet Fonctionnels ; plus de défilement vertical sur les onglets
- [x] Dates relatives « il y a 2 heures » (date exacte au survol) ; page Chat sans recherche globale dans l'en-tête (Ctrl+K et « / » désactivés)
- [x] « Améliorer avec l'IA » : tiroir à droite (demande + suggestions → progression → aperçu des changements → appliquer / annuler), tâche de fond sans écriture avant validation, toast « Annuler »
- [x] Multiplicités UML aux deux extrémités des relations (le nom reste au milieu)

## Corrections v3.2
- [x] Barre de recherche globale retirée de l'en-tête (toutes pages) ; Ctrl+K et « / » ouvrent la palette de commandes (sauf sur le Chat) ; `/recherche/` reste accessible ; bouton de thème dans le menu latéral ; en-tête réduit au mobile

## Traçabilité besoins ↔ cas d'utilisation (v3.3)
- **Liens en base** : table `LienTracabilite` (diagramme, élément, besoin) + drapeau `Diagramme.suivi_besoins` (migration réversible `0005_tracabilite_besoins`). Le modèle visuel JSON (`element.besoins`) reste la source de vérité ; la table en est une projection reconstruite à chaque enregistrement d'un diagramme (signal).
- **Enregistrement** : à chaque génération par le pipeline IA, à chaque « Améliorer avec l'IA » (champ `liens` renvoyé par l'IA, codes BF-01…), et manuellement dans l'éditeur visuel (panneau Propriétés d'un cas : cases à cocher des BF, filtre au-delà de 6 BF, badge « N BF » sur le cas).
- **Mises à jour** : renommer un cas conserve ses liens (id stable) ; supprimer un cas les supprime ; supprimer un BF le retire des modèles et des liens ; seuls les BF fonctionnels du même projet sont acceptés.
- **Matrice de traçabilité** : `/projets/<id>/diagrammes/tracabilite/` (BF en lignes, cas en colonnes), accessible depuis l'Aperçu et la page Besoins ; export `?format=csv` (séparateur « ; », UTF-8 avec BOM) et `?format=pdf` (via PlantUML).
- **Aperçu** : couverture « Exacte » (liens enregistrés) ou « Estimation » par mots-clés, signalée clairement, uniquement pour les anciens projets sans lien.
- **Menu latéral** : indice discret « Ctrl K · Commandes » (ouvre la palette).
- Tests : `tests/test_tracabilite.py`.
