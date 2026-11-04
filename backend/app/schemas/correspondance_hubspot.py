"""Contrat public de la correspondance HubSpot (ADM-04, décision §15.12 du cahier)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CategorieCorrespondance = Literal[
    "propriete_transaction",
    "propriete_contact",
    "propriete_ligne",
    "type_contrat",
    "type_contact",
    "civilite",
    "association",
]


class EntreeCorrespondanceOut(BaseModel):
    """Un nom propre au portail : la clé qui le règle, ce qu'il désigne, sa valeur en vigueur.

    `defaut` est le nom du portail d'ETIC, en vigueur tant que rien n'est réglé. `propriete`,
    pour une valeur de liste de choix (type de contrat, type de contact, civilité), est la clé de
    l'entrée de sa propriété ; `None` sinon.
    """

    model_config = ConfigDict(from_attributes=True)

    cle: str
    categorie: CategorieCorrespondance
    libelle: str
    defaut: str
    valeur: str
    propriete: str | None


class CorrespondanceHubSpotOut(BaseModel):
    """La correspondance entière. `avertissements` dit ce que l'enregistrement n'a pas pu
    vérifier sur le portail (accès refusé à l'app privée) ; vide en lecture."""

    model_config = ConfigDict(from_attributes=True)

    entrees: list[EntreeCorrespondanceOut]
    avertissements: list[str]


class EcartCorrespondanceOut(BaseModel):
    """Une entrée en vigueur que le portail ne connaît pas : sa clé, et ce qui manque."""

    cle: str
    message: str


class VerificationCorrespondanceOut(BaseModel):
    """Vérification de toute la correspondance sur le portail. `ecarts` vide : tout y existe,
    sauf ce que `avertissements` dit n'avoir pas pu vérifier (accès refusé à l'app privée)."""

    ecarts: list[EcartCorrespondanceOut]
    avertissements: list[str]


class OptionPortailOut(BaseModel):
    """Une option d'une liste de choix du portail : `valeur`, ce que l'API lit et ce qui se
    règle ; `libelle`, ce que HubSpot affiche."""

    valeur: str
    libelle: str


class ListeOptionsOut(BaseModel):
    """Les options d'une liste de choix, et `propriete`, le nom sous lequel elles ont été lues
    sur le portail : elles ne valent que tant que ce nom est celui en vigueur."""

    propriete: str
    options: list[OptionPortailOut]


class OptionsCorrespondanceOut(BaseModel):
    """Options du portail des listes de choix dont des valeurs se règlent, par clé de l'entrée
    de la propriété, lues sous son nom en vigueur. Une propriété inconnue du portail ou sans
    options est absente. `avertissements` : lecture refusée à l'app privée."""

    options: dict[str, ListeOptionsOut]
    avertissements: list[str]


class CorrespondanceHubSpotIn(BaseModel):
    """Écriture : clé d'une entrée → nom sur le portail. Une entrée absente garde sa valeur.

    Les valeurs ne sont pas typées ici : la forme admise dépend de la catégorie, et un refus
    se rend **par champ** (`details.errors[].loc = ["body", "valeurs", <clé>]`).
    """

    model_config = ConfigDict(extra="forbid")

    valeurs: dict[str, object] = Field(max_length=50)
