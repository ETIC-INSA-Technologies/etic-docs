"""Contrat public des paramètres applicatifs (ADM-04)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.chiffrement import vue_publique
from app.services import parametres


class ParametreOut(BaseModel):
    """Un paramètre persisté. `valeur` est un JSON libre (scalaire ou objet).

    **Sauf un secret d'intégration** (clé API du fournisseur d'IA, ADM-04) : sa valeur porte
    un chiffré, jamais sérialisé. L'API en rend `{"secret": true, "apercu":
    "sk-ant-api03-1FL...ZwAA"}` — l'aperçu de la Console du fournisseur, tel qu'il s'affiche
    (NFR-02).
    """

    model_config = ConfigDict(from_attributes=True)

    cle: str
    valeur: Any
    updated_at: datetime

    @field_validator("valeur", mode="before")
    @classmethod
    def _masquer_les_secrets(cls, valeur: Any) -> Any:
        """L'invariant porte sur la **forme** : une valeur qui porte un chiffré ne sort pas
        telle quelle, quelle que soit la route qui construit le schéma."""
        return vue_publique(valeur)


class BornesOut(BaseModel):
    """Bornes d'un réglage chiffré, celles du refus `422` ; une borne absente ne contraint pas."""

    minimum: float | None = None
    minimum_exclu: float | None = None
    maximum: float | None = None
    maximum_exclu: float | None = None


class ReglageOut(BaseModel):
    """Une clé du registre des réglages (`services/parametres.py::REGLAGES`).

    `defaut` : la valeur qui s'applique tant que la clé n'est pas enregistrée — `null` pour un
    réglage qui n'en a pas. `refus` : le message d'une valeur non admise. `bornes` et `entier` :
    ce qu'admet un nombre ; la forme d'un texte (identifiant, adresse) reste à l'écran.
    """

    cle: str
    defaut: float | int | str | None
    refus: str
    bornes: BornesOut
    entier: bool


class ModeleIAOut(BaseModel):
    """Un modèle proposé au réglage `ia.modele` : `id` s'enregistre, `nom` s'affiche."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    nom: str


class ParametreMajIn(BaseModel):
    """Écriture d'un paramètre (ADM-04) — la clé vient du chemin, jamais du corps.

    `valeur` est volontairement non typée : son type dépend de la clé (nombre, texte, objet),
    et chaque clé est validée par son entrée du registre `REGLAGES` — ajouter un réglage ne
    change pas le contrat (ADM-04).
    """

    model_config = ConfigDict(extra="forbid")

    valeur: Any = Field(default=None)


class EssaiCanalAlertesIn(BaseModel):
    """Essai du canal Slack des alertes : son identifiant, enregistré ou seulement saisi —
    la forme du réglage `slack.canal_alertes`, sans le vide."""

    model_config = ConfigDict(extra="forbid")

    canal: str = Field(description="Identifiant du canal (`C0123ABCD`).")

    @field_validator("canal")
    @classmethod
    def _forme_du_reglage(cls, canal: str) -> str:
        reglage = parametres.REGLAGES[parametres.CLE_SLACK_CANAL_ALERTES]
        if canal == "" or not reglage.admis(canal):
            raise ValueError(reglage.refus)
        return canal
