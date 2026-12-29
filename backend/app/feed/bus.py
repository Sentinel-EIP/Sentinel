"""Ce que le service feed ecrit dans Redis et que l'API lit.

- canal PRICES_CHANNEL : une fois par seconde, la liste des prix qui ont change
  depuis la seconde precedente. Chaque connexion de l'API recoit tout et ne
  garde que les symboles demandes par son client : un seul abonnement Redis,
  fixe, et quelques messages par seconde pour quelques dizaines de symboles ;
- cle last_price_key(symbole) : le dernier prix de chaque symbole, envoye tout de
  suite au client qui s'abonne (sinon il attendrait le prochain changement) ;
- cle FEED_KEY : presente tant que le flux du fournisseur est connecte. Le feed
  la rafraichit chaque seconde et l'efface a la coupure ; s'il s'arrete net,
  elle expire seule apres FEED_TTL secondes.
"""

from collections.abc import Iterable, Sequence

from pydantic import AwareDatetime, BaseModel, Field, TypeAdapter, ValidationError
from redis.asyncio import Redis

from app.core.logging import log

PRICES_CHANNEL = "prices"
FEED_KEY = "prices:feed"
FEED_TTL = 15  # secondes
# Une journee : la cle d'un actif retire du suivi finit par disparaitre.
LAST_PRICE_TTL = 24 * 3600


class Price(BaseModel):
    """Prix normalise, quel que soit le fournisseur."""

    symbol: str
    # Jamais infini : ecrit `null` en JSON, il rendrait illisible toute la liste de la seconde.
    price: float = Field(gt=0, allow_inf_nan=False)
    ts: AwareDatetime  # heure du prix chez le fournisseur, UTC
    source: str  # nom du fournisseur, comme Asset.source
    # Prix d'il y a 24 h (fenetre glissante), si le fournisseur le donne : le
    # front en tire la variation sur 24 h.
    open_24h: float | None = Field(default=None, gt=0, allow_inf_nan=False)


_PRICES = TypeAdapter(list[Price])


def last_price_key(symbol: str) -> str:
    return f"prices:last:{symbol}"


def decode(data: bytes | str) -> list[Price]:
    """Message du canal -> prix. Leve pydantic.ValidationError s'il est invalide."""
    return _PRICES.validate_json(data)


def parse(symbol: str, raw: bytes | str) -> Price | None:
    """Un prix illisible (ecrit par une autre version du feed) vaut un prix absent, et le
    journal technique le dit."""
    try:
        return Price.model_validate_json(raw)
    except ValidationError:
        log.warning("prices.unreadable", symbol=symbol)
        return None


async def publish(redis: Redis, prices: Sequence[Price], live: bool, source: str) -> None:
    """Une seconde de prix : diffusion, derniers prix connus, etat du flux."""
    async with redis.pipeline(transaction=False) as pipe:
        if prices:
            pipe.publish(PRICES_CHANNEL, _PRICES.dump_json(list(prices)))
            for price in prices:
                pipe.set(last_price_key(price.symbol), price.model_dump_json(), ex=LAST_PRICE_TTL)
        if live:
            pipe.set(FEED_KEY, source, ex=FEED_TTL)
        else:
            pipe.delete(FEED_KEY)
        await pipe.execute()


async def last_prices(redis: Redis, symbols: Iterable[str]) -> list[Price]:
    """Dernier prix connu de chaque symbole qui en a un."""
    wanted = list(symbols)
    if not wanted:
        return []
    raw_prices = await redis.mget([last_price_key(s) for s in wanted])
    found = (parse(s, raw) for s, raw in zip(wanted, raw_prices, strict=True) if raw is not None)
    return [price for price in found if price is not None]


async def feed_live(redis: Redis) -> bool:
    return bool(await redis.exists(FEED_KEY))
