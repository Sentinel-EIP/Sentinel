"""Session fermee par une autre requete pendant qu'une requete la lit (#272).

Une requete a lu sa session ; avant qu'elle ne la prolonge (ou ne la supprime,
si elle a expire), une autre requete la ferme : deconnexion, changement de mot
de passe, compte desactive. La premiere doit traiter la session comme fermee
(401, flux de prix ferme en 4401), jamais repondre 500.

Avant le correctif, la prolongation levait StaleDataError (500) ; la
suppression d'une session expiree rendait deja None, mais avec un avertissement
de SQLAlchemy dans les journaux.
"""

import warnings
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event
from sqlalchemy.exc import SAWarning
from sqlmodel import Session, col, select

from app.api.deps import SESSION_COOKIE, get_current_user
from app.api.routes.live import allowed_symbols
from app.core.security import token_hash
from app.models import User, UserSession
from app.models.base import as_utc
from app.services import accounts
from tests.conftest import register

ALICE = "alice@example.com"


def session_a_prolonger(client: TestClient, engine: Engine, expiree: bool) -> str:
    """Alice connectee, sa session vue il y a 2 h (a prolonger), ou expiree.
    Renvoie le jeton de son cookie."""
    register(client, engine, ALICE)
    now = datetime.now(UTC)
    with Session(engine) as s:
        user_session = s.exec(select(UserSession)).one()
        user_session.last_seen_at = now - timedelta(hours=2)
        if expiree:
            user_session.expires_at = now - timedelta(seconds=1)
        s.add(user_session)
        s.commit()
    return client.cookies[SESSION_COOKIE]


def fermer_les_sessions(engine: Engine) -> None:
    """Une autre requete ferme toutes les sessions d'alice et valide."""
    with Session(engine) as autre:
        user = autre.exec(select(User).where(col(User.email) == ALICE)).one()
        assert user.id is not None
        accounts.close_all_sessions(autre, user.id)
        autre.commit()


def lecture(engine: Engine, token: str, lire: Callable[[Session], None], fermee: bool) -> None:
    """La requete charge la session ; si `fermee`, une autre requete la ferme
    aussitot ; puis `lire` termine la premiere requete."""
    with Session(engine) as requete:
        # Gardee en memoire, comme dans resolve_session : sans reference, la
        # session SQLAlchemy l'oublierait et la relirait en base.
        lue = requete.get(UserSession, token_hash(token))
        assert lue is not None
        if fermee:
            fermer_les_sessions(engine)
        # Un avertissement de SQLAlchemy (« expected to delete 1 row(s); 0 were
        # matched ») veut dire que le code est passe par l'objet charge : echec.
        with warnings.catch_warnings():
            warnings.simplefilter("error", SAWarning)
            lire(requete)


@pytest.mark.parametrize("expiree", [False, True], ids=["a-prolonger", "expiree"])
def test_utilisateur_courant_refuse_en_401(
    client: TestClient, engine: Engine, expiree: bool
) -> None:
    # get_current_user leve 401 : la route repond 401, pas 500.
    token = session_a_prolonger(client, engine, expiree)

    def lire(requete: Session) -> None:
        with pytest.raises(HTTPException) as erreur:
            get_current_user(requete, token)
        assert erreur.value.status_code == 401

    lecture(engine, token, lire, fermee=True)
    with Session(engine) as s:
        assert s.exec(select(UserSession)).all() == []


@pytest.mark.parametrize("expiree", [False, True], ids=["a-prolonger", "expiree"])
def test_controle_du_flux_de_prix_rend_none(
    client: TestClient, engine: Engine, expiree: bool
) -> None:
    # allowed_symbols rend None : le flux se ferme en 4401 (session terminee),
    # pas en 1011 (erreur interne).
    token = session_a_prolonger(client, engine, expiree)

    def lire(requete: Session) -> None:
        assert allowed_symbols(requete, token) is None

    lecture(engine, token, lire, fermee=True)


def test_session_prolongee_si_personne_ne_la_ferme(client: TestClient, engine: Engine) -> None:
    # Temoin : meme chemin, sans fermeture concurrente : la session est prolongee.
    token = session_a_prolonger(client, engine, expiree=False)

    def lire(requete: Session) -> None:
        assert get_current_user(requete, token).email == ALICE

    lecture(engine, token, lire, fermee=False)
    with Session(engine) as s:
        vue = s.exec(select(UserSession)).one().last_seen_at
    assert as_utc(vue) > datetime.now(UTC) - timedelta(minutes=1)


def test_session_fermee_juste_apres_sa_prolongation(client: TestClient, engine: Engine) -> None:
    # La session est fermee juste apres le commit de la prolongation : la
    # requete, valide quand elle l'a prolongee, se termine sans erreur (le
    # commit expire l'objet charge : il ne doit plus etre relu en base).
    token = session_a_prolonger(client, engine, expiree=False)

    def lire(requete: Session) -> None:
        def fermer(_: Any) -> None:
            fermer_les_sessions(engine)

        event.listen(requete, "after_commit", fermer, once=True)
        assert get_current_user(requete, token).email == ALICE

    lecture(engine, token, lire, fermee=False)
    with Session(engine) as s:
        assert s.exec(select(UserSession)).all() == []


def test_session_expiree_entre_lecture_et_prolongation_reste_expiree(
    client: TestClient, engine: Engine
) -> None:
    # Regle (#289) : une session marquee expiree par une autre requete (une
    # revocation) apres que cette requete l'a lue n'est jamais prolongee : la
    # requete repond 401 et la session reste expiree.
    token = session_a_prolonger(client, engine, expiree=False)

    def lire(requete: Session) -> None:
        with Session(engine) as autre:
            revoquee = autre.exec(select(UserSession)).one()
            revoquee.expires_at = datetime.now(UTC) - timedelta(seconds=1)
            autre.add(revoquee)
            autre.commit()
        with pytest.raises(HTTPException) as refus:
            get_current_user(requete, token)
        assert refus.value.status_code == 401

    lecture(engine, token, lire, fermee=False)
    with Session(engine) as s:
        restante = s.exec(select(UserSession)).one()
    assert as_utc(restante.expires_at) <= datetime.now(UTC)
