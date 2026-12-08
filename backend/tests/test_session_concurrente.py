"""Session fermee par une autre requete pendant qu'une requete la lit (#272).

Une requete a lu sa session ; avant qu'elle ne la prolonge (ou ne la supprime,
si elle a expire), une autre requete la ferme : deconnexion, changement de mot
de passe, compte desactive. La premiere doit traiter la session comme fermee
(401, flux de prix ferme en 4401), jamais repondre 500.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, col, select

from app.api.deps import SESSION_COOKIE, get_current_user
from app.api.routes.live import check_session
from app.core.security import token_hash
from app.models import User, UserSession
from app.models.base import as_utc
from app.services import accounts
from tests.conftest import register

ALICE = "alice@example.com"
# Un avertissement de SQLAlchemy (« expected to delete 1 row(s); 0 were
# matched ») veut dire que le code est passe par l'objet charge : echec.
pytestmark = pytest.mark.filterwarnings("error::sqlalchemy.exc.SAWarning")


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


def fermee_pendant_la_lecture(engine: Engine, token: str, lire: Callable[[Session], None]) -> None:
    """La requete charge la session, une autre requete ferme toutes les sessions
    d'alice et valide, puis `lire` termine la premiere requete."""
    with Session(engine) as requete:
        # Gardee en memoire, comme dans resolve_session : sans reference, la
        # session SQLAlchemy l'oublierait et la relirait en base.
        lue = requete.get(UserSession, token_hash(token))
        assert lue is not None
        with Session(engine) as autre:
            user = autre.exec(select(User).where(col(User.email) == ALICE)).one()
            assert user.id is not None
            accounts.close_all_sessions(autre, user.id)
            autre.commit()
        lire(requete)


@pytest.mark.parametrize("expiree", [False, True], ids=["a-prolonger", "expiree"])
def test_requete_http_repond_401(client: TestClient, engine: Engine, expiree: bool) -> None:
    token = session_a_prolonger(client, engine, expiree)

    def lire(requete: Session) -> None:
        with pytest.raises(HTTPException) as erreur:
            get_current_user(requete, token)
        assert erreur.value.status_code == 401

    fermee_pendant_la_lecture(engine, token, lire)
    with Session(engine) as s:
        assert s.exec(select(UserSession)).all() == []


@pytest.mark.parametrize("expiree", [False, True], ids=["a-prolonger", "expiree"])
def test_flux_de_prix_ferme_en_4401(client: TestClient, engine: Engine, expiree: bool) -> None:
    # check_session rend None : le flux se ferme en 4401 (session terminee),
    # pas en 1011 (erreur interne).
    token = session_a_prolonger(client, engine, expiree)

    def lire(requete: Session) -> None:
        assert check_session(requete, token) is None

    fermee_pendant_la_lecture(engine, token, lire)


def test_session_prolongee_si_personne_ne_la_ferme(client: TestClient, engine: Engine) -> None:
    # Temoin : sans fermeture concurrente, la meme lecture prolonge la session.
    token = session_a_prolonger(client, engine, expiree=False)
    with Session(engine) as requete:
        assert get_current_user(requete, token).email == ALICE
    with Session(engine) as s:
        vue = s.exec(select(UserSession)).one().last_seen_at
    assert as_utc(vue) > datetime.now(UTC) - timedelta(minutes=1)
