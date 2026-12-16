-- Exécuté une seule fois, à la création du volume PostgreSQL.
-- La base « airflow » (métadonnées d'Airflow) est créée par l'image ; on ajoute l'entrepôt « velib ».
create role velib login password 'velib';
create database velib owner velib;
