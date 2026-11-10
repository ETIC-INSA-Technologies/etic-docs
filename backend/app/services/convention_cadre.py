"""Analyse d'une convention cadre — ce qui lui est propre (cahier §5.6, §15.55).

Une étude CC n'a qu'une source d'analyse, sa CC (PHA-08), et l'analyse en suit la machine à
états commune (`services/analyse_phasage.py`) sur un parcours réduit : sans phase ni montant,
rien n'est confronté à la transaction (PHA-04) et aucun manque ne bloque — un résultat lu est
`prete`. Ce module tient ce qui en diffère, sans état ni appel externe :

- la **fiche de l'étude** transmise à l'IA (PHA-09) : synthèse et type de client, tels que le
  JSON les porte ;
- les **deux dates** que l'application écrit dans HubSpot (§15.55) : la **date de signature**
  est la dernière des dates des cartouches de signature électronique — la CC prend effet à la
  signature des deux parties ; une seule date lue suffit, et sans aucune HubSpot garde la
  sienne ; la **date de fin** n'est écrite nulle part : c'est la date de signature plus la
  durée de la convention, que l'IA recopie en mois. Le backend calcule, l'IA jamais ;
- la **projection** de l'application : la description et les objectifs du bloc `synthese`, le
  type de client — rien d'autre du JSON d'étude ; ce que le document ne dit pas est conservé
  (PHA-09) ;
- la **correction** de l'aperçu (description, objectifs un par ligne, type de client).
"""

from __future__ import annotations

import calendar
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.schemas.etude_json import EtudeJsonV7
from app.schemas.extraction_convention_cadre import (
    CHEMIN_OBJECTIFS_NON_RETENUS,
    ExtractionConventionCadre,
    FicheConventionCadre,
)
from app.services import coherence_json, etudes_json


def fiche_etude(modele: EtudeJsonV7 | None) -> FicheConventionCadre | None:
    """Ce que l'étude sait déjà (PHA-09) : sa synthèse et son type de client, dans la forme du
    résultat — ou `None` si elle n'en sait rien. La fiche reprend ce que le JSON porte, sans les
    bornes de la saisie (GEN-20) : un objectif trop long, ou plus de quinze, saisis par
    l'édition libre du JSON (MET-17), partent tels quels."""
    if modele is None:
        return None
    fiche = FicheConventionCadre.model_validate(
        {
            "synthese": {
                "description": modele.synthese.description,
                "objectifs": etudes_json.objectifs_en_lignes(modele.synthese.objectifs),
            },
            "type_client": modele.type_client,
        }
    )
    return None if fiche.vide else fiche


def ajouter_mois(jour: date, mois: int) -> date | None:
    """`jour` décalé de `mois` mois calendaires ; le dernier jour du mois d'arrivée quand le
    même quantième n'y existe pas (31 janvier + 1 mois : 28 ou 29 février). `None` si la date
    d'arrivée sort du calendrier : rien ici ne lève."""
    rang = jour.month - 1 + mois
    annee, mois_arrivee = jour.year + rang // 12, rang % 12 + 1
    if not date.min.year <= annee <= date.max.year:
        return None
    dernier = calendar.monthrange(annee, mois_arrivee)[1]
    return date(annee, mois_arrivee, min(jour.day, dernier))


def date_signature(extraction: ExtractionConventionCadre) -> date | None:
    """La date de signature de la CC (§15.55) : la dernière des dates de ses cartouches de
    signature — une seule suffit —, ou `None` s'il n'y en a aucune : HubSpot garde la sienne."""
    return max(extraction.dates_signature, default=None)


def date_fin(extraction: ExtractionConventionCadre) -> date | None:
    """La date de fin de la CC (§15.55), fin de la période où l'on peut signer des BC : sa date
    de signature plus sa durée. Sans l'une ou l'autre, `None` — HubSpot garde la sienne."""
    signature = date_signature(extraction)
    if signature is None or extraction.duree_mois is None:
        return None
    return ajouter_mois(signature, extraction.duree_mois)


def proprietes_du_document(extraction: ExtractionConventionCadre) -> dict[str, str | int]:
    """Les propriétés de la transaction que l'application écrit (§15.55), par nom HubSpot
    logique, au format `AAAA-MM-JJ` : `date_signature` et `date_de_fin` — la seconde, calculée,
    l'est par exception à « quand le document les donne » (PHA-09). Aucun montant (§15.37)."""
    dates = {"signature": date_signature(extraction), "fin_etude": date_fin(extraction)}
    return {
        coherence_json.PROPRIETES_DATES[champ]: valeur.isoformat()
        for champ, valeur in dates.items()
        if valeur is not None
    }


def projeter(
    db: Session,
    *,
    etude_id: int,
    extraction: ExtractionConventionCadre,
    phasage: Mapping[str, Any],
) -> etudes_json.ProjectionPhasage:
    """Le JSON d'étude tel que l'application l'écrirait — aperçu et application passent par
    lui (`etudes_json.projeter_convention_cadre`)."""
    return etudes_json.projeter_convention_cadre(
        db,
        etude_id=etude_id,
        description=extraction.synthese.description,
        objectifs=extraction.synthese.objectifs,
        type_client=extraction.type_client,
        phasage=phasage,
    )


def extraction_corrigee(
    extraction: ExtractionConventionCadre,
    *,
    description: str | None,
    objectifs: Sequence[str],
    type_client: str | None,
) -> ExtractionConventionCadre:
    """Le résultat corrigé dans l'aperçu (PHA-06) : la description et les objectifs remplacés,
    le type de client aussi — absents (`None`, aucun objectif), l'application garde ceux de
    l'étude. Les dates des cartouches et la durée ne se corrigent pas : elles se relisent par
    « compléter ». Revalidé par son schéma : les manques comblés sortent de la liste à
    l'affichage, et celui des objectifs que le document dépassait tombe — la correction les a
    relus."""
    lu = extraction.model_dump(mode="json")
    return ExtractionConventionCadre.model_validate(
        {
            **lu,
            "manques": [
                manque
                for manque in lu["manques"]
                if not CHEMIN_OBJECTIFS_NON_RETENUS.match(manque["champ"])
            ],
            "synthese": {"description": description, "objectifs": list(objectifs)},
            "type_client": type_client,
        }
    )
