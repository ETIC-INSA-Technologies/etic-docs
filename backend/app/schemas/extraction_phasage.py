"""Résultat d'extraction du phasage technique — schéma imposé à l'IA (PHA-02, cahier §5.6).

Ce module est le **contrat de sortie** du fournisseur d'IA (INT-08) : ce que l'analyse d'un
phasage technique a le droit de rendre, et rien d'autre. Il n'est **pas** le JSON d'étude
(`schemas/etude_json/v2.py`) : il en est la matière première. L'application d'une analyse
confirmée (PHA-06) recopie ces blocs dans le JSON, après le rapprochement des intervenants
avec HubSpot (PHA-04).

Trois principes, tous issus de PHA-02 :

- **Rien n'est inféré.** Chaque champ attendu est soit extrait du document, soit **déclaré
  manquant** dans `manques` (champ concerné et raison). Les feuilles extractibles sont donc
  *obligatoires et nullables* (`str | None` sans valeur par défaut) : le fournisseur doit
  émettre un `null` explicite, il ne peut pas se taire en omettant la clé. Une répartition de
  JEH absente est un manque, jamais une répartition inventée.
- **Le schéma est vérifié deux fois.** La sortie structurée du fournisseur garantit la
  *forme* (types, clés, énumérations) ; elle ne garantit **pas** les contraintes fines — le
  SDK Anthropic déplace `ge`, `min_length` et consorts dans la `description` du schéma JSON
  envoyé, où elles ne sont qu'une prière adressée au modèle. C'est la validation Pydantic de
  ce module qui les fait respecter, et elle ne fait pas confiance à la première : un
  `nb_jeh` négatif, un numéro de phase nul ou une date de fin antérieure à la date de début
  font rejeter le résultat (analyse `echouee`, relançable — PHA-03).
- **Aucune donnée personnelle du CRM n'entre ici (NFR-05, INT-09).** Un intervenant n'est
  qu'un **prénom et un nom lus dans le PDF** : ni identifiant de contact HubSpot, ni e-mail,
  ni téléphone. L'IA lit un document, elle ne connaît pas l'annuaire. Le rapprochement avec
  les contacts de la transaction est le travail de PHA-04, en aval, côté backend.
  `extra="forbid"` rend cette minimisation exécutable dans les deux sens : ce schéma sert
  aussi à retyper le **résultat précédent** renvoyé au fournisseur (PHA-05), qui ne peut donc
  pas se charger en route d'un identifiant de contact.

Les noms de champs sont **ceux du JSON d'étude** (`nb_jeh`, `prix_jeh`, `date_debut`,
`titre`, `fonctionnalites`…) partout où le contenu est le même : l'application de PHA-06 est
alors une recopie lisible, et non une table de correspondance à maintenir.
"""

from __future__ import annotations

from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.etude_json.v2 import DateISO

#: Longueur maximale d'un texte libre extrait — alignée sur le JSON d'étude, qui devra
#: l'accepter à l'application (PHA-06). Plus permissif ici ne ferait que déplacer le refus.
_LONGUEUR_MAX_TEXTE: Final[int] = 20_000
_LONGUEUR_MAX_COURTE: Final[int] = 300
#: Chemin d'un manque et sa raison : assez long pour être lisible, assez court pour qu'une
#: réponse verbeuse ne remplisse pas la base.
_LONGUEUR_MAX_CHEMIN: Final[int] = 200
_LONGUEUR_MAX_RAISON: Final[int] = 500

#: Raisons posées par le backend lorsqu'il **complète** la liste des manques (voir
#: `ExtractionPhasage._completer_manques`). Texte affiché à l'utilisateur : français, sans
#: renvoi au cahier.
RAISON_DATES_ABSENTES: Final[str] = "Aucune date n'est indiquée pour cette phase dans le document."
RAISON_REPARTITION_ABSENTE: Final[str] = (
    "Le document n'indique pas quels intervenants travaillent sur cette phase."
)
RAISON_JEH_INTERVENANT_ABSENT: Final[str] = (
    "Le document n'indique pas le nombre de JEH de cet intervenant sur cette phase."
)


def _sans_docstring(schema: dict[str, Any], _modele: type[BaseModel]) -> None:
    """Retire du schéma JSON la description héritée de la docstring de la classe.

    Ce schéma **part chez le fournisseur** : il est l'argument de la sortie structurée. Les
    docstrings de ce module s'adressent aux développeurs — elles citent des codes d'exigence,
    des sections du cahier et des traitements qui se passent en aval (rapprochement HubSpot,
    aperçu). Deux raisons de ne pas les transmettre : le modèle recopie volontiers le
    vocabulaire qu'on lui donne, et les raisons qu'il rédige sont **affichées à l'utilisateur**
    (même règle que `integrations/ia/prompt.py`) ; et ces explications de backend n'aident en
    rien une lecture de PDF, quand elles ne l'égarent pas.

    Ce qui est destiné au modèle passe par `Field(description=…)`, champ par champ, et reste
    en place : seule la description **du bloc** disparaît.
    """
    schema.pop("description", None)


class _Bloc(BaseModel):
    """Base commune : clés inconnues rejetées, espaces parasites retirés.

    `extra="forbid"` n'est pas une coquetterie : c'est lui qui interdit à un fournisseur — ou
    à un résultat précédent réinjecté — de faire passer un champ que personne n'a demandé,
    identifiant de contact compris (NFR-05).
    """

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra=_sans_docstring,
    )


class Manque(_Bloc):
    """Un champ attendu que le document ne dit pas (PHA-02).

    `champ` est le **chemin pointé dans ce résultat**, index de liste compris et comptés
    depuis zéro : `synthese.objectifs`, `phases[0].date_debut`,
    `phases[1].intervenants[2].nb_jeh`. C'est ce qui permet à l'aperçu (PHA-06) de pointer la
    ligne concernée au lieu d'afficher une liste de phrases.
    """

    champ: str = Field(
        min_length=1,
        max_length=_LONGUEUR_MAX_CHEMIN,
        description=(
            "Chemin du champ concerné dans ce résultat, index comptés depuis zéro : "
            "« synthese.objectifs », « phases[0].date_debut », "
            "« phases[1].intervenants[2].nb_jeh »."
        ),
    )
    raison: str = Field(
        min_length=1,
        max_length=_LONGUEUR_MAX_RAISON,
        description=(
            "En une phrase, ce que le document ne dit pas. Décrire l'absence, "
            "ne jamais proposer de valeur de remplacement."
        ),
    )


class ResultatExtraction(_Bloc):
    """Ce que **tout** résultat d'extraction porte : la liste de ses manques (INT-08).

    Base neutre vis-à-vis du document analysé : c'est elle que borne l'abstraction
    « fournisseur d'IA » (`integrations/ia/base.py`), pour que la sortie d'un fournisseur soit
    toujours « un résultat conforme au schéma **et** la liste des manques ».

    `manques` est **obligatoire** et non défaillant : un fournisseur qui omettrait la clé
    plutôt que d'envoyer une liste vide n'aurait pas répondu à la question posée.
    """

    manques: list[Manque]


class SyntheseExtraite(_Bloc):
    """Synthèse de l'étude — pendant du bloc `synthese` du JSON d'étude."""

    description: str | None = Field(
        max_length=_LONGUEUR_MAX_TEXTE,
        description="Description courte de l'étude, telle que le document la présente.",
    )
    objectifs: str | None = Field(
        max_length=_LONGUEUR_MAX_TEXTE,
        description="Objectifs de l'étude énoncés par le document.",
    )
    limites: str | None = Field(
        max_length=_LONGUEUR_MAX_TEXTE,
        description="Limites et exclusions du périmètre énoncées par le document.",
    )


class IntervenantPhaseExtrait(_Bloc):
    """Intervenant cité par une phase, **désigné par son nom** (PHA-02, PHA-04).

    Pas d'identifiant de contact : l'IA lit un PDF (NFR-05). Le rapprochement par prénom et
    nom avec les contacts « Intervenant.e » de la transaction est bloquant et relève de
    PHA-04 — un nom sans contact, ou correspondant à plusieurs contacts, y devient un écart.

    `nom` est obligatoire : une ligne sans nom ne se rapproche de rien et n'est donc pas un
    intervenant, c'est un manque. `prenom` peut être nul (un phasage qui n'écrit qu'un nom de
    famille) ; l'ambiguïté se règle en aval, pas en devinant ici.
    """

    prenom: str | None = Field(
        max_length=_LONGUEUR_MAX_COURTE,
        description=(
            "Prénom tel qu'il est écrit dans le document ; nul si le document ne donne "
            "que le nom de famille ou si la coupure prénom / nom est ambiguë."
        ),
    )
    nom: str = Field(
        min_length=1,
        max_length=_LONGUEUR_MAX_COURTE,
        description="Nom de famille tel qu'il est écrit dans le document.",
    )
    #: JEH de cet intervenant **sur cette phase**. `None` = non indiqué → manque (PHA-02) ;
    #: surtout pas le total de la phase divisé par le nombre d'intervenants.
    nb_jeh: int | None = Field(
        ge=0,
        description=(
            "Nombre de JEH de cette personne sur cette phase, uniquement s'il est écrit. "
            "Nul sinon : ne jamais répartir le total de la phase entre ses intervenants."
        ),
    )


class PhaseExtraite(_Bloc):
    """Une phase du phasage technique — pendant d'une `Phase` du JSON d'étude.

    `prix_phase` n'existe pas ici : c'est un champ **calculé** du JSON d'étude (MET-06), que
    le fournisseur n'a ni à lire ni à produire.
    """

    numero: int = Field(ge=1, description="Numéro de la phase dans le document, à partir de 1.")
    titre: str = Field(
        min_length=1,
        max_length=_LONGUEUR_MAX_COURTE,
        description="Titre de la phase tel qu'il est écrit dans le document.",
    )
    description: str | None = Field(
        max_length=_LONGUEUR_MAX_TEXTE,
        description="Ce que le document décrit du contenu de la phase.",
    )
    #: Nombre de JEH de la phase, tous intervenants confondus.
    nb_jeh: int | None = Field(
        ge=0,
        description=(
            "Nombre de JEH de la phase, tous intervenants confondus, uniquement s'il est "
            "écrit. Ne jamais le déduire d'un total d'étude ni d'une somme d'autres phases."
        ),
    )
    #: Prix unitaire du JEH, en euros.
    prix_jeh: float | None = Field(
        ge=0,
        description=(
            "Prix unitaire du JEH en euros, uniquement s'il est écrit. "
            "Ne jamais le calculer à partir d'un prix total."
        ),
    )
    date_debut: DateISO | None = Field(
        description="Date de début au format AAAA-MM-JJ, uniquement si le document la donne."
    )
    date_fin: DateISO | None = Field(
        description="Date de fin au format AAAA-MM-JJ, uniquement si le document la donne."
    )
    #: Répartition des JEH de la phase. Liste vide = répartition non indiquée → manque.
    intervenants: list[IntervenantPhaseExtrait] = Field(
        description=(
            "Personnes que le document affecte à cette phase. Liste vide si le document "
            "n'indique aucune répartition : dans ce cas, déclarer un manque."
        )
    )

    @model_validator(mode="after")
    def _coherence(self) -> PhaseExtraite:
        """Même invariant de dates que le JSON d'étude : refuser ici, pas à l'application."""
        if self.date_debut and self.date_fin and self.date_fin < self.date_debut:
            raise ValueError("la date de fin de phase précède sa date de début")
        return self


class LivrableExtrait(_Bloc):
    """Livrable fourni au client — mêmes champs que le JSON d'étude (§5.4.1)."""

    nom: str = Field(
        min_length=1,
        max_length=_LONGUEUR_MAX_COURTE,
        description="Nom du livrable tel qu'il est écrit dans le document.",
    )
    fonctionnalites: str | None = Field(
        max_length=_LONGUEUR_MAX_TEXTE, description="Fonctionnalités décrites par le document."
    )
    utilisation: str | None = Field(
        max_length=_LONGUEUR_MAX_TEXTE, description="Usage prévu, décrit par le document."
    )
    ressources: str | None = Field(
        max_length=_LONGUEUR_MAX_TEXTE,
        description="Ressources nécessaires, si le document les cite.",
    )
    format: str | None = Field(
        max_length=_LONGUEUR_MAX_COURTE,
        description="Format de livraison, si le document le précise.",
    )


class ElementClientExtrait(LivrableExtrait):
    """Élément à fournir **par le client** — même forme, sémantique opposée.

    Type distinct plutôt qu'un alias, comme dans le JSON d'étude : le schéma envoyé au
    fournisseur doit nommer les deux listes séparément pour que le modèle ne confonde pas ce
    qu'ETIC produit avec ce qu'il attend du client.
    """


def _manques_en_dernier(schema: dict[str, Any], modele: type[BaseModel]) -> None:
    """Retire la docstring (`_sans_docstring`) et place `manques` en **dernière** propriété.

    Pydantic met les champs hérités en tête, et la sortie structurée suit l'ordre des
    `properties` : sans ce hook, le modèle écrirait la liste des manques — chemins indexés
    `phases[i]` compris — avant la synthèse et les phases, c'est-à-dire avant d'avoir écrit ce
    qui est présent. Il les énumère ici une fois la fiche écrite. Seul l'ordre change : ni
    champ, ni contrainte, ni validation.
    """
    _sans_docstring(schema, modele)
    proprietes = schema.get("properties", {})
    if "manques" in proprietes:
        proprietes["manques"] = proprietes.pop("manques")
    requis = schema.get("required", [])
    if "manques" in requis:
        requis.remove("manques")
        requis.append("manques")


class ExtractionPhasage(ResultatExtraction):
    """Résultat complet d'une analyse de phasage technique (PHA-02).

    Tous les blocs sont obligatoires : une analyse répond sur la synthèse, les phases, les
    livrables et les éléments à fournir par le client — quitte à répondre « liste vide » et à
    dire pourquoi dans `manques`, que le schéma place en dernier (`_manques_en_dernier`).
    """

    model_config = ConfigDict(json_schema_extra=_manques_en_dernier)

    synthese: SyntheseExtraite
    phases: list[PhaseExtraite]
    livrables: list[LivrableExtrait]
    elements_client: list[ElementClientExtrait]

    @model_validator(mode="after")
    def _completer_manques(self) -> ExtractionPhasage:
        """Filet de sécurité : un trou **sans manque** déclaré en reçoit un (PHA-02).

        Le comportement attendu est obtenu du modèle par le prompt système. Ce filet ne
        l'invente pas : il ne fabrique **aucune valeur**, il complète la seule liste des
        manques pour les deux trous que PHA-02 nomme explicitement — dates de phase et
        répartition des JEH. Un champ nul silencieux passerait sinon pour une information
        connue à l'aperçu (PHA-06), ce qui est exactement le risque que cette exigence écarte.

        Ne rejette rien : un manque oublié par le fournisseur ne doit pas faire échouer une
        analyse par ailleurs exploitable. L'ordre est celui des phases, donc stable d'un appel
        à l'autre.
        """
        declares = {manque.champ for manque in self.manques}
        ajouts: list[Manque] = []

        def ajouter(champ: str, raison: str) -> None:
            if champ not in declares:
                declares.add(champ)
                ajouts.append(Manque(champ=champ, raison=raison))

        for rang, phase in enumerate(self.phases):
            chemin = f"phases[{rang}]"
            if (
                phase.date_debut is None
                and phase.date_fin is None
                and not _declare(declares, f"{chemin}.date_")
            ):
                ajouter(f"{chemin}.date_debut", RAISON_DATES_ABSENTES)
            if not phase.intervenants:
                ajouter(f"{chemin}.intervenants", RAISON_REPARTITION_ABSENTE)
            for place, intervenant in enumerate(phase.intervenants):
                if intervenant.nb_jeh is None:
                    ajouter(f"{chemin}.intervenants[{place}].nb_jeh", RAISON_JEH_INTERVENANT_ABSENT)

        self.manques = [*self.manques, *ajouts]
        return self


def _declare(champs: set[str], prefixe: str) -> bool:
    """Vrai si un manque porte déjà sur l'un des champs de ce préfixe.

    Le dédoublonnage par chemin exact ne suffit pas pour les dates : un fournisseur qui
    déclare `phases[0].date_fin` a déjà signalé le trou, et ajouter `phases[0].date_debut`
    afficherait deux manques là où il n'y en a qu'un.
    """
    return any(champ.startswith(prefixe) for champ in champs)
