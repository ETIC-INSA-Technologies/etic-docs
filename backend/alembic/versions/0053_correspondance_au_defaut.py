"""Correspondance HubSpot : un nom égal à son défaut n'est plus enregistré (ADM-04).

Revision ID: 0053
Revises: 0052
Create Date: 2026-11-08

Même règle que 0052 pour les réglages, appliquée aux noms propres au portail (`hubspot.*`) :
remettre un nom à son défaut supprimait jusqu'ici le réglage de la page Paramètres, mais
l'enregistrait pour la correspondance HubSpot, où il restait figé. Désormais
`correspondance_hubspot._ecrire` supprime la clé (`parametres.definir_reservee`).

Cette migration met les bases existantes en conformité : chaque clé `hubspot.*` enregistrée au
nom par défaut est supprimée — ce qui ne change pas la valeur en vigueur. Défauts recopiés de
`services/correspondance_hubspot.py::ENTREES` tels qu'ils sont à cette révision (une migration
n'importe pas `app.*`, DATABASE.md §8).

`downgrade` : rien. Un nom absent vaut son défaut avant comme après : le recréer ne changerait
rien, et rien ne distingue une clé que cette migration a supprimée d'une clé jamais réglée.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0053"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_PARAMETRES = sa.table("parametres", sa.column("cle", sa.Text), sa.column("valeur", _JSON))

#: Nom par défaut de chaque entrée de la correspondance, à cette révision.
DEFAUTS: Final[dict[str, str]] = {
    "hubspot.propriete_transaction.type_de_contrat": "type_de_contrat",
    "hubspot.propriete_transaction.montant_total_sans_frais": "montant_total_sans_frais",
    "hubspot.propriete_transaction.frais_de_gestion": "frais_de_gestion",
    "hubspot.propriete_transaction.eco_participation": "eco_participation",
    "hubspot.propriete_transaction.nombre_de_jeh": "nombre_de_jeh",
    "hubspot.propriete_transaction.date_signature": "date_signature",
    "hubspot.propriete_transaction.date_de_fin": "date_de_fin",
    "hubspot.propriete_transaction.charge_de_qualite": "charge_de_qualite",
    "hubspot.propriete_transaction.responsable_ua": "responsable_ua",
    "hubspot.propriete_transaction.slack_intervenant_id": "slack_intervenant_id",
    "hubspot.propriete_transaction.slack_canal_etude_id": "slack_canal_etude_id",
    "hubspot.propriete_contact.civilite_contact": "civilite_contact",
    "hubspot.propriete_contact.type_de_contact": "type_de_contact",
    "hubspot.propriete_contact.adresse": "adresse",
    "hubspot.propriete_contact.code_postal": "code_postal",
    "hubspot.propriete_contact.date_of_birth": "date_of_birth",
    "hubspot.propriete_contact.nationalite": "nationalite",
    "hubspot.propriete_contact.n__de_securite_social": "n__de_securite_social",
    "hubspot.propriete_ligne.numero_de_phase": "numero_de_phase",
    "hubspot.propriete_ligne.semaine_de_debut": "semaine_de_debut",
    "hubspot.propriete_ligne.semaines": "semaines",
    "hubspot.type_contrat.ce": "CE",
    "hubspot.type_contrat.cc": "CC",
    "hubspot.type_contrat.bc": "BC",
    "hubspot.type_contact.intervenant_valide": "intervenant valide",
    "hubspot.type_contact.intervenant_alumni": "intervenant alumni",
    "hubspot.civilite.m": "M.",
    "hubspot.civilite.mme": "Mme.",
    "hubspot.association.client": "Client.e",
    "hubspot.association.intervenant": "Intervenant.e",
    "hubspot.association.signataire": "Signataire",
    "hubspot.association.payeur": "payeur",
}


def upgrade() -> None:
    connexion = op.get_bind()
    lignes = connexion.execute(
        sa.select(_PARAMETRES.c.cle, _PARAMETRES.c.valeur).where(
            _PARAMETRES.c.cle.in_(list(DEFAUTS))
        )
    )
    a_supprimer = [cle for cle, valeur in lignes if valeur == DEFAUTS[cle]]
    if a_supprimer:
        connexion.execute(sa.delete(_PARAMETRES).where(_PARAMETRES.c.cle.in_(a_supprimer)))


def downgrade() -> None:
    """Rien à défaire : un nom absent vaut son défaut (voir la docstring du module)."""
