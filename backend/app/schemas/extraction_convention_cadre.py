"""Résultat d'extraction d'une convention cadre — schéma imposé à l'IA (cahier §5.6, PHA-08).

Une CC n'a ni phases ni montant (§15.37) : son analyse n'en lit rien. Elle lit ce qu'une CC
écrit et que l'étude porte : sa **synthèse** — la description et les objectifs que la fenêtre
de GEN-20 saisirait sinon —, le **type de client** (GEN-14), et de quoi poser ses deux dates
dans HubSpot (§15.55) :

- les dates imprimées dans les **cartouches de signature électronique**, une par cartouche,
  même répétée : la CC prend effet à la signature des deux parties, et c'est la dernière qui est
  sa date de signature. Le backend la retient (`services/convention_cadre.date_signature`) :
  l'IA recopie, elle ne compare pas ;
- la **durée de la convention-cadre**, en mois, telle que son article la donne : sa date de
  fin, qui n'est écrite nulle part, est la date de signature plus cette durée — un calcul que
  fait le backend, jamais l'IA.

Mêmes principes que l'extraction du phasage (`schemas/extraction_phasage.py`, dont ce module
reprend la base) : rien n'est inféré, le schéma est vérifié deux fois, aucune donnée
personnelle n'entre — ni identité, ni personne, ni clause fixe du modèle, ni montant, ni
acompte, ni garantie. **Aucun manque n'y bloque** : une description ou des objectifs absents
laissent ceux de l'étude — sinon, ils se saisiront à la génération (GEN-20) —, une date absente
laisse celle de HubSpot. Ce qui dépasse les bornes de la saisie n'est pas retenu, sans rejeter
l'analyse : un manque facultatif le dit.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Final, get_args

from pydantic import (
    BeforeValidator,
    ConfigDict,
    Field,
    WithJsonSchema,
    model_validator,
)

from app.core.typographie import nombre_francais
from app.schemas.etude_json import DateISO
from app.schemas.etude_json.v7 import LONGUEUR_MAX_TEXTE, TypeClient
from app.schemas.extraction_phasage import (
    MoisFacultatif,
    ResultatExtraction,
    TexteFacultatif,
    _Bloc,
    _manques_en_dernier,
    _texte_absent_vide,
    vide_en_none,
)

# La sortie structurée du fournisseur refuse un schéma qui compte trop de champs à type union
# (`schemas/extraction_phasage.py`, `TexteFacultatif`) : celui-ci n'en a **aucun**. La
# description est un `TexteFacultatif`, le type de client une chaîne parmi ses valeurs ou vide,
# la durée un `MoisFacultatif` — 0 valant absence ; la validation ramène chacun à `None`.

#: Type de client côté IA : l'une de ses valeurs, ou la chaîne vide s'il n'est pas dit.
TypeClientFacultatif = Annotated[
    TypeClient | None,
    BeforeValidator(vide_en_none),
    WithJsonSchema({"type": "string", "enum": [*get_args(TypeClient), ""]}),
]

#: Un objectif d'une convention cadre : une ligne — chaque objectif est une puce du document, et
#: les lignes du JSON d'étude les séparent (GEN-20). Mêmes bornes que la fenêtre de génération
#: (`schemas/generation.py`, `ObjectifCc`, `ObjectifsCc`).
LONGUEUR_MAX_OBJECTIF: Final[int] = 1_000
NOMBRE_MAX_OBJECTIFS: Final[int] = 15

Objectif = Annotated[str, Field(min_length=1, max_length=LONGUEUR_MAX_OBJECTIF)]

#: Raisons des manques que le backend déclare pour ce qu'il ne retient pas de la synthèse
#: (`ExtractionConventionCadre._retenir_dans_les_bornes`). Texte affiché à l'utilisateur.
RAISON_DESCRIPTION_TROP_LONGUE: Final[str] = (
    f"La description du document dépasse {nombre_francais(LONGUEUR_MAX_TEXTE, decimales=0)} "
    "caractères : elle n'est pas reprise."
)
RAISON_OBJECTIFS_EN_TROP: Final[str] = (
    f"Le document énonce plus de {NOMBRE_MAX_OBJECTIFS} objectifs : seuls les "
    f"{NOMBRE_MAX_OBJECTIFS} premiers sont repris."
)
_LONGUEUR_OBJECTIF_LISIBLE: Final[str] = nombre_francais(LONGUEUR_MAX_OBJECTIF, decimales=0)


def raison_objectifs_non_retenus(trop_longs: int, *, en_trop: bool) -> str:
    """La raison du manque qui dit les objectifs du document que le résultat ne retient pas :
    `trop_longs` dépassent la longueur d'un objectif, et, si `en_trop`, ceux au-delà du
    quinzième."""
    phrases = []
    if trop_longs == 1:
        phrases.append(
            f"Un objectif du document dépasse {_LONGUEUR_OBJECTIF_LISIBLE} caractères : il "
            "n'est pas repris."
        )
    elif trop_longs > 1:
        phrases.append(
            f"{trop_longs} objectifs du document dépassent {_LONGUEUR_OBJECTIF_LISIBLE} "
            "caractères : ils ne sont pas repris."
        )
    if en_trop:
        phrases.append(RAISON_OBJECTIFS_EN_TROP)
    return " ".join(phrases)


#: Chemin du manque des objectifs non retenus : le rang qui suit le dernier objectif retenu —
#: un rang vide, que l'aperçu affiche tant que la correction ne l'a pas levé (PHA-10).
CHEMIN_OBJECTIFS_NON_RETENUS: Final[re.Pattern[str]] = re.compile(r"^synthese\.objectifs\[\d+\]$")


def _une_ligne(texte: str) -> str:
    """Un texte ramené à une ligne : ses retours à la ligne deviennent des espaces."""
    return " ".join(texte.split())


def _champ(manque: Any) -> Any:
    """Le chemin d'un manque reçu, déjà validé ou encore brut."""
    return manque.get("champ") if isinstance(manque, dict) else getattr(manque, "champ", None)


class SyntheseConventionCadre(_Bloc):
    """Synthèse d'une convention cadre — la description et les objectifs du bloc `synthese` du
    JSON d'étude (GEN-20). Ses limites ne se lisent pas : la CC ne les écrit pas, et l'étude
    garde les siennes. Ses bornes sont celles de la saisie ; ce qui les dépasse dans une réponse
    de l'IA n'est pas retenu (`ExtractionConventionCadre._retenir_dans_les_bornes`)."""

    description: TexteFacultatif = _texte_absent_vide(
        "Court paragraphe qui décrit l'objet de la convention cadre, tel que le document le "
        "présente."
    )
    objectifs: list[Objectif] = Field(
        max_length=NOMBRE_MAX_OBJECTIFS,
        description=(
            "Objectifs de la collaboration énoncés par le document, un par entrée, chacun sur "
            "une ligne ; liste vide s'il n'en énonce aucun."
        ),
    )


class SyntheseFicheConventionCadre(_Bloc):
    """La synthèse que porte le JSON d'étude, telle quelle : sans les bornes de la saisie
    (GEN-20), que l'édition libre du JSON (MET-17) ne respecte pas forcément — une fiche ne se
    refuse pas pour un objectif trop long."""

    description: str | None
    objectifs: list[str]


class FicheConventionCadre(_Bloc):
    """Ce que l'étude sait déjà de ce que l'analyse d'une CC écrit (PHA-09) : sa synthèse et
    son type de client, transmis à l'IA avec le document. Mêmes champs que le résultat, pour que
    le fournisseur reprenne ce que le document ne dit pas sans table de correspondance."""

    synthese: SyntheseFicheConventionCadre
    type_client: TypeClient | None

    @property
    def vide(self) -> bool:
        """Vrai si l'étude ne sait encore rien de ce que l'analyse écrit."""
        return (
            self.synthese.description is None
            and not self.synthese.objectifs
            and self.type_client is None
        )


class ExtractionConventionCadre(ResultatExtraction):
    """Résultat complet de l'analyse d'une convention cadre (§5.6, PHA-08).

    `manques` en dernier, comme pour le phasage (`_manques_en_dernier`). Seule la synthèse peut y
    figurer, et jamais comme un manque bloquant : le type de client, les dates des cartouches et
    la durée ne sont jamais des manques (`_JAMAIS_MANQUANT`) — absents, l'étude et HubSpot gardent
    les leurs.
    """

    model_config = ConfigDict(json_schema_extra=_manques_en_dernier)

    synthese: SyntheseConventionCadre
    type_client: TypeClientFacultatif = Field(
        default=None,
        description=(
            "« particulier » ou « entreprise », uniquement si le document dit clairement qui est "
            "le client ; chaîne vide sinon, sans le déclarer manquant."
        ),
    )
    dates_signature: list[DateISO] = Field(
        default_factory=list,
        description=(
            "Dates imprimées dans les cartouches de signature électronique, une par cartouche — "
            "même date répétée si deux cartouches portent la même —, au format AAAA-MM-JJ, "
            "uniquement si le jour, le mois et l'année y sont écrits ; liste "
            "vide s'il n'y en a pas, sans le déclarer manquant. Ni la mention « Fait à », ni une "
            "autre date du texte n'y entrent."
        ),
    )
    duree_mois: MoisFacultatif = Field(
        default=None,
        description=(
            "Durée de la convention cadre, en mois, telle que l'article sur sa durée l'écrit ; "
            "0 s'il ne l'écrit pas, sans la déclarer manquante. Une durée écrite en années ne se "
            "convertit que si elle compte des années entières (« deux ans » : 24) ; aucune autre "
            "conversion."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _retenir_dans_les_bornes(cls, donnees: Any) -> Any:
        """La sortie structurée ne garantit ni le nombre d'objectifs ni la longueur d'un texte
        (`schemas/extraction_phasage.py`) : ce qui les dépasse n'est pas retenu, plutôt que de
        faire rejeter une réponse facturée, et un manque facultatif le dit — l'utilisateur
        corrige dans l'aperçu. Une description trop longue est absente ; un objectif trop long
        est écarté, et les quinze premiers des autres retenus. Un objectif tient sur une ligne :
        un retour à la ligne reçu devient une espace, une entrée vide est retirée."""
        if not isinstance(donnees, dict) or not isinstance(donnees.get("synthese"), dict):
            return donnees
        synthese = dict(donnees["synthese"])
        ajouts: dict[str, str] = {}

        description = synthese.get("description")
        if isinstance(description, str) and len(description.strip()) > LONGUEUR_MAX_TEXTE:
            synthese["description"] = None
            ajouts["synthese.description"] = RAISON_DESCRIPTION_TROP_LONGUE

        objectifs = synthese.get("objectifs")
        if isinstance(objectifs, list):
            lignes = [_une_ligne(texte) if isinstance(texte, str) else texte for texte in objectifs]
            lignes = [ligne for ligne in lignes if ligne != ""]
            retenus = [
                ligne
                for ligne in lignes
                if not isinstance(ligne, str) or len(ligne) <= LONGUEUR_MAX_OBJECTIF
            ]
            trop_longs, en_trop = len(lignes) - len(retenus), len(retenus) > NOMBRE_MAX_OBJECTIFS
            synthese["objectifs"] = retenus[:NOMBRE_MAX_OBJECTIFS]
            if trop_longs or en_trop:
                chemin = f"synthese.objectifs[{len(synthese['objectifs'])}]"
                ajouts[chemin] = raison_objectifs_non_retenus(trop_longs, en_trop=en_trop)

        donnees = {**donnees, "synthese": synthese}
        declares = donnees.get("manques")
        if ajouts and isinstance(declares, list):
            # Un manque du fournisseur au même chemin cède la place à celui qui dit pourquoi.
            donnees["manques"] = [
                *(manque for manque in declares if _champ(manque) not in ajouts),
                *({"champ": champ, "raison": raison} for champ, raison in ajouts.items()),
            ]
        return donnees

    @model_validator(mode="after")
    def _retirer_les_non_manques(self) -> ExtractionConventionCadre:
        """Filet de sécurité : le type de client, les dates et la durée ne sont jamais des
        manques — le fournisseur les déclare volontiers. Ne rejette ni n'ajoute rien."""
        self.manques = [m for m in self.manques if not _JAMAIS_MANQUANT.match(m.champ)]
        return self


#: Type de client, dates des cartouches et durée, ou l'un de leurs éléments : jamais un manque.
_JAMAIS_MANQUANT: Final[re.Pattern[str]] = re.compile(
    r"^(type_client|dates_signature|duree_mois)(?:$|[.\[])"
)
