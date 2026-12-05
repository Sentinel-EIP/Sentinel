from collections.abc import Generator

from sqlmodel import Session, create_engine

from app.core.config import get_settings

# connect_timeout : sans lui, libpq attend indefiniment une base injoignable.
# hide_parameters : le message d'une erreur SQL ne contient pas les valeurs de
# la requete (emails, empreintes de mot de passe), qui finiraient sinon dans
# les journaux avec la trace.
engine = create_engine(
    get_settings().database_url,
    pool_pre_ping=True,
    echo=False,
    hide_parameters=True,
    connect_args={"connect_timeout": 3},
)


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session
