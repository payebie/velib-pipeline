Jeux d'essai au format du flux Vélib' (GBFS 1.0, horodatage lastUpdatedOther). Stations fictives :

- A et B : stations normales ; B déclare plus de vélos et de bornettes libres que sa capacité (18 + 15 > 30) ;
- C : station hors service (is_installed = 0, dernier signal la veille) ;
- D : station vide ; E : station pleine, retirée du réseau dans station_information_v2.json ;
- F : présente dans l'état des stations mais absente de leurs caractéristiques.

station_status_1, 2 et 3 sont publiés à 07:00, 07:05 et 08:05 UTC le 14 décembre 2026.
station_information_v2.json : capacité de B portée à 32, D renommée et déplacée, E supprimée.
station_information_v3.json : contenu de v2 publié à 08:01:40, stations dans l'ordre inverse et sans
stationCode (omission passagère constatée sur le flux réel) : ne doit créer aucune version.
