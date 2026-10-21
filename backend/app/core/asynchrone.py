"""Lectures asynchrones lancées ensemble — sans dépendance métier."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from typing import Any


async def ensemble(*lectures: Awaitable[Any]) -> list[Any]:
    """Attend des lectures indépendantes lancées **ensemble**, puis relève la première erreur.

    `return_exceptions` : un échec n'abandonne pas les autres lectures en vol, dont l'exception
    finirait en « Task exception was never retrieved ». La première erreur **dans l'ordre des
    lectures** est relevée, pas la première survenue : l'ordre des arguments est l'ordre des
    refus, quel que soit le service qui répond le plus vite.
    """
    resultats = await asyncio.gather(*lectures, return_exceptions=True)
    for resultat in resultats:
        if isinstance(resultat, BaseException):
            raise resultat
    return resultats
