# Pipeline Vélib'

Pipeline de données sur les flux temps réel de Vélib' Métropole : collecte toutes les cinq minutes,
stockage brut dans PostgreSQL, transformations et tests dbt, orchestration Airflow, tableau de bord
Streamlit. Toute la stack démarre avec une seule commande Docker Compose.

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
    M --> D["Tableau de bord<br>Streamlit"]
    Q --> D
```

## Stack

| Brique | Rôle |
|---|---|
| Python (requests, psycopg) | Lecture des flux GBFS, contrôle minimal du format, chargement JSONB sans doublon |
| PostgreSQL 17 | Métadonnées d'Airflow et entrepôt (schémas raw, staging, intermediate, marts, monitoring) |
| dbt 1.12 (dbt-postgres) | Modèles incrémentaux, historique des stations, agrégats, tests, fraîcheur de la source |
| Airflow 3.4 (LocalExecutor) | Planification, nouvelles tentatives, enchaînement collecte puis transformation |
| Docker Compose | PostgreSQL, Airflow (API, planificateur, processeur de DAG), tableau de bord |
| Streamlit | Carte des stations, évolution du réseau, stations le plus souvent vides, qualité |
| GitHub Actions | Lint et tests, dbt sur jeux d'essai, intégrité des DAG, stack complète sur les flux réels |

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
| Airflow | http://localhost:8080 | `airflow` / `airflow` |
| Tableau de bord | http://localhost:8501 | |
| Entrepôt PostgreSQL | `localhost:5433`, base `velib` | `velib` / `velib` |

Les deux DAG sont actifs dès le démarrage : la première collecte a lieu dans les cinq minutes, la
première transformation au quart d'heure suivant. Pour aller plus vite, déclenchez `velib_collect`
puis `velib_transform` depuis l'interface d'Airflow (bouton ▶).

Les données s'accumulent tant que la stack tourne. Pour l'arrêter sans perdre les données :
`docker compose stop` ; pour la relancer : `docker compose start`. `docker compose down -v`
supprime tout, données comprises.

Les mots de passe et ports sont ceux d'une démonstration locale : les ports ne sont ouverts que
sur la machine (`127.0.0.1`).

## Comment ça marche

### Collecte : `velib_collect`, toutes les cinq minutes

Deux tâches en parallèle (mappage dynamique), une par flux :

- `station_status` : vélos mécaniques et électriques, bornettes libres, état de chaque station ;
- `station_information` : nom, position et capacité des stations.

Chaque flux est stocké tel quel en JSONB dans `raw.gbfs_snapshots`, une ligne par flux reçu.

- **Idempotence** : clé unique (flux, horodatage du flux). Une tâche relancée ou un flux non
  renouvelé ne crée pas de doublon.
- **Déduplication par contenu** : le flux des caractéristiques est republié chaque minute avec un
  nouvel horodatage, même quand rien ne change. Une empreinte SHA-256 du contenu évite de stocker
  ces copies : seules les versions réellement différentes entrent en base.
- **Contrôle minimal** : un flux inexploitable (JSON invalide, aucune station, horodatage absent,
  plus de 5 % de stations sans les champs indispensables) est rejeté et la tâche échoue. Les
  incohérences de contenu ne bloquent rien : elles sont mesurées par dbt.
- **Pas de rattrapage** : le flux ne donne que l'état présent, une collecte manquée est perdue
  (`catchup=False`). La complétude de la collecte est donc suivie heure par heure.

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
| marts | `mart_network_hourly` | Vue du réseau heure par heure |
| marts | `mart_station_daily_profile` | Journée type par station, jours ouvrés et week-end séparés |
| monitoring | `dq_status_hourly` | Complétude de la collecte et anomalies du flux, heure par heure |
| monitoring | `dq_information_publications` | Chaque version du flux des caractéristiques, avec ses attributs manquants |

Quelques choix :

- **Historique recalculé plutôt que snapshot dbt.** Les versions du flux des caractéristiques sont
  toutes conservées dans la couche raw. L'historique est donc un modèle ordinaire, que l'on peut
  reconstruire à tout moment, et ses dates de validité sont celles de la publication du flux, pas
  celles de l'exécution de dbt.
- **Jointure à date.** `fct_station_status` prend la capacité valable au moment de chaque état :
  si une station est agrandie, les taux de remplissage passés ne changent pas.
- **Incrémental avec recouvrement.** Chaque exécution relit les 15 dernières minutes déjà traitées ;
  les doublons sont remplacés grâce à la clé unique (`delete+insert`). Un chargement concurrent ne
  peut pas passer entre deux exécutions.
- **Omission n'est pas modification.** Un attribut absent d'une publication garde sa dernière
  valeur connue dans l'historique ; l'omission est mesurée dans `dq_information_publications`.
- **Historique protégé.** Les modèles qui accumulent l'historique ignorent `--full-refresh` : la
  couche raw n'est gardée que quelques jours, une reconstruction complète effacerait le passé.
  Elle reste possible sur demande explicite, tant que la couche raw couvre toute la période :
  `dbt build --full-refresh --vars '{allow_full_refresh: true}'`.
- **Sans paquet externe.** Les tests génériques (`non_negative`, `unique_combination_of_columns`,
  `expression_is_true`) sont écrits dans `dbt/macros`, pour un projet sans `dbt deps`.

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
| Complétude de la collecte, signaux figés (plus de 2 h), anomalies par heure | `monitoring.dq_status_hourly` | Suivi dans le temps |
| Attributs manquants par publication | `monitoring.dq_information_publications` | Suivi dans le temps |

## Résultats mesurés

Première collecte en continu sur un poste Windows avec Docker Desktop, du mercredi 16 décembre 2026
à 5 h 57 au jeudi 17 décembre à 20 h 09 (heure de Paris), soit 38,2 heures.

| Mesure | Résultat |
|---|---|
| Collectes de l'état des stations | 460, aucune manquée : 12 par heure pleine, jamais plus de 7 minutes d'écart |
| États de station transformés | 701 500 (1 525 stations, dont environ 1 500 en service) |
| Taille de la base au bout de 38 h | 271 Mo, dont 30 Mo de flux bruts compressés |

![Vélos disponibles et stations vides sur 38 heures](docs/reseau-38h.png)

Ce que montrent les données :

- **Le réseau se vide aux heures de pointe.** Les stations comptent jusqu'à 20 463 vélos à 6 h et
  descendent à 17 052 à 18 h 45 : environ 3 400 vélos de moins à quai au retour du travail.
- **Les vélos électriques partent en premier.** Leur part parmi les vélos disponibles passe de
  39,7 % la nuit à 34,6 % au creux du soir.
- **Les stations vides culminent en fin de matinée.** De 25 stations vides à 21 h 45 à 173 le jeudi
  à 12 h 25, soit plus de 11 % des stations en service. Sur la période, 745 stations n'ont jamais
  été vides ; une seule l'a été plus de la moitié du temps.

Ce que les données réelles ont appris au pipeline (corrigé, et couvert par les jeux d'essai) :

- **Publication incomplète.** Le 17 décembre à 17 h 39 et à 18 h 39, le flux des caractéristiques
  a été publié sans `stationCode` pour les 1 525 stations, puis corrigé cinq minutes plus tard.
  Sans précaution, l'historique aurait créé 6 100 fausses versions de stations. Un attribut absent
  garde désormais sa dernière valeur connue, et l'omission est mesurée.
- **Même contenu, autre ordre.** Environ une fois par heure, les stations sont republiées dans un
  autre ordre : 30 copies stockées au lieu de 6 versions. L'empreinte du contenu ne dépend plus de
  l'ordre.
- **Seuil calibré sur la donnée.** Les stations se signalent environ une fois par heure (âge médian
  du dernier signal : 33 minutes). Avec un seuil de 60 minutes, 4,9 % des états étaient marqués
  « signal figé », la plupart à tort ; à 120 minutes, il en reste 1,37 %, concentrés sur 29 stations, dont 18
  muettes pendant toute la période.

![Âge du dernier signal des stations installées](docs/age-dernier-signal.png)

- **Capacité publiée incohérente.** 1,09 % des états annoncent plus de vélos et de bornettes libres
  que la capacité publiée. Ils concernent 28 stations, dont 8 en dépassement à chaque relevé :
  pour celles-là, la capacité publiée ne semble pas à jour.

Les graphiques sont produits par `scripts/figures.py` à partir de l'entrepôt.

## Tests et intégration continue

| Workflow | Contenu |
|---|---|
| `CI` | ruff ; pytest (parseur, chargement idempotent, purge) sur PostgreSQL ; `dbt build` complet puis incrémental sur les jeux d'essai, avec contrôle des résultats attendus ; intégrité des DAG avec Airflow 3.4.1 |
| `Flux réel` | Deux collectes sur l'API en ligne puis `dbt build` : vérifie que le format du flux n'a pas changé. Chaque semaine et à chaque envoi sur `main` |
| `Stack Docker` | Construction des images, `docker compose up`, collecte et transformation déclenchées comme depuis l'interface (planificateur, LocalExecutor, API d'exécution), contrôle des tables, tableau de bord joignable |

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

## Limites

- Le flux ne donne que l'état présent : pas d'historique avant la mise en route, et une collecte
  manquée ne se rattrape pas. Les résultats ci-dessus portent sur 38 heures, un mercredi et un
  jeudi : ils ne disent rien du week-end ni des variations d'une semaine à l'autre.
- Une station publiée pour la première fois après des états déjà transformés reste marquée
  inconnue sur ces états passés (les modèles incrémentaux ne les relisent pas).
- Toutes les briques tournent sur une seule machine (LocalExecutor, une instance PostgreSQL) : le
  volume reste modeste (1 525 stations, 288 collectes par jour, environ 170 Mo par jour en base),
  un entrepôt en colonnes et un exécuteur distribué ne se justifieraient qu'à plus grande échelle.
- Pas d'alerte envoyée en cas d'échec : les échecs sont visibles dans Airflow et dans
  `monitoring.dq_status_hourly`.

## Données

Flux GBFS de Vélib' Métropole, publiés en open data sous Licence Ouverte (Etalab).
© Smovengo / Syndicat Autolib' Vélib' Métropole. Les jeux d'essai du dépôt sont fictifs.

## Licence

Code sous licence MIT.
