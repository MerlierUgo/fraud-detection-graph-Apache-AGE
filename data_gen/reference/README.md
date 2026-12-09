# Données de référence (publiques, non personnelles)

## `be_localities.csv` (non versionné : `make ref`)
Codes postaux belges, sections de commune et communes (noms FR / NL), région, province,
langue officielle, centroïde (lat / lon). 1 230 lignes.

- **Source** : jeu de données Opendatasoft `georef-belgium-postal-codes`
  (https://public.opendatasoft.com/explore/dataset/georef-belgium-postal-codes/),
  éditeur **bpost** (codes postaux 2021), géométrie attribuée à l'IGN (NGI-IGN, ngi.be).
- **Licence** : « Custom License », qui renvoie à https://www.bpost.be/fr/codes-postaux.
  Vérifié le 2026-12-07 : bpost **n'indique aucune licence explicite** pour cette liste.
  Seul le disclaimer général du site s'applique peut-être : il réserve tous les droits non
  concédés, y compris les droits de base de données, et interdit la reproduction à des fins
  commerciales sans accord écrit.
- **Conséquence** : le fichier n'est **pas versionné** dans git. Chacun le télécharge
  localement pour un usage personnel et non commercial :
  `make ref` (fait aussi par `make install` et `make seed`), qui lance
  `fetch_localities.py`. Le script ne garde que les colonnes non géométriques.
- Pourquoi pas Faker : `fr_BE` n'a pas d'adresses belges (il retombe sur `en_US`) et les
  paires code postal / commune de `nl_BE` sont incohérentes.

C'est la **seule** donnée externe du projet : un référentiel géographique public, sans aucune
donnée de personne ni de sinistre.
