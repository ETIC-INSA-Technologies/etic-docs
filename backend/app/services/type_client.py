"""Type de client d'une étude, particulier ou entreprise (GEN-14, décision du 2026-10-20).

**La** règle, partagée par la demande de la fenêtre de génération (`generation/demandes.py`)
et par la donnée `etude.type_client` que les conditions interrogent (`resolution_balises`) : le
choix enregistré dans le JSON d'étude (`type_client`) s'il y en a un, sinon **entreprise** quand
une entreprise est associée à la transaction HubSpot, **particulier** sinon. Tant que rien n'est
enregistré, c'est cette valeur déduite que la génération retient : un client sans entreprise
n'a rien à choisir.

Module pur : l'entreprise associée est celle du contexte d'étude, déjà lu (GEN-01).
"""

from __future__ import annotations

from app.core.constants import TYPE_CLIENT_ENTREPRISE, TYPE_CLIENT_PARTICULIER
from app.schemas.etude_json import EtudeJsonV6


def par_defaut(*, entreprise_associee: bool) -> str:
    """Le type proposé tant que rien n'est enregistré."""
    return TYPE_CLIENT_ENTREPRISE if entreprise_associee else TYPE_CLIENT_PARTICULIER


def retenu(modele: EtudeJsonV6 | None, *, entreprise_associee: bool) -> str:
    """Le type que la génération retient : l'enregistré, sinon celui de `par_defaut`."""
    if modele is not None and modele.type_client is not None:
        return modele.type_client
    return par_defaut(entreprise_associee=entreprise_associee)


#: Valeur imprimée de la donnée `etude.type_client`, que la condition de valeur interroge
#: (`{{#if type_client is Particulier}}`, décision du 2026-10-20 : pas de condition de plus
#: au catalogue pour un cas binaire).
_LIBELLES: dict[str, str] = {
    TYPE_CLIENT_PARTICULIER: "Particulier",
    TYPE_CLIENT_ENTREPRISE: "Entreprise",
}


def libelle(type_client: str) -> str:
    return _LIBELLES[type_client]
