"""Les éléments d'une étude tels que l'API les **sert** : synthèse, livrables, éléments à fournir
par le client — les mêmes pour l'aperçu de la carte (`schemas/carte.py`) et pour le résultat
d'une analyse incomplète que l'éditeur « À compléter » pré-remplit (`schemas/phasage.py`).

Schémas de lecture, dédiés plutôt que les blocs du JSON d'étude (`schemas/etude_json`) : ceux-là
sont des schémas d'**écriture** — `extra="forbid"`, contraintes de saisie — et l'admin en dérive
ses types. Un champ ajouté à un élément du JSON d'étude s'ajoute ici une fois.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class SyntheseOut(BaseModel):
    """Synthèse de l'étude (§5.4.1) : trois textes, ou rien."""

    model_config = ConfigDict(from_attributes=True)

    description: str | None
    objectifs: str | None
    limites: str | None


class ElementOut(BaseModel):
    """Champs texte d'un livrable ou d'un élément à fournir par le client.

    Le livrable y ajoute sa phase de rattachement (`LivrableOut`), l'élément ses phases
    (`ElementClientOut`) ; l'identifiant d'un livrable (MET-20) n'est jamais servi.
    """

    model_config = ConfigDict(from_attributes=True)

    nom: str
    fonctionnalites: str | None
    utilisation: str | None
    ressources: str | None
    format: str | None


class LivrableOut(ElementOut):
    """Un livrable, avec ses limites propres et le numéro de la phase qui le produit (GEN-16)."""

    #: Ce que la junior-entreprise n'assurera pas pour ce livrable, une limite par ligne.
    limites: str | None
    #: `null` : le livrable n'est rattaché à aucune phase — signalé après application.
    phase: int | None


class ElementClientOut(ElementOut):
    """Un élément à fournir par le client, avec les phases où il est nécessaire (GEN-16)."""

    #: Vide : l'élément n'est rattaché à aucune phase — signalé après application.
    phases: list[int]
