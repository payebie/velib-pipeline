# Pipeline Vélib'

Pipeline de données sur les flux temps réel de Vélib' Métropole : collecte toutes les cinq minutes,
stockage brut dans PostgreSQL, transformations et tests dbt, orchestration Airflow, un tableau de
bord web (carte des stations en direct, tendances, qualité des données) et un rapport Power BI sur
les mêmes tables. Toute la stack démarre avec une seule commande Docker Compose.

```mermaid
flowchart LR
    API["API GBFS Vélib'<br>station_status<br>station_information"] -->|toutes les 5 min| C["DAG velib_collect<br>Python"]
    C --> R[("raw.gbfs_snapshots<br>JSONB, idempotent")]
    R -->|toutes les 15 min| T["DAG velib_transform<br>dbt source freshness<br>dbt build"]
    T --> S["staging<br>JSON aplati"]
    S --> I["intermediate<br>historique des stations"]
    I --> M["marts<br>états, agrégats horaires,<br>journée type"]
    S --> M
    M --> Q["monitoring<br>qualité des données"]
    M --> D["Tableau de bord<br>API FastAPI + carte"]
    Q --> D
    M --> P["Rapport Power BI<br>modèle TMDL, rapport PBIR"]
    Q --> P
```

## Stack

| Brique | Rôle |
|---|---|
| Python (requests, psycopg) | Lecture des flux GBFS, contrôle minimal du format, chargement JSONB sans doublon |
| PostgreSQL 17 | Métadonnées d'Airflow et entrepôt (schémas raw, staging, intermediate, marts, monitoring) |
| dbt 1.12 (dbt-postgres) | Modèles incrémentaux, historique des stations, agrégats, tests, fraîcheur de la source |
| Airflow 3.4 (LocalExecutor) | Planification, nouvelles tentatives, enchaînement collecte puis transformation |
| Docker Compose | PostgreSQL, Airflow (API, planificateur, processeur de DAG), tableau de bord |
| FastAPI, MapLibre GL, Observable Plot | API de lecture des marts, carte des stations et graphiques du tableau de bord |
| Power BI (projet PBIP) | Modèle sémantique en étoile et rapport de cinq pages avec carte, versionnés en texte (TMDL, PBIR) |
| GitHub Actions | Lint et tests, dbt sur jeux d'essai, API du tableau de bord, intégrité des DAG, stack complète sur les flux réels |

## Démarrage

Prérequis : Docker Desktop (4 Go de mémoire au moins pour Docker), Git.

```bash
git clone https://github.com/payebie/velib-pipeline.git
cd velib-pipeline
docker compose up -d --build
```

Le premier démarrage construit les images (quelques minutes). Ensuite :

| Service | Adresse | Accès |
|---|---|---|
| Tableau de bord | http://localhost:8501 | |
| Airflow | http://localhost:8080 | `airflow` / `airflow` |
| Entrepôt PostgreSQL | `localhost:5433`, base `velib` | `velib` / `velib` |

Les deux DAG sont actifs dès le démarrage : la première collecte a lieu dans les cinq minutes, la
première transformation au quart d'heure suivant. Pour aller plus vite, déclenchez `velib_collect`
puis `velib_transform` depuis l'interface d'Airflow (bouton ▶).

Les données s'accumulent tant que la stack tourne. Pour l'arrêter sans perdre les données :
`docker compose stop` ; pour la relancer : `docker compose start`. `docker compose down -v`
supprime tout, données comprises.

Les mots de passe et ports sont ceux d'une démonstration locale : les ports ne sont ouverts que
sur la machine (`127.0.0.1`).

## Tableau de bord

La page s'ouvre sur la carte des stations (environ 1 500 en service), colorées selon leur état au
dernier relevé : vide en rouge, pleine en noir, hors service en blanc, les autres en gris, avec une
taille qui suit le nombre de vélos. Des filtres isolent les stations vides, pleines ou avec au
moins un vélo électrique, et un champ de recherche retrouve une station par son nom.

À côté de la carte, le panneau donne l'état du réseau : vélos à quai, dont électriques, stations
vides et pleines, l'écart avec le relevé d'il y a une heure et la moyenne observée à la même heure
(jours ouvrés et week-end séparés, avec le nombre de jours sur lequel elle repose). Un clic sur une
station remplace ce résumé par sa fiche : bornettes occupées par type de vélo, part du temps passée
vide ou pleine depuis le début de la collecte, courbe des 48 dernières heures et, heure par heure,
la part des relevés de semaine où elle était vide.

Plus bas : l'évolution du réseau depuis le début de la collecte, une journée type des stations
vides, les dix stations le plus souvent vides et le plus souvent pleines (classées seulement après
36 relevés en service, soit trois heures) et la qualité des données (complétude de la collecte,
stations muettes, capacités dépassées, publications incomplètes de la liste des stations). La page
se rafraîchit toute seule ; l'en-tête indique l'heure du relevé affiché et signale une collecte
arrêtée.

L'API (`dashboard/api.py`) ne fait que lire les tables `marts` et `monitoring`, avec un cache de
30 secondes. La page est en HTML, CSS et JavaScript sans framework. Les bibliothèques (MapLibre GL,
Observable Plot, d3) et la police Instrument Sans sont servies par l'API elle-même, aucune n'est
chargée depuis un CDN ; seul le fond de carte vient de CARTO (données OpenStreetMap).

Dépendances du tableau de bord :

- npm installe les versions exactes de `package-lock.json` et vérifie l'empreinte sha512 de chaque
  paquet (`npm ci`). L'option `--ignore-scripts` bloque les scripts d'installation, la voie
  habituelle des paquets malveillants.
- `requirements.txt` est généré par `pip-compile --generate-hashes` : pip refuse tout paquet dont
  l'empreinte diffère, et n'installe que des wheels.
- L'image finale ne contient pas Node.js et l'API tourne avec un utilisateur sans droits.
- `npm audit` et `pip-audit` ne signalaient aucune vulnérabilité connue le 18 décembre 2026.

## Rapport Power BI

![Carte des stations dans le rapport Power BI](docs/powerbi-carte.png)

Le dossier `powerbi/` contient un projet Power BI Desktop (`Velib.pbip`) branché sur l'entrepôt.
Il est enregistré au format texte : le modèle en TMDL, le rapport en PBIR. Chaque mesure, relation
ou visuel apparaît donc dans les différences Git comme le reste du code.

Le modèle compte six tables importées depuis PostgreSQL et un calendrier calculé. Le calendrier
filtre les trois tables datées (relevés du réseau, heures par station, qualité de la collecte) et
la table `Stations` filtre les deux tables par station. Les mesures sont en DAX, rangées par dossier
(Réseau, Journée type, Stations, Qualité). Celles du réseau prennent le dernier relevé de la période
filtrée ; la journée type est calculée à partir des relevés, et suit donc les filtres ; une station
n'est classée qu'après 36 relevés en service.

| Page | Contenu |
|---|---|
| Le réseau | Dernier relevé, vélos à quai et part des électriques, stations vides et pleines, écart sur une heure ; vélos par type et stations vides au fil du temps |
| Carte | Chaque station au dernier relevé, colorée selon son état (vide, pleine, hors service, disponible, absente du dernier relevé), avec ses vélos et ses places libres au survol (visuel Azure Maps) |
| Journée type | Stations vides et vélos à quai selon l'heure, jours de semaine et week-end séparés ; heure la plus tendue ; nombre de jours observés |
| Stations | Classement des stations le plus souvent vides ou pleines ; pour la station choisie, risque de la trouver vide heure par heure et vélos à quai |
| Qualité des données | Complétude de la collecte, stations muettes, capacités dépassées, collectes par heure, publications incomplètes de la liste des stations |

Un navigateur de pages, dans la barre de gauche, mène d'une page à l'autre. Les filtres Période et
Type de jour sont synchronisés entre les pages ; la page Stations ajoute l'état actuel et la
recherche d'une station. Les couleurs reprennent celles du site Vélib' Métropole : vert pour les
vélos mécaniques, bleu pour les électriques, rouge pour les stations vides.

![Le réseau](docs/powerbi-reseau.png)

![Une journée type](docs/powerbi-journee-type.png)

![Stations à surveiller](docs/powerbi-stations.png)

![Qualité des données](docs/powerbi-qualite.png)

Pour l'ouvrir :

1. Laisser tourner la stack (`docker compose up -d`) : le rapport lit l'entrepôt sur `localhost:5433`.
2. Ouvrir `powerbi/Velib.pbip` avec une version récente de Power BI Desktop (2026). Les versions
   plus anciennes ne lisent pas ce format de rapport.
3. Cliquer sur Actualiser. Aux premiers identifiants demandés, choisir « Base de données » et saisir
   `velib` / `velib`. Si Power BI propose de se connecter sans chiffrement, accepter : l'entrepôt
   local n'a pas de certificat.

L'adresse et la base sont deux paramètres du modèle (`Serveur`, `Base`), modifiables dans
Transformer les données. Le rapport lit les marts et trois vues du schéma `reporting`, construites
par dbt pour lui : état des stations au dernier relevé, contrôles horaires et publications en heure
locale. La carte envoie à Azure Maps la zone affichée pour charger le fond de carte ; les données
des stations restent sur la machine.

Avec 6 Go de mémoire vive, faire tourner en même temps la stack Docker et Power BI sature la
machine : mieux vaut arrêter la stack (`docker compose stop`) pendant le travail dans Power BI.

## Comment ça marche

### Collecte : `velib_collect`, toutes les cinq minutes

Deux tâches en parallèle (mappage dynamique), une par flux :

- `station_status` : vélos mécaniques et électriques, bornettes libres, état de chaque station ;
- `station_information` : nom, position et capacité des stations.

Chaque flux est stocké tel quel en JSONB dans `raw.gbfs_snapshots`, une ligne par flux reçu.

- Une clé unique (flux, horodatage du flux) rend la collecte idempotente : une tâche relancée ou un
  flux non renouvelé ne crée pas de doublon.
- Le flux des caractéristiques est republié chaque minute avec un nouvel horodatage, même quand rien
  ne change. Une empreinte SHA-256 du contenu évite de stocker ces copies : seules les versions
  différentes entrent en base.
- Un flux inexploitable (JSON invalide, aucune station, horodatage absent, plus de 5 % de stations
  sans les champs indispensables) est rejeté et la tâche échoue. Les incohérences de contenu ne
  bloquent rien : dbt les mesure.
- Le flux ne donne que l'état présent : une collecte manquée est perdue (`catchup=False`). La
  complétude de la collecte est donc suivie heure par heure.

### Transformation : `velib_transform`, toutes les quinze minutes

1. `dbt source freshness` : avertissement si aucun flux n'a été chargé depuis 15 minutes, échec
   après une heure (collecte arrêtée).
2. `dbt build` : modèles, tests et test unitaire, dans l'ordre des dépendances.
3. Purge des flux d'état bruts déjà lus par dbt et plus anciens que `VELIB_RAW_RETENTION_DAYS`
   (7 jours par défaut). Un flux n'est jamais supprimé avant d'avoir été transformé.

### Modèles dbt

| Couche | Modèle | Contenu |
|---|---|---|
| staging | `stg_velib__station_status` | JSON aplati : une ligne par station et par flux (incrémental) |
| staging | `stg_velib__station_information` | Caractéristiques des stations dans chaque version du flux |
| intermediate | `int_velib__station_versions` | Historique des caractéristiques (type 2) : modifications et retraits |
| marts | `dim_stations` | Dernière version connue de chaque station, active ou retirée |
| marts | `fct_station_status` | État à chaque flux, capacité valable à cet instant, indicateurs vide, pleine, signal figé (incrémental) |
| marts | `fct_station_hourly` | Disponibilité par station et par heure (incrémental) |
| marts | `mart_network_snapshot` | Totaux du réseau à chaque relevé : vélos par type, bornettes, stations vides et pleines (incrémental) |
| marts | `mart_network_hourly` | Vue du réseau heure par heure |
| marts | `mart_network_hour_of_day` | Réseau moyen à chaque heure de la journée, jours ouvrés et week-end séparés |
| marts | `mart_station_daily_profile` | Journée type par station, jours ouvrés et week-end séparés |
| marts | `mart_station_summary` | Une ligne par station sur toute la période : part du temps vide ou pleine, vélos moyens, heure où elle est le plus souvent vide |
| monitoring | `dq_status_hourly` | Complétude de la collecte et anomalies du flux, heure par heure |
| monitoring | `dq_information_publications` | Chaque version du flux des caractéristiques, avec ses attributs manquants |
| reporting | `rpt_stations` | Vue : chaque station, son état au dernier relevé et l'heure où elle est le plus souvent vide |
| reporting | `rpt_quality_hourly` | Vue : contrôles horaires de la collecte, en heure locale |
| reporting | `rpt_information_publications` | Vue : publications du flux des caractéristiques en heure locale, incomplètes signalées |

Quelques choix :

- L'historique des stations est un modèle ordinaire, pas un snapshot dbt. Toutes les versions du
  flux des caractéristiques restent dans la couche raw : on peut le reconstruire à tout moment, et
  ses dates de validité sont celles de la publication du flux, pas celles de l'exécution de dbt.
- `fct_station_status` prend la capacité valable au moment de chaque état. Si une station est
  agrandie, les taux de remplissage passés ne changent pas.
- Chaque exécution incrémentale relit les 15 dernières minutes déjà traitées et remplace les
  doublons grâce à la clé unique (`delete+insert`). Un chargement concurrent ne peut pas passer
  entre deux exécutions.
- Un attribut absent d'une publication garde sa dernière valeur connue dans l'historique, au lieu
  de créer une nouvelle version ; l'omission est mesurée dans `dq_information_publications`.
- Les modèles qui accumulent l'historique ignorent `--full-refresh`, parce que la couche raw n'est
  gardée que quelques jours et qu'une reconstruction complète effacerait le passé. Elle reste
  possible sur demande explicite, tant que la couche raw couvre toute la période :
  `dbt build --full-refresh --vars '{allow_full_refresh: true}'`.
- Les tests génériques (`non_negative`, `unique_combination_of_columns`, `expression_is_true`) sont
  écrits dans `dbt/macros` : le projet n'a pas besoin de `dbt deps`.

### Qualité des données

| Contrôle | Où | Effet |
|---|---|---|
| Format du flux | Python, à la collecte | Rejet du flux, échec de la tâche |
| Fraîcheur de la source | `dbt source freshness` | Avertissement à 15 min, échec à 1 h |
| Clés uniques, valeurs non nulles, positives | Tests dbt | Échec du build |
| Historique cohérent (une version en cours, pas de chevauchement) | Tests dbt | Échec du build |
| Mécaniques + électriques = total des vélos | Test dbt | Avertissement |
| Stations présentes dans l'état mais jamais publiées | Test dbt | Avertissement |
| Vélos + bornettes supérieurs à la capacité (> 5 % des états d'une heure) | Test dbt | Avertissement |
| Attribut manquant dans une publication des dernières 24 h | Test dbt | Avertissement |
| Complétude de la collecte, signaux figés (plus de 2 h), anomalies par heure | `monitoring.dq_status_hourly` | Suivi dans le temps, affiché dans le tableau de bord |
| Attributs manquants par publication | `monitoring.dq_information_publications` | Suivi dans le temps, affiché dans le tableau de bord |

## Résultats mesurés

Collecte en continu sur un poste Windows avec Docker Desktop, du mercredi 16 décembre 2026 à 5 h 57
au mardi 22 décembre à 1 h 34 (heure de Paris), soit 139,6 heures : cinq jours de semaine et un
week-end.

| Mesure | Résultat |
|---|---|
| Collectes de l'état des stations | 1 640 relevés ; une seule interruption, de 3 h 13, le 18 décembre au soir (poste saturé) ; en dehors, 12 par heure pleine et jamais plus de 7 minutes d'écart |
| Complétude de la collecte | 97,8 % : 1 631 collectes sur 1 668 attendues, hors première et dernière heure |
| États de station transformés | 2 501 106 (1 525 stations publiées, dont environ 1 500 en service) |
| Taille de la base au bout de 140 h | 1 077 Mo, soit environ 185 Mo par jour |

![Vélos disponibles et stations vides sur toute la collecte](docs/reseau-periode.png)

Ce que montrent les données :

- En semaine, le réseau se vide aux heures de pointe : en moyenne 20 026 vélos à quai à 6 h et
  17 189 à 18 h, soit près de 2 800 vélos de moins au retour du travail.
- Les vélos électriques partent en premier : en semaine, leur part parmi les vélos disponibles
  passe de 39,7 % au milieu de la nuit à 34,8 % à 18 h.
- En semaine, les stations vides sont les plus nombreuses en fin de matinée : 132 en moyenne à
  12 h, contre 37 à minuit, avec un maximum de 173 le jeudi 17 décembre à 12 h 24 (11,5 % des
  stations en service). Le week-end, la pointe est plus basse et plus tardive : 87,5 en moyenne
  à 16 h.
- Le week-end se lit avec prudence : il ne compte que deux jours, et environ 110 stations ont été
  fermées (ni location ni retour) du jeudi 17 décembre à 21 h 39 au dimanche 20 décembre à 8 h 49.
  Le samedi et le dimanche matin ont donc tourné avec 1 393 stations en service au lieu d'environ
  1 500, ce qui explique en partie les vélos moins nombreux à quai ces jours-là.
- Sur les 1 503 stations classées, 504 n'ont jamais été vides ; une seule l'a été plus de la
  moitié du temps (Saint-Germain - Verdun, 61,8 %).

Ce que les données réelles ont appris au pipeline (corrigé, et couvert par les jeux d'essai ou
les tests dbt) :

- Le flux des caractéristiques a été publié dix fois sans `stationCode` pour les 1 525 stations,
  la première le 17 décembre à 17 h 39, chaque fois corrigé à la publication suivante, quatre à six
  minutes plus tard. Sans précaution, l'historique aurait créé 30 500 fausses versions de stations.
  Un attribut absent garde désormais sa dernière valeur connue, et l'omission est mesurée.
- Environ une fois par heure, les stations sont republiées dans un autre ordre, avec le même
  contenu : sur les 38 premières heures, 30 copies stockées au lieu de 6 versions. L'empreinte du
  contenu ne dépend plus de l'ordre.
- Les stations se signalent environ une fois par heure (âge médian du dernier signal : 32,5
  minutes). Avec un seuil de 60 minutes, 4,7 % des états étaient marqués « signal figé », la
  plupart à tort. À 120 minutes, il en reste 1,15 %, concentrés sur 37 stations, dont 19 muettes
  pendant toute la période.

![Âge du dernier signal des stations installées](docs/age-dernier-signal.png)

- 0,93 % des états annoncent plus de vélos et de bornettes libres que la capacité publiée. Ils
  concernent 37 stations, dont 3 en dépassement à chaque relevé : pour celles-là, la capacité
  publiée ne semble pas à jour.
- L'interruption du 18 décembre a révélé une faille du suivi : une heure sans aucune collecte
  n'avait de ligne nulle part, si bien que la complétude, calculée sur les heures présentes,
  affichait 99,2 % au lieu de 97,8 %. Le suivi part désormais de la série complète des heures
  entre la première et la dernière collecte, et un test dbt le vérifie.

Les graphiques sont produits par `scripts/figures.py` à partir de l'entrepôt.

## Tests et intégration continue

| Workflow | Contenu |
|---|---|
| `CI` | ruff ; pytest (parseur, chargement idempotent, purge) sur PostgreSQL ; `dbt build` complet puis incrémental sur les jeux d'essai, avec contrôle des résultats attendus, puis tests de l'API du tableau de bord sur ces tables ; intégrité des DAG avec Airflow 3.4.1 |
| `Flux réel` | Deux collectes sur l'API en ligne puis `dbt build` : vérifie que le format du flux n'a pas changé. Chaque semaine et à chaque envoi sur `main` |
| `Stack Docker` | Construction des images, `docker compose up`, collecte et transformation déclenchées comme depuis l'interface (planificateur, LocalExecutor, API d'exécution), contrôle des tables, puis de l'API et des fichiers du tableau de bord |

Les jeux d'essai (`tests/fixtures`) reprennent le format du flux Vélib' avec des stations fictives
qui couvrent les cas limites : station hors service, vide, pleine, capacité dépassée, station
inconnue, station agrandie, déplacée puis retirée, publication sans code de station et stations
republiées dans un autre ordre (deux cas rencontrés sur le flux réel).

## Développement sans Docker

```bash
python -m venv .venv && source .venv/bin/activate      # Windows : .venv\Scripts\activate
pip install -e ".[dev]" -r requirements-dbt.txt
# PostgreSQL local avec une base velib (variables VELIB_DB_*, voir .env.example)
python -m velib collect                               # une collecte
cd dbt && dbt build --profiles-dir .                  # transformations et tests
pytest                                                # tests (ceux qui demandent une base sont ignorés sans base)
```

Tableau de bord (Node.js 22 pour copier les bibliothèques de l'interface) :

```bash
cd dashboard
npm ci --ignore-scripts && npm run vendor             # bibliothèques copiées dans static/vendor
pip install --require-hashes -r requirements.txt
uvicorn api:app --port 8501                           # http://localhost:8501
```

## Limites

- Le flux ne donne que l'état présent : pas d'historique avant la mise en route, et une collecte
  manquée ne se rattrape pas. Les résultats ci-dessus portent sur moins de six jours, dont un
  seul week-end, en partie amputé d'environ 110 stations fermées : ils ne disent rien des
  variations d'une semaine à l'autre ni des saisons. Le tableau de bord et le rapport affichent le
  nombre de jours derrière chaque moyenne pour cette raison.
- Une station publiée pour la première fois après des états déjà transformés reste marquée
  inconnue sur ces états passés (les modèles incrémentaux ne les relisent pas).
- Toutes les briques tournent sur une seule machine (LocalExecutor, une instance PostgreSQL). Le
  volume reste modeste (1 525 stations, 288 collectes par jour, environ 185 Mo par jour en base) :
  un entrepôt en colonnes et un exécuteur distribué ne se justifieraient qu'à plus grande échelle.
- Aucune alerte n'est envoyée en cas d'échec : les échecs sont visibles dans Airflow, dans
  `monitoring.dq_status_hourly` et dans l'en-tête du tableau de bord quand la collecte s'arrête.

## Données

Flux GBFS de Vélib' Métropole, publiés en open data sous Licence Ouverte (Etalab).
© Smovengo / Syndicat Autolib' Vélib' Métropole. Fond de carte © OpenStreetMap contributors, © CARTO.
Les jeux d'essai du dépôt sont fictifs.

## Licence

Code sous licence MIT. Les licences des bibliothèques de l'interface sont copiées avec elles
(`static/vendor/LICENCES.txt`).
