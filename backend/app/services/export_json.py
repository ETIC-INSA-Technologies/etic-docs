"""Export en masse des JSON d'étude — MET-12 (cahier §5.4.6).

Le critère d'acceptation de MET-12 est précis : « un endpoint exporte l'ensemble des JSON
**valides**, chacun avec **sa version de schéma** ». Trois conséquences directes :

- chaque étude exportée est **revalidée** contre le schéma de sa propre version ; un payload
  corrompu ne contamine pas l'export ;
- les études écartées sont **listées avec leur raison** — un export silencieusement partiel
  produirait un index vectoriel troué, et le trou serait invisible ;
- ce qui sort est le payload **recalculé** (MET-06) : l'export est donc toujours cohérent
  sur ses champs calculés, y compris si une ligne avait été écrite hors API.

La vectorisation elle-même relève du Lot 3 (§3.4) : ce module produit un format
stable, il n'indexe rien.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session, contains_eager

from app.core.errors import AppError
from app.models import Etude, EtudeJson
from app.schemas.etude_json import SCHEMA_VERSION_COURANTE, payload_normalise, valider_payload
from app.schemas.export import ExportEtudeIgnoree, ExportEtudeJson, ExportEtudesJson

#: Identifiant du format d'enveloppe. Stable : un consommateur peut refuser ce qu'il ne sait
#: pas lire au lieu de l'interpréter de travers. Version 2 (JSON d'étude v4) : `sync_source`
#: retiré de chaque étude, `sync_at` nul pour un JSON jamais synchronisé.
FORMAT_EXPORT: Final[str] = "eticdocs.etudes_json"
FORMAT_EXPORT_VERSION: Final[int] = 2

#: Borne dure du nombre d'études par appel. L'export est un endpoint HTTP synchrone : sans
#: borne, une base de plusieurs milliers d'études produirait une réponse que ni le serveur
#: ni le client ne sauraient manipuler.
LIMITE_MAX: Final[int] = 5000


def exporter(db: Session, *, limit: int = LIMITE_MAX, offset: int = 0) -> ExportEtudesJson:
    """Exporte les JSON d'étude valides, chacun avec sa version de schéma (MET-12).

    Lecture pure : aucune écriture, aucun effet de bord, donc pas d'entrée d'audit — un
    export ne modifie rien (NFR-04 vise les actions sensibles, pas les consultations).
    """
    borne = max(1, min(int(limit), LIMITE_MAX))

    # Une seule jointure sur `etudes`, qui sert au tri **et** charge l'étude de chaque ligne.
    requete = (
        select(EtudeJson)
        .join(EtudeJson.etude)
        .options(contains_eager(EtudeJson.etude))
        .order_by(Etude.numero, EtudeJson.id)
        .limit(borne)
        .offset(max(0, int(offset)))
    )

    exportees: list[ExportEtudeJson] = []
    ignorees: list[ExportEtudeIgnoree] = []

    for ligne in db.execute(requete).scalars().all():
        etude = ligne.etude
        try:
            modele = valider_payload(ligne.payload, version=ligne.schema_version)
        except AppError as erreur:
            # Un JSON invalide n'interrompt pas l'export : il est signalé et l'export
            # continue. Le message est déjà en français et sans donnée saisie (MET-07).
            ignorees.append(
                ExportEtudeIgnoree(
                    etude_id=ligne.etude_id,
                    numero=etude.numero,
                    raison=erreur.message,
                )
            )
            continue

        exportees.append(
            ExportEtudeJson(
                etude_id=ligne.etude_id,
                numero=etude.numero,
                hubspot_deal_id=etude.hubspot_deal_id,
                schema_version=ligne.schema_version,
                sync_at=ligne.sync_at,
                payload=payload_normalise(modele),
            )
        )

    return ExportEtudesJson(
        format=FORMAT_EXPORT,
        format_version=FORMAT_EXPORT_VERSION,
        genere_le=datetime.now(UTC),
        schema_version_courante=SCHEMA_VERSION_COURANTE,
        nombre=len(exportees),
        etudes=exportees,
        ignorees=ignorees,
    )
