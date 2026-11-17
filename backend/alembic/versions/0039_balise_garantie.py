"""Balise de la garantie : `hubspot.transaction.garantie` remplace `type_de_livrable`.

Revision ID: 0039
Revises: 0038
Create Date: 2026-10-31

L'utilisateur a supprimé du portail HubSpot la propriété de transaction `type_de_livrable` (liste
« Rapport d'études / Autres livrables ») et l'a remplacée par `garantie`, « Durée de la garantie
(en mois) », un nombre, obligatoire pour passer l'étape « PC acceptée ». Les templates ne lisaient
le type de livrable que pour choisir entre une garantie de 1 mois (rapport) et de 3 mois (tout
autre livrable) : ils impriment désormais la durée elle-même.

Toute balise de source `hubspot.transaction.type_de_livrable` est **renommée** — sa source,
sa clé si c'est encore celle des templates d'ETIC et que la nouvelle est libre, sa description si
c'est encore celle de la liste de référence. Elle garde son identifiant, donc ses rattachements
aux types. Si la nouvelle clé est déjà prise (balise créée à la main dans l'admin), l'ancienne ne
change que de source — ni clé ni description : elle ne désigne plus une propriété disparue, et
les templates emploient la balise existante.

Le format reste `texte` : la valeur brute du nombre (« 3 ») s'imprime telle quelle.

Idempotente : rejouée, elle ne trouve plus de balise de l'ancienne source. `downgrade`
symétrique — il rend une source que le portail ne connaît plus. Il ne distingue pas une balise
`garantie` créée à la main avant l'`upgrade` de celle qu'il a renommée : il la ramène aussi.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Clé (égale à la source) et description de la liste de référence, avant → après.
AVANT: tuple[str, str] = (
    "hubspot.transaction.type_de_livrable",
    "Transaction — propriété HubSpot « type_de_livrable »",
)
APRES: tuple[str, str] = (
    "hubspot.transaction.garantie",
    "Transaction — propriété HubSpot « garantie »",
)

_BALISES = sa.table(
    "balises",
    sa.column("id", sa.BigInteger),
    sa.column("cle", sa.Text),
    sa.column("source", sa.Text),
    sa.column("description", sa.Text),
)


def _cle_prise(cle: str) -> bool:
    connexion = op.get_bind()
    requete = sa.select(_BALISES.c.id).where(_BALISES.c.cle == cle)
    return connexion.execute(requete).first() is not None


def _renommer(ancien: tuple[str, str], nouveau: tuple[str, str]) -> None:
    """Les balises de source `ancien` prennent la source `nouveau` ; la clé et la description
    suivent si elles sont encore celles de `ancien` (et la clé, si `nouveau` est libre)."""
    (source_ancienne, description_ancienne), (source_nouvelle, description_nouvelle) = (
        ancien,
        nouveau,
    )
    valeurs: dict[str, object] = {"source": source_nouvelle}
    if not _cle_prise(source_nouvelle):
        valeurs["cle"] = sa.case(
            (_BALISES.c.cle == source_ancienne, source_nouvelle), else_=_BALISES.c.cle
        )
        valeurs["description"] = sa.case(
            (_BALISES.c.description == description_ancienne, description_nouvelle),
            else_=_BALISES.c.description,
        )
    op.execute(_BALISES.update().where(_BALISES.c.source == source_ancienne).values(**valeurs))


def upgrade() -> None:
    _renommer(AVANT, APRES)


def downgrade() -> None:
    _renommer(APRES, AVANT)
