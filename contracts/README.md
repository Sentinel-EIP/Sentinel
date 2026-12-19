# Contrats entre services

Un fichier par echange entre deux services de ce depot : la requete et la
reponse reelles, au format JSON. Les deux services relisent le meme fichier dans
leurs tests ; un champ renomme, supprime ou ajoute d'un seul cote fait echouer
au moins l'une des deux suites.

| Fichier | Echange | Teste par |
|---|---|---|
| `ml/volatility_cone.json` | backend -> ML, `POST /volatility/cone` | `ml/tests/test_contrat_backend.py`, `backend/tests/test_contrat_ml.py` |

**Changer un format.** Modifie le code des deux services et ce fichier dans la
meme PR. La reponse de l'exemple est une vraie sortie du service ML pour la
requete de l'exemple : regenere-la avec la vraie appli (meme requete,
`TestClient(app).post(...)`), ne l'ecris pas a la main.

En dev, `docker-compose.dev.yml` monte ce dossier en lecture seule sur
`/contracts` dans les conteneurs `api` et `ml` : `./scripts/dev.sh test` le
trouve au meme chemin relatif qu'en CI.
