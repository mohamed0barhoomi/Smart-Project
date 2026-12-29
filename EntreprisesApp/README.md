# EntreprisesApp : organisations réelles et recommandations par projet

## Principes

- Les recommandations portent sur un **projet**, jamais sur le profil, le CV ou les préférences d'un utilisateur.
- La **relation** (client potentiel, partenaire, prestataire technique, investisseur ou incubateur, concurrent) se calcule
  pour chaque projet. Elle n'est jamais enregistrée comme une propriété de l'entreprise.
- `type_organisation` décrit ce que l'organisation **est** (entreprise, université, fonds…), pas sa relation avec un projet.
- Seul le nom est obligatoire. Une information inconnue reste vide et s'affiche « Non renseigné ».
- Toute information garde son origine.
- Aucune donnée personnelle (dirigeants, fondateurs, e-mails, téléphones) n'est importée.

## Installer sur un poste neuf

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt     # aucune dépendance propre à ce module
python manage.py migrate
python manage.py charger_jeu_initial --apercu apercu_import               # environ 3 minutes, avec Internet ; relire l'aperçu
python manage.py charger_jeu_initial --importer apercu_import
python manage.py charger_enrichissements_relus                            # capacités, présentations, adresses et corrections déjà relues
python manage.py rapport_qualite
```

Vérifié le 28/12/2026 sur une base vide, à partir de l'aperçu du 27/12 : mêmes 473 organisations, 519 capacités et 703 sources que la base d'origine.
Un aperçu refait plus tard suivra les sources du moment ; une organisation introuvable est alors citée par `charger_enrichissements_relus`.
Après une nouvelle relecture : `python manage.py charger_enrichissements_relus --exporter` met à jour `donnees/enrichissements_relus.json`.

| Variable (`.env`) | Rôle dans ce module |
|---|---|
| `GROQ_API_KEY`, `GROQ_MODELS` | plan d'action, brouillons de message et propositions de l'IA sur le profil d'un projet ; facultatif, tout le reste marche sans |
| `OPENCORPORATES_API_TOKEN` | source OpenCorporates ; facultatif, lire la licence avant |

Ce fichier contient aussi les descriptions corrigées par un administrateur (exemple : le nom d'un fondateur retiré de Plug and Play Tech Center). Une
base qui a déjà sa propre correction la garde.

GLEIF, Wikidata, ROR, Startup Tunisia et data.gov.tn n'ont pas besoin de clé.

## Niveaux de vérification

Le niveau porte sur l'**identité** de l'organisation, pas sur chaque information de sa fiche.

| Niveau | Quand |
|---|---|
| Identité vérifiée | ROR actif ; LEI recoupé avec le registre du pays et à jour ; label ou partenariat Startup Tunisia avec un site qui répond et cite le nom ; ligne du fichier relu à la main avec sa date (`verifiee_le`) |
| Non vérifiée | Wikidata seul (collaboratif) ; LEI expiré ou non recoupé |
| Données anciennes, à confirmer | fichier de data.gov.tn, dont la date réelle est inconnue |

La meilleure preuve l'emporte, avec sa date ; le choix d'un administrateur l'emporte toujours. Un import ne crée pas une
organisation sans pays, ou sans site web, identifiant officiel ni adresse : elle est écartée et citée dans le journal.

## Modèle de données

| Modèle | Rôle |
|---|---|
| `Entreprise` | identité, localisation, identifiants officiels (LEI, Wikidata, ROR), vérification |
| `SourceEntreprise` | une ligne par source : adresse, licence, date, valeurs fournies |
| `JournalImport` | historique des imports : options, compteurs, messages, point de reprise |
| `CapaciteEntreprise` | service, technologie ou produit, avec un niveau de preuve : vérifiée, déclarée, déduite par l'IA |

| Module | Rôle |
|---|---|
| `normalisation.py` | noms, pays, villes, adresses web, identifiants. Une valeur invalide devient vide, jamais devinée |
| `fiches.py` | `Fiche` : format commun rendu par tous les connecteurs |
| `doublons.py` | compare deux organisations : certain, probable ou différent |
| `fusion.py` | `integrer(fiche)` et `fusionner(gardee, absorbee)` |
| `sources/` | un connecteur par source |
| `sources/sites.py` | un site répond-il, et cite-t-il bien l'organisation ? |
| `importation.py` | exécution, reprise et synchronisation |
| `enrichissement.py`, `presentations.py` | capacités, présentations et adresses lues sur les sites : proposer, relire, enregistrer |
| `enrichissements_relus.py` | reprend dans une base neuve ce qui a déjà été relu |
| `jeu_initial.py`, `donnees/` | jeu de données initial : plan, corrections, fichier relu à la main |
| `qualite.py` | anomalies et rapport |
| `correspondance.py`, `pays.py` | comparaison de termes techniques ; codes ISO |

## Doublons et fusion

- Chaque source garde ses propres valeurs dans `SourceEntreprise.champs`. Les champs et les capacités d'une entreprise
  en sont le résultat, recalculé à chaque changement selon l'ordre de `fusion.PRIORITE`.
- Une correction faite par un administrateur l'emporte toujours, même s'il a vidé le champ.
- Rapprochement automatique seulement si c'est **certain** : même identifiant officiel, ou même nom avec le même site,
  ou même nom, même pays et rien de contradictoire. Un cas **probable** garde deux fiches.
- Un import qui contredit la base donne un « conflit » : rien n'est écrit.
- Limite connue : deux écritures éloignées du même nom sans identifiant commun ne sont pas détectées
  (« BTK Bank » et « BTK BANK (Banque Tuniso Koweitienne) »).

```bash
python manage.py detecter_doublons                        # liste, ne modifie rien
python manage.py fusionner_entreprises 12 48              # simulation : garde 12, absorbe 48
python manage.py fusionner_entreprises 12 48 --confirmer  # fusionne et supprime la fiche 48
```

## Sources

| Source | Options | Apporte | Licence et limites |
|---|---|---|---|
| `wikidata` | `--pays` ou `--domaine` | site, secteur, produits, investisseurs, concurrents | CC0 ; collaboratif, peu de PME |
| `gleif` | `--pays` | identité légale, adresse | CC0 ; ni secteur ni site. Les entrepreneurs individuels et les fonds sont écartés |
| `ror` | `--pays`, `--domaine` (facultatif) | universités, laboratoires, hôpitaux | CC0 ; certains sites web sont faux |
| `startup_tunisia` | `--domaine` (facultatif) | startups labellisées, structures d'accompagnement | portail officiel ; conditions de réutilisation non précisées. Seules les startups au site vivant sont gardées |
| `data_gov_tn` | `--domaine` (facultatif) | 6 600 entreprises tunisiennes, dont 162 en informatique | Licence ouverte tunisienne : citer le producteur. Fichier non daté, sans site web ; absent du jeu initial |
| `opencorporates` | `--pays` | registres officiels | désactivé sans `OPENCORPORATES_API_TOKEN` ; ODbL (partage à l'identique) ou offre payante |
| `fichier` | `--fichier` | sélection faite à la main | `source_url` obligatoire à chaque ligne |

Domaines Wikidata : logiciel, ia, services_it, recrutement, ecommerce, education, sante, finance, investissement, incubation.
Domaines Startup Tunisia : ia, accompagnement, logiciel, education, sante, finance, commerce, agriculture, mobilite…
L'annuaire des investisseurs de l'ATIC (novembre 2026) est repris dans le fichier relu à la main, sans les noms de personnes.
Le registre tunisien (RNE) n'est pas interrogé : aucune API publique connue, et l'extraction automatique y serait interdite.

```bash
python manage.py importer_entreprises gleif --pays TN --simulation    # montre le résultat, n'enregistre rien
python manage.py importer_entreprises gleif --pays TN --details       # importe et affiche conflits et doublons
python manage.py importer_entreprises gleif --reprendre               # continue un import interrompu
python manage.py synchroniser_entreprises                             # relit les fiches de plus de 30 jours
python manage.py valider_entreprises                                  # données sans source, invalides ou anciennes
python manage.py rapport_qualite
```

Une source en panne ou limitée est réessayée, puis l'import s'arrête proprement et se reprend. Une organisation disparue
de sa source est signalée, jamais supprimée. Pour résoudre un « conflit », renseignez l'identifiant officiel (LEI, Wikidata
ou ROR) de l'entreprise existante dans `/admin`, puis relancez l'import : le rapprochement devient certain.

Format du fichier CSV (UTF-8) : `nom` et `source_url` obligatoires ; facultatifs `pays`, `ville`, `adresse`, `secteur`,
`site_web`, `description`, `type_organisation`, `services`, `technologies`, `produits`, `autres_noms`, `licence`…
Les listes se séparent par `|`.

## Jeu de données initial

```bash
python manage.py charger_jeu_initial --apercu apercu_import     # environ 3 minutes ; n'écrit rien en base
python manage.py charger_jeu_initial --importer apercu_import   # importe exactement cet aperçu, sans réseau
```

Relisez `apercu.csv` et `a_verifier.txt` entre les deux. Pour écarter des organisations, écrivez leurs noms, un par ligne,
dans `apercu_import/exclusions.txt`. L'aperçu expire après 7 jours. L'import est enregistré en entier ou pas du tout, et le
relancer ne crée pas de doublon.

Cas examiné : « Tuninvest SICAR » (société cotée, registre national 0492711K) et « TunInvest » (Wikidata) ne doivent pas être
fusionnées. L'élément Wikidata mélange la SICAR et le groupe AfricInvest : il reste « Non vérifiée », et `detecter_doublons`
continue de le signaler.

## Capacités lues sur les sites officiels

```bash
python manage.py lire_sites apercu_enrichissement --echantillon 60      # ou sans option : tous les sites (reprise automatique)
python manage.py apercu_enrichissement apercu_enrichissement            # n'écrit rien en base ; prépare propositions.csv
python manage.py apercu_enrichissement apercu_enrichissement --appliquer  # enregistre les lignes « garder »
```

Entre les deux dernières commandes, relisez `propositions.csv` et écrivez « garder » ou « écarter » sur chaque ligne :
l'outil se trompe environ trois fois sur dix. Sans décision, l'enregistrement est refusé.

- **Lecture** (`sources/lecture_site.py`) : robots.txt, conditions d'utilisation, pause entre deux pages, 7 pages au plus.
- **Appartenance** (`controle_site.py`) : rien n'est extrait d'un site dont l'appartenance n'est pas confirmée.
- **Extraction** (`extraction_capacites.py`) : citer une technologie ne suffit pas, la phrase doit dire que l'organisation la propose.
- **Niveaux** : nommée dans une offre = « Déclarée » ; déduite = « Déduite, à confirmer ». Jamais « Vérifiée ».
- **Enregistrement** (`enrichissement.py`) : toujours dans une source nouvelle ; les données existantes ne changent pas.

## Présentations et adresses lues sur les sites officiels

Pour les fiches presque vides (description de moins de 60 caractères, comme « entreprise tunisienne ») et les organisations tunisiennes sans ville.

```bash
python manage.py lire_sites DOSSIER --numeros 12 45 --complet    # relit seulement ces sites, avec leurs pages « à propos »
python manage.py apercu_presentations DOSSIER                    # n'écrit rien en base ; prépare presentations.csv
python manage.py apercu_presentations DOSSIER --appliquer        # enregistre les lignes « garder »
```

- **Copie exacte** : une phrase est citée mot pour mot, jamais écrite ni résumée par une IA. `--appliquer` refuse tout texte absent de la page citée.
- **Relecture obligatoire** : la première phrase proposée est souvent une actualité ou un slogan. Copiez-en une meilleure depuis `presentations_candidates.csv`,
  avec son adresse et sa date.
- **Rien n'est remplacé** : la présentation est rangée dans une source nouvelle (`champs["presentation"]`), à côté de la description. Une ville déjà connue reste.
- **Une source par ajout**, avec l'adresse exacte de la page et la date de lecture. Relancer `--appliquer` n'écrit rien.
- **Dans les recommandations**, elle compte comme la description : c'est ce que l'organisation dit d'elle-même. Elle ne vérifie ni son identité ni ses services.

## Identité et informations : deux indicateurs séparés

`qualite.identite()` et `qualite.informations()` ; affichés sur la fiche, sur chaque recommandation et dans `rapport_qualite`.

| Indicateur | Question | Niveaux |
|---|---|---|
| Identité | Est-ce bien elle, et existe-t-elle ? | vérifiée, non vérifiée, à confirmer |
| Informations | Que sait-on de son activité ? | détaillées (activité décrite et services déclarés), partielles, très limitées |

- L'un n'influence jamais l'autre. Une identité vérifiée ne prouve ni que les services sont tous connus, ni qu'ils sont vérifiés.
- « Détaillées » ne veut pas dire « vérifiées » : la fiche précise combien de services sont vérifiés, déclarés ou déduits. Aucun n'est vérifié aujourd'hui.
- Des services seulement déduits ne suffisent pas pour « détaillées ». Un établissement est jugé sur ses spécialités ; un fonds, un incubateur ou
  une association, sur sa description.

## Profil d'un projet

`ProfilProjet` dit ce dont un projet a besoin : domaines, compétences, technologies et publics. Il est lu dans le nom, la
description, les besoins (sauf « Won't ») et les messages de l'utilisateur dans le chat du projet. Il n'utilise jamais le
profil, le CV ou les préférences d'un utilisateur.

```bash
python manage.py profil_projet 3        # affiche le profil et ses preuves, sans IA
python manage.py profil_projet 3 --ia   # demande aussi des compléments à l'IA : le texte du projet est envoyé à Groq
```

- **Preuves** : chaque élément cite la phrase du projet et son emplacement (« BF-02 », « Description »…).
- **Origine** : `citee` (écrit dans le projet), `deduite` (besoin décrit autrement, par exemple « analyser les CV »), `ia`.
- **Technologies** : seulement celles que le projet nomme. Aucune n'est supposée.
- **Mise à jour** : `profil_projet.obtenir(projet)` recalcule le profil si le projet ou le vocabulaire a changé.
- **Projet trop vague** : `suffisant` est faux et `manques()` dit quoi préciser. Rien n'est deviné. Un seul besoin concret suffit
  (`besoins_concrets`, lu avec `vocabulaire_besoins.py` et les fonctions de `vocabulaire_relations.py`) ; « plateforme cloud innovante avec IA » ne suffit pas.
- **Portée des phrases** (`portee.py`) : ce qui est exclu (« n'est pas inclus », « hors périmètre : … », « out of scope ») n'est jamais un
  besoin ; ce qui est envisagé (« pourrait », « later version ») pèse peu et reste « faible » ; demandé ici et exclu là : contradiction signalée.
- **IA facultative** (`profil_ia.py`) : une proposition sans citation exacte, hors vocabulaire ou visant une technologie
  non nommée est rejetée. Les autres **attendent la décision de l'utilisateur** et ne comptent pas avant. En cas de panne, le profil local reste tel quel.
- **Corrections** (`corrections.py`) : la page qui les saisissait a été supprimée le 29/12/2026 ; les règles restent appliquées si des corrections existent. L'utilisateur confirme, retire ou ajoute un élément, accepte ou refuse une proposition de l'IA, tranche
  une contradiction. Ses décisions sont dans `ProfilProjet.corrections`, à part : ni l'analyse, ni l'IA, ni une modification du projet ne les
  remplacent. `origine_initiale` et `preuves` gardent ce qui avait été lu.
- **Phrases non reconnues** : `profil_projet.non_reconnus()` liste les phrases où aucun besoin n'est reconnu ; les pages les montrent.

Limite : l'analyse locale reconnaît les expressions de `vocabulaire_projet.py`, en français et en anglais. Une formulation
inattendue peut lui échapper ; ajoutez-la dans ce fichier.

## Pages

Chaque page de projet est réservée à son propriétaire (sinon 404). Vues : `views_projet.py` ; gabarits : `templates/entreprise/` ; style : `static/css/recommandations.css`.

| Adresse (`/entreprises/…`) | Rôle |
|---|---|
| `recommandations/` | choisir un projet (menu « Recommandations » d'un client, bouton de l'annuaire pour un administrateur) |
| `recommandations/<projet>/` | vue d'ensemble : le projet compris, le nombre de correspondances et une carte par relation ; message si le projet n'est pas compris |
| `recommandations/<projet>/<relation>/` | `client`, `partenaire`, `prestataire`, `investisseur` ou `concurrent` : fortes et moyennes d'abord, faibles repliées, ce que dit l'organisation pour chaque raison ; filtres (pays, secteur, force, identité) et tri, envoyés dès qu'on les change |
| `recommandations/<projet>/plan/` | action (POST) du bouton « Plan d'action » : trois étapes écrites par l'IA |
| `recommandations/<projet>/message/<organisation>/` | action (POST) de « Préparer un message » et « Régénérer » : un brouillon écrit par l'IA, jamais pour un concurrent |
| `<organisation>/` | fiche : l'essentiel (description, raisons de la recommandation avec `?projet=…&relation=…`, services et technologies) ; le reste est replié dans « Plus de détails ». Les preuves se lisent dans la liste de chaque relation. Le détail des sources se consulte dans l'administration Django |

- **Pas de pourcentage** : le score est une somme de points sans maximum. Seuls les niveaux forte, moyenne et faible sont affichés.
- **Initiales au lieu des logos** : aucune image n'est chargée depuis un site extérieur.
- `static/js/recommandations.js` gère l'envoi des filtres. Sans JavaScript, le bouton « Appliquer » apparaît.

### Plan d'action (`plan_action.py`)

- **Envoyé à Groq, seulement après un clic** : le résumé du projet et au plus trois correspondances fortes ou moyennes par relation (une seule organisation pour un message).
  Le nom, l'identifiant et l'adresse e-mail de l'utilisateur sont retirés, comme toute adresse e-mail et tout numéro de téléphone.
- **Contrôles avant affichage** : organisation de la liste, citation présente dans ses données, aucun nom propre ni chiffre absent des données, ni prix, ni contact,
  ni expérience inventée, message de moins de 120 mots. Une réponse refusée est redemandée une fois, puis un message d'erreur s'affiche.
- **Limite** : ces contrôles n'attrapent pas une nuance inexacte écrite avec des mots permis. L'utilisateur doit relire.
- Rien n'est enregistré : recharger la page efface le plan et les brouillons.

## Recommandations pour un projet

`recommandation.py` compare un projet (son profil, ses fonctions, les publics qu'il nomme) à chaque organisation, dans cinq
relations indépendantes. Tout est calculé à la demande, sans IA, et rien n'est enregistré.

```bash
python manage.py recommander 3                          # un projet
python manage.py recommander --scenarios --csv DOSSIER  # les projets fictifs de scenarios_fictifs.py, résultats complets en CSV
```

| Relation | Ce qui donne des points | Ce qui ne suffit pas |
|---|---|---|
| Client | le projet nomme ce public (médecins, usines…) et l'organisation en fait partie | jamais plus que « moyenne » : son besoin réel est inconnu |
| Partenaire | une fonction complémentaire (livraison, formation…), ou une école dont la spécialité sert le projet | avoir des étudiants, un domaine commun, un complément que le projet n'exprime pas : « faible » |
| Prestataire | un service répond à un besoin **précis**, et l'organisation vend ou réalise cette technologie | « développement web », « solutions IA » sans précision, exploiter une place de marché, utiliser la technologie |
| Investisseur | le secteur, le thème, la région ou l'impact du projet, puis le stade | aider toutes les startups : ces structures sont listées à part (`Resultat.generalistes`) |
| Concurrent | une fonction commune importante, et le même contenu : matière enseignée, public, produits vendus | le même secteur, ou une plateforme du même type pour autre chose |

- **Force** : 45 points = forte, 25 = moyenne, 12 = faible, puis des plafonds dont la raison est affichée (`reserves`).
- **Preuves** : une capacité déclarée vaut 0,85, une déduite 0,4. Aucune n'est présentée comme vérifiée.
- **Manques** : un besoin non couvert est signalé, il n'élimine pas l'organisation.
- **Confiance** (`_confiance`) : calculée à part (identité, description, part de déductions). Elle ne sert qu'à départager deux organisations à égalité
  et n'est pas affichée : les pages montrent « Identité » et « Informations » séparément.
- **Rôles** (`profil_organisation.py`) : réalise, vend, exploite, fabrique ou utilise. Rôle inconnu : pas de prestataire.
- **Explication** : `pourquoi` résume la relation, `exigences` cite les passages du projet (BF-xx, Description) qui la justifient.
- **Établissements** (`specialites.py`) : jugés sur leur nom, les programmes cités sur leur site et leurs publications (OpenAlex, CC0),
  dans `donnees/specialites_etablissements.json`. Sans indice : « faible », confiance faible. Pour refaire le fichier :
  `python manage.py lire_specialites --sites apercu_enrichissement` (sans `--sites`, les programmes sont perdus).
- **Besoins techniques** (`vocabulaire_besoins.py`) : tournures naturelles (« régler sa commande par carte », « host the app ») lues
  pour les prestataires seulement. Un besoin demandé clairement compte plein, un besoin suggéré compte 20 % de moins ; un mot de
  passe protégé ou une notification ne demande pas de spécialiste. Aucun service n'est ajouté à une organisation.
- **Intitulé seul** : « Analyse de données » dans le menu d'un site, sans description, reste « faible » si l'organisation se présente par une autre activité.
- **Vision par ordinateur** (`SPECIALITES_VISION`) : lire des textes, des images médicales ou des visages sont trois métiers ; l'un ne prouve pas l'autre.
- **Le projet est lui-même l'établissement** (`ETABLISSEMENTS`) : « site d'une boutique de jeux » ne rend pas les autres magasins clients.
- **Vocabulaire** (`vocabulaire_relations.py`) : une fonction absente de ce fichier n'est pas reconnue. C'est la première cause d'oubli.

### Mesurer la qualité

```bash
python manage.py evaluer_recommandations --detail                    # 45 projets de mise au point : ils ont servi à régler les règles
python manage.py evaluer_recommandations --jeu evaluation --detail   # 17 projets gardés à part, dont 3 sans aucune réponse attendue
```

- **Précision** : part des propositions justes. **Rappel** : part des organisations attendues retrouvées. **F1** : équilibre des deux.
- Les réponses de `donnees/evaluation_recommandations.json` ont été écrites avant de lancer le moteur. **Ne réglez jamais une règle
  d'après le jeu `evaluation`** : il ne mesurerait plus rien. Pour corriger un oubli qu'il montre, déplacez d'abord ses projets dans la
  mise au point, puis écrivez-en de nouveaux.

Jeu `evaluation` d'origine (20 projets), règles gelées, un seul passage le 28/12/2026. « Avant » : même jeu, moteur sans la correction du filtre et des exclusions.

| Relation | Précision (avant) | Rappel (avant) | F1 (avant) | Fausses (avant) | Trouvées / attendues (avant) |
|---|---|---|---|---|---|
| Concurrents | 100 % (100 %) | 33 % (33 %) | 50 % (50 %) | 0 (0) | 1 (1) / 3 |
| Clients | 88 % (88 %) | 0 % (0 %) | 0 % (0 %) | 2 (2) | 0 (0) / 7 |
| Partenaires hors écoles | 100 % (100 %) | 100 % (100 %) | 100 % (100 %) | 0 (0) | 1 (1) / 1 |
| **Prestataires** | **91 % (76 %)** | **50 % (30 %)** | **65 % (43 %)** | 2 (4) | 10 (6) / 20 |
| Investisseurs | 93 % (92 %) | 71 % (57 %) | 81 % (71 %) | 1 (1) | 5 (4) / 7 |

Ensuite, trois de ces projets (boutique_jeux, reporting, visites) ont servi à corriger trois règles : ils sont passés dans la mise au point.
Les 17 restants donnent, pour les prestataires, 100 % de précision et 8 trouvés sur 17 : la précision monte surtout parce que les erreurs
connues ont quitté ce jeu. Écrivez de nouveaux projets avant de citer un nouveau score.

Première cause d'oubli : une tournure absente du vocabulaire (« vibration readings », « text the patient », « plan interactif »). Un projet
écrit seulement ainsi est encore pris pour un projet vague. Limites : une seule personne a choisi les projets et écrit les réponses et les
règles ; peu de réponses attendues par relation. Huit projets reprennent des documents publics cités dans « source » ; les autres sont fictifs.

## Site repris par un tiers

```bash
python manage.py signaler_site 188 --motif "Domaine racheté"   # désactive le lien, garde l'adresse et toutes les données
python manage.py signaler_site 188 --retirer
```

Le signalement porte sur le domaine : il cesse si l'adresse change. Le site n'est plus lu, et l'organisation est au plus « faible ».

## Mettre à jour une base existante

Sauvegardez d'abord `db.sqlite3`, puis :

```bash
python manage.py migrate EntreprisesApp
python manage.py purger_entreprises_demo               # montre les entreprises fictives, ne supprime rien
python manage.py purger_entreprises_demo --confirmer   # les supprime ; ne touche à aucun compte ni projet
```

Les migrations 0003 (ajouts), 0004 (reprise des données), 0005 (retraits), 0006 (clés de rapprochement),
0007 (journal des imports), 0008 (niveaux de vérification) 0009 (profils de projet), 0010 (origine des capacités), 0011 (sites signalés) et 0012 (corrections du profil) sont réversibles, sauf deux pertes
définitives en 0005 : les types d'opportunité et les préférences des utilisateurs. Seule la sauvegarde les contient.

## Avancement

| Étape | État |
|---|---|
| 1. Modèle de données, retrait de l'ancien système, purge des données fictives | fait, testé |
| 2. Normalisation, doublons, fusion | fait, testé (y compris sur 277 fiches réelles GLEIF et Wikidata) |
| 3. Connecteurs de sources et commandes d'import | fait, testé en réel sur Wikidata, GLEIF, ROR et data.gov.tn ; OpenCorporates testé seulement avec des réponses simulées |
| 4. Jeu de données réel | fait le 27/12/2026 : 473 organisations, dont 376 tunisiennes ; 322 identités vérifiées |
| 5. Profil du projet : compétences et technologies extraites du projet | fait le 27/12/2026, testé ; analyse locale vérifiée sur les 3 projets réels ; IA testée seulement avec des réponses simulées |
| 5 bis. Capacités lues sur les sites et dans les descriptions | fait le 28/12/2026 : 129 capacités relues pour 83 organisations (46 déclarées, 83 déduites) ; 181 organisations sur 473 ont au moins une capacité |
| 6. Cinq stratégies de recommandation | fait le 28/12/2026, affiné et mesuré le même jour : 84 % de précision sur 12 projets gardés à part ; réponses écrites par une seule personne |
| 7. Pages : recommandations, plan d'action, fiche complète | fait le 28/12/2026, testé ; plan d'action ajouté le 29/12/2026, essayé avec Groq sur deux projets fictifs |
| 8. Enrichissement depuis les sites officiels | fait le 28/12/2026 : 112 présentations et 14 adresses relues puis importées, aucune nouvelle capacité ; 148 fiches restent presque vides |
| 9. Validation finale et documentation | fait le 28/12/2026 : voir ci-dessous |

Textes et liens modifiés dans d'autres modules à l'étape 7 : `UtilisateursApp/views.py` (carte « Recommandations »), `templates/accueil.html`
(deux phrases) et le lien « Recommandations » de `templates/base.html`.

## Validation finale (28/12/2026)

| Contrôle | Résultat |
|---|---|
| Tests du module | 261 sur 261 |
| Tests `UtilisateursApp` et `AbonnementsApp` | 134 sur 134 |
| Tests généraux (`tests/`) | 402 lancés, 24 ignorés, 4 échecs déjà présents avant ce travail (`CompteTests` : 3, `DashboardTests` : 1) |
| Base neuve : migrations, jeu initial, enrichissements | identique à la base d'origine |
| Anomalies de données | 0 ; 1 doublon possible déjà examiné (Tuninvest) |
| Page de recommandations | environ 1 seconde pour 473 organisations |
| Cinq projets types (recrutement, commerce, santé, éducation, finance) | au plus 2 organisations communes entre deux projets, hors pistes faibles |

Qualité mesurée ce jour, contre des réponses écrites par une seule personne :

| Jeu | Précision | Rappel |
|---|---|---|
| 45 projets de mise au point (ont servi à régler les règles : résultat flatteur) | 94 % | 87 % |
| 17 projets gardés à part | 99 % | 41 % (14 trouvées sur 34) |

À lire ainsi : ce qui est proposé est presque toujours défendable, mais **plus de la moitié des bonnes organisations manquent** sur un projet
nouveau (clients : 0 sur 7 ; prestataires : 8 sur 17). Ce jeu a déjà été lancé plusieurs fois : ce n'est plus une mesure entièrement neuve.

### Limites restantes

- **Vocabulaire** : une tournure inconnue fait manquer un besoin ; c'est la première cause d'oubli.
- **Données** : 148 fiches presque vides, 292 organisations sans service connu, 136 tunisiennes sans ville. Aucun service n'est vérifié : ils sont
  déclarés (436) ou déduits (83).
- **Effectif et logo** : prévus dans le modèle, mais aucune source fiable ne les a fournis ; ils restent vides.
- **Deux suggestions douteuses connues** : UTIC (distributeur) comme client « usine » ; EGAMarketplace (jeux numériques) comme partenaire de livraison.
- **IA et OpenCorporates** : testés seulement avec des réponses simulées, jamais avec le vrai service.
- **Réutilisation** : les conditions du portail Startup Tunisia ne sont pas précisées ; demandez une autorisation avant un usage commercial.
- **Fraîcheur** : rien n'est relu automatiquement. Lancez `synchroniser_entreprises` (tous les mois, par exemple), puis relisez les sites.
