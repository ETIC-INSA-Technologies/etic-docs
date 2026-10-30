"""Horloge de l'application — un seul endroit qui dit « maintenant », en UTC (`DATABASE.md` §1).

Même rôle que `app/core/clock.py` d'ETIC Members : l'application n'écrit que de l'UTC, et les
horodatages relus de SQLite (suite de tests) reviennent naïfs là où PostgreSQL les rend
explicites. `en_utc` les ramène à la même forme, sans quoi leur comparaison lève.

Exception volontaire : `auth/liage_carte.py::_maintenant` dérive son heure de `time.time()`,
l'horloge que lit `itsdangerous` — voir sa docstring.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Final
from zoneinfo import ZoneInfo

#: Le fuseau des dates civiles d'un document : celui d'ETIC, heure d'été comprise. La base des
#: fuseaux est celle du système (paquet Debian `tzdata`, requis dans l'image `python:3.12-slim`).
_PARIS: Final[ZoneInfo] = ZoneInfo("Europe/Paris")


def maintenant() -> datetime:
    """L'instant courant, en UTC explicite."""
    return datetime.now(UTC)


def en_utc(valeur: datetime) -> datetime:
    """Horodatage relu de la base, ramené en UTC explicite.

    Une valeur naïve est de l'UTC par construction : l'application n'en écrit pas d'autre.
    """
    return valeur if valeur.tzinfo is not None else valeur.replace(tzinfo=UTC)


def date_a_paris(instant: datetime) -> date:
    """La date civile à Paris d'un instant, heure d'été comprise (`Europe/Paris`).

    Un instant naïf est de l'UTC, comme tout horodatage de l'application.
    """
    return en_utc(instant).astimezone(_PARIS).date()
