"""JSON d'étude v6 : `total_signe_sans_frais` devient `montant_total_sans_frais`.

Revision ID: 0043
Revises: 0042
Create Date: 2026-11-02

Le portail d'ETIC a renommé la propriété de transaction du montant total sans frais
`montant_total_sans_frais` ; le nom interne d'ETIC Docs le suit, pour que le nom par défaut de
la Correspondance HubSpot soit celui du portail. Tout ce que la base porte sous l'ancien nom est
renommé :

- **JSON d'étude** : `transaction.total_signe_sans_frais` → `montant_total_sans_frais`, chaque
  payload en version 5 passant en version 6, colonne `schema_version` comprise
  (`app/schemas/etude_json/__init__.py`, procédure de montée de version) ;
- **balises** : la source `transaction.total_signe_sans_frais` (catalogue) et
  `hubspot.transaction.total_signe_sans_frais` (propriété lue sur le portail, renommée elle
  aussi) ; les **clés** ne changent pas — elles sont écrites dans les templates du Drive ;
- **correspondance HubSpot** : la clé `hubspot.propriete_transaction.total_signe_sans_frais`
  devient `hubspot.propriete_transaction.montant_total_sans_frais` ; une valeur égale au nouveau
  nom, que le seed posait, est désormais le défaut et disparaît ;
- **incohérences** : le détail consigné d'un `montant_incoherent` (`composantes`), relu par la
  rédaction des épisodes, clos compris.

Le journal d'audit n'est pas touché : il est immuable (`DATABASE.md` §9) et garde les noms en
vigueur au moment de chaque écriture.

`downgrade` : la conversion inverse, sauf là où l'ancien nom désignerait une propriété que le
portail n'a plus — la correspondance retrouve sous l'ancienne clé le nom
`montant_total_sans_frais`, et une source `hubspot.transaction.montant_total_sans_frais` reste
telle quelle.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ANCIEN = "total_signe_sans_frais"
NOUVEAU = "montant_total_sans_frais"
CLE_ANCIENNE = f"hubspot.propriete_transaction.{ANCIEN}"
CLE_NOUVELLE = f"hubspot.propriete_transaction.{NOUVEAU}"
#: Source du catalogue (nom interne), et propriété lue sous son nom sur le portail — qui n'a
#: plus l'ancien : le `downgrade` ne ramène que la première.
SOURCE_CATALOGUE = "transaction."
SOURCE_PORTAIL = "hubspot.transaction."

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_ETUDES_JSON = sa.table(
    "etudes_json",
    sa.column("id", sa.BigInteger),
    sa.column("payload", _JSON),
    sa.column("schema_version", sa.Integer),
)
_BALISES = sa.table("balises", sa.column("id", sa.BigInteger), sa.column("source", sa.Text))
_PARAMETRES = sa.table(
    "parametres",
    sa.column("cle", sa.Text),
    sa.column("valeur", _JSON),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
_INCOHERENCES = sa.table(
    "incoherences", sa.column("id", sa.BigInteger), sa.column("details", _JSON)
)


def _nom(texte: str, ancien: str, nouveau: str) -> str:
    """`texte` renommé s'il est le nom `ancien` ou un chemin qui s'y termine
    (`transaction.total_signe_sans_frais`, que `json_divergent` consigne), inchangé sinon."""
    if texte == ancien:
        return nouveau
    if texte.endswith(f".{ancien}"):
        return f"{texte[: -len(ancien)]}{nouveau}"
    return texte


def renommer_cles(valeur: Any, ancien: str, nouveau: str) -> Any:
    """`valeur` où le nom `ancien`, ou un chemin qui s'y termine, devient `nouveau`, à toute
    profondeur : clés de dictionnaire et chaînes (la liste `champs` d'un `json_divergent`).

    Pure — aucun accès base, aucun import de `app.*` — pour être testée seule.
    """
    if isinstance(valeur, dict):
        return {
            _nom(cle, ancien, nouveau): renommer_cles(element, ancien, nouveau)
            for cle, element in valeur.items()
        }
    if isinstance(valeur, list):
        return [renommer_cles(element, ancien, nouveau) for element in valeur]
    if isinstance(valeur, str):
        return _nom(valeur, ancien, nouveau)
    return valeur


def convertir_v5_v6(payload: dict[str, Any]) -> dict[str, Any]:
    """Payload v6 : la clé du bloc `transaction` renommée, rien d'autre."""
    converti = dict(payload)
    if isinstance(converti.get("transaction"), dict):
        converti["transaction"] = renommer_cles(converti["transaction"], ANCIEN, NOUVEAU)
    converti["schema_version"] = 6
    return converti


def convertir_v6_v5(payload: dict[str, Any]) -> dict[str, Any]:
    converti = dict(payload)
    if isinstance(converti.get("transaction"), dict):
        converti["transaction"] = renommer_cles(converti["transaction"], NOUVEAU, ANCIEN)
    converti["schema_version"] = 5
    return converti


def _etudes_json(depuis: int, vers: int, conversion: Any) -> None:
    connexion = op.get_bind()
    lignes = connexion.execute(
        sa.select(_ETUDES_JSON.c.id, _ETUDES_JSON.c.payload).where(
            _ETUDES_JSON.c.schema_version == depuis
        )
    )
    for identifiant, payload in list(lignes):
        connexion.execute(
            sa.update(_ETUDES_JSON)
            .where(_ETUDES_JSON.c.id == identifiant)
            .values(payload=conversion(payload), schema_version=vers)
        )


def _balises(ancien: str, nouveau: str, *prefixes: str) -> None:
    for prefixe in prefixes:
        op.get_bind().execute(
            sa.update(_BALISES)
            .where(_BALISES.c.source == f"{prefixe}{ancien}")
            .values(source=f"{prefixe}{nouveau}")
        )


def _incoherences(ancien: str, nouveau: str) -> None:
    connexion = op.get_bind()
    # Filtre grossier sur le texte, pour ne pas relire toute la table ; la comparaison qui suit
    # écarte une valeur qui citerait le nom sans en être une clé.
    lignes = connexion.execute(
        sa.select(_INCOHERENCES.c.id, _INCOHERENCES.c.details).where(
            sa.cast(_INCOHERENCES.c.details, sa.Text).contains(ancien, autoescape=True)
        )
    )
    for identifiant, details in list(lignes):
        renommes = renommer_cles(details, ancien, nouveau)
        if renommes != details:
            connexion.execute(
                sa.update(_INCOHERENCES)
                .where(_INCOHERENCES.c.id == identifiant)
                .values(details=renommes)
            )


def _parametres() -> dict[str, Any]:
    """Valeur enregistrée de l'ancienne et de la nouvelle clé de correspondance, si présentes."""
    lignes = op.get_bind().execute(
        sa.select(_PARAMETRES.c.cle, _PARAMETRES.c.valeur).where(
            _PARAMETRES.c.cle.in_([CLE_ANCIENNE, CLE_NOUVELLE])
        )
    )
    return dict(list(lignes))


def _poser(cle: str, valeur: Any) -> None:
    op.get_bind().execute(
        sa.insert(_PARAMETRES).values(cle=cle, valeur=valeur, updated_at=sa.func.now())
    )


def _retirer(cle: str) -> None:
    op.get_bind().execute(sa.delete(_PARAMETRES).where(_PARAMETRES.c.cle == cle))


def upgrade() -> None:
    _etudes_json(5, 6, convertir_v5_v6)
    _balises(ANCIEN, NOUVEAU, SOURCE_CATALOGUE, SOURCE_PORTAIL)
    _incoherences(ANCIEN, NOUVEAU)
    enregistrees = _parametres()
    if CLE_ANCIENNE not in enregistrees:
        return
    _retirer(CLE_ANCIENNE)
    valeur = enregistrees[CLE_ANCIENNE]
    # Le nouveau nom est désormais le défaut : le garder enregistré ne dirait rien de plus.
    if valeur != NOUVEAU and CLE_NOUVELLE not in enregistrees:
        _poser(CLE_NOUVELLE, valeur)


def downgrade() -> None:
    _etudes_json(6, 5, convertir_v6_v5)
    _balises(NOUVEAU, ANCIEN, SOURCE_CATALOGUE)
    _incoherences(NOUVEAU, ANCIEN)
    enregistrees = _parametres()
    _retirer(CLE_NOUVELLE)
    if CLE_ANCIENNE not in enregistrees:
        _poser(CLE_ANCIENNE, enregistrees.get(CLE_NOUVELLE, NOUVEAU))
