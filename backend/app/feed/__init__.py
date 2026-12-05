"""Prix en direct (#177).

Un seul processus (service `feed` de la compose, `python -m app.feed`) se
connecte au fournisseur, quel que soit le nombre d'utilisateurs, et publie les
prix dans Redis. Chaque instance de l'API les relaie aux navigateurs abonnes
(/ws/prices, app/api/routes/live.py) :

    fournisseur --(une connexion)--> feed --(Redis)--> API /ws/prices --> front

- providers.py : un module par fournisseur (binance.py), meme interface ;
- bus.py       : ce qui transite par Redis (canal, cles, format d'un prix) ;
- runner.py    : connexion avec reprise, publication une fois par seconde.
"""
