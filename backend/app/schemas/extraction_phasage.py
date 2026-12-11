"""Résultat d'extraction du phasage technique — schéma imposé à l'IA (PHA-02, cahier §5.6).

Ce module est le **contrat de sortie** du fournisseur d'IA (INT-08) : ce que l'analyse d'un
phasage technique a le droit de rendre, et rien d'autre. Il n'est **pas** le JSON d'étude
(`schemas/etude_json/`) : il en est la matière première. L'application d'une analyse
confirmée (PHA-06) recopie ces blocs dans le JSON, complétés depuis la transaction — prix du
JEH, intervenants et répartition de leurs JEH (PHA-04).

Trois principes, tous issus de PHA-02 :

- **Rien n'est inféré.** Chaque champ attendu est soit extrait du document, soit **déclaré
  manquant** dans `manques` (champ concerné et raison). Les feuilles extractibles sont donc
  *obligatoires et nullables* (`str | None` sans valeur par défaut) : le fournisseur doit
  émettre un `null` explicite, il ne peut pas se taire en omettant la clé. Des semaines ne
  sont jamais converties en dates. Seule exception de forme, les textes libres facultatifs
  (`TexteFacultatif`) : le fournisseur les voit comme de simples chaînes et écrit une chaîne
  vide pour « absent », que la validation ramène à `None`.
- **Le schéma est vérifié deux fois.** La sortie structurée du fournisseur garantit la
  *forme* (types, clés, énumérations) ; elle ne garantit **pas** les contraintes fines — le
  SDK Anthropic déplace `ge`, `min_length` et consorts dans la `description` du schéma JSON
  envoyé, où elles ne sont qu'une prière adressée au modèle. C'est la validation Pydantic de
  ce module qui les fait respecter, et elle ne fait pas confiance à la première : un
  `nb_jeh` négatif, un numéro de phase nul ou une date de fin antérieure à la date de début
  font rejeter le résultat (analyse `echouee`, relançable — PHA-03).
- **Aucune donnée personnelle n'entre ici (NFR-05, INT-09).** Le résultat ne nomme
  personne : ni nom lu dans le PDF, ni identifiant de contact HubSpot. Les intervenants sont
  ceux de la transaction, désignés en aval par le backend (PHA-04). `extra="forbid"` rend
  cette minimisation exécutable dans les deux sens : ce schéma sert aussi à retyper le
  **résultat précédent** renvoyé au fournisseur (PHA-05), qui ne peut donc pas se charger en
  route d'un nom ou d'un identifiant de contact.

Les noms de champs sont **ceux du JSON d'étude** (`nb_jeh`, `prix_jeh`, `date_debut`,
`titre`, `fonctionnalites`…) partout où le contenu est le même : l'application de PHA-06 est
alors une recopie lisible, et non une table de correspondance à maintenir.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Final, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    WithJsonSchema,
    model_validator,
)

from app.core.nombres import est_un_nombre
from app.schemas.etude_json import DateISO

# Longueur maximale d'un texte libre extrait : celle du JSON d'étude, qui devra l'accepter à
# l'application (PHA-06). Plus permissif ici ne ferait que déplacer le refus.
from app.schemas.etude_json.v7 import (
    LONGUEUR_MAX_COURTE,
    LONGUEUR_MAX_TEXTE,
    TypeClient,
    normaliser_offerte,
    pourcentage_acompte_admis,
)


def vide_en_none(valeur: Any) -> Any:
    """Une chaîne vide ou blanche est un texte absent : `None`, comme un `null` explicite."""
    if isinstance(valeur, str) and not valeur.strip():
        return None
    return valeur


# Texte libre que le document peut ne pas donner : `None` en Python, chaîne côté IA.
#
# La sortie structurée du fournisseur borne le nombre de champs à type union (« texte ou
# null ») d'une requête ; au-delà, l'API refuse le schéma entier (`400`). Les textes libres
# sont les plus nombreux et les plus faciles à décrire autrement : le schéma envoyé les déclare
# simples chaînes, la chaîne vide vaut absence, et la validation la ramène à `None`. Le modèle
# Python, le JSON d'étude et les résultats conservés ne changent pas.
TexteFacultatif = Annotated[
    Annotated[str, Field(max_length=LONGUEUR_MAX_TEXTE)] | None,
    BeforeValidator(vide_en_none),
    WithJsonSchema({"type": "string", "maxLength": LONGUEUR_MAX_TEXTE}),
]
TexteCourtFacultatif = Annotated[
    Annotated[str, Field(max_length=LONGUEUR_MAX_COURTE)] | None,
    BeforeValidator(vide_en_none),
    WithJsonSchema({"type": "string", "maxLength": LONGUEUR_MAX_COURTE}),
]


#: Durée la plus longue qu'une analyse retient, en mois (cent ans) : au-delà, ce n'est plus une
#: durée de convention ni de garantie, mais une lecture fautive — et une date qui en serait
#: calculée sortirait du calendrier.
DUREE_MAX_MOIS: Final[int] = 1_200


def _hors_bornes_en_none(valeur: Any) -> Any:
    """0 dit au fournisseur « pas de durée écrite » : comme toute valeur négative, ou au-delà de
    `DUREE_MAX_MOIS`, il se lit absent — HubSpot garde la sienne —, plutôt que de faire rejeter
    l'analyse. Un booléen n'est pas un nombre : il reste refusé."""
    if est_un_nombre(valeur) and not 0 < valeur <= DUREE_MAX_MOIS:
        return None
    return valeur


# Durée en mois que le document peut ne pas écrire : un entier d'un à `DUREE_MAX_MOIS` mois, ou
# `None`. Entier simple côté IA, 0 valant absence, comme un `TexteFacultatif` : une union de moins
# sous la borne de la sortie structurée.
MoisFacultatif = Annotated[
    Annotated[int, Field(ge=1, le=DUREE_MAX_MOIS)] | None,
    BeforeValidator(_hors_bornes_en_none),
    WithJsonSchema({"type": "integer"}),
]


def _texte_absent_vide(description: str) -> Any:
    """Le `Field` d'un `TexteFacultatif` : le fournisseur ne peut plus écrire `null`, sa
    description lui dit comment dire « absent »."""
    return Field(description=f"{description} Chaîne vide si le document ne le dit pas.")


#: Forme d'un texte qui énumère (fonctionnalités, objectifs, limites, actions d'une phase) : un
#: élément par ligne, que la zone à puces d'un template rend en une puce chacun. Dite au modèle
#: dans la description du champ, toujours envoyée, et non dans le seul prompt système, qu'un
#: administrateur peut remplacer.
_UN_PAR_LIGNE: Final[str] = (
    "Un élément par ligne, séparé du suivant par un saut de ligne, sans puce ni point-virgule."
)


#: Chemin d'un manque et sa raison : assez long pour être lisible, assez court pour qu'une
#: réponse verbeuse ne remplisse pas la base.
_LONGUEUR_MAX_CHEMIN: Final[int] = 200
_LONGUEUR_MAX_RAISON: Final[int] = 500

#: Raisons posées par le backend lorsqu'il **complète** la liste des manques (voir
#: `ExtractionPhasage._completer_manques`). Texte affiché à l'utilisateur : français, sans
#: renvoi au cahier.
RAISON_PLANIFICATION_ABSENTE: Final[str] = (
    "Le document n'indique ni les semaines ni les dates de cette phase."
)
RAISON_NUMERO_EN_DOUBLE: Final[str] = (
    "Une autre phase porte déjà ce numéro : renumérotez-la avant d'appliquer l'analyse."
)


def _sans_docstring(schema: dict[str, Any], _modele: type[BaseModel]) -> None:
    """Retire du schéma JSON la description héritée de la docstring de la classe.

    Ce schéma **part chez le fournisseur** : il est l'argument de la sortie structurée. Les
    docstrings de ce module s'adressent aux développeurs — elles citent des codes d'exigence,
    des sections du cahier et des traitements qui se passent en aval (complément depuis
    HubSpot, aperçu). Deux raisons de ne pas les transmettre : le modèle recopie volontiers le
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
    depuis zéro : `synthese.objectifs`, `phases[0].semaine_debut`, `livrables[1].format`.
    C'est ce qui permet à l'aperçu (PHA-06) de pointer la ligne concernée au lieu d'afficher
    une liste de phrases.
    """

    champ: str = Field(
        min_length=1,
        max_length=_LONGUEUR_MAX_CHEMIN,
        description=(
            "Chemin du champ concerné dans ce résultat, index comptés depuis zéro : "
            "« synthese.objectifs », « phases[0].semaine_debut », « livrables[1].format »."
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


#: Éditeur qu'une ligne « À compléter » ouvre pour corriger un manque (PHA-10), selon la liste
#: que son chemin désigne (`core/libelles.segments`).
#: `autre` : un chemin qu'aucun éditeur ne corrige — sa ligne se lit, sans bouton.
CibleManque = Literal["phase", "livrable", "element_client", "synthese", "autre"]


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

    description: TexteFacultatif = _texte_absent_vide(
        "Description courte de l'étude, telle que le document la présente."
    )
    objectifs: TexteFacultatif = _texte_absent_vide(
        f"Objectifs de l'étude énoncés par le document. {_UN_PAR_LIGNE}"
    )
    limites: TexteFacultatif = _texte_absent_vide(
        f"Limites et exclusions du périmètre de l'étude énoncées par le document. {_UN_PAR_LIGNE}"
    )


class PhaseExtraite(_Bloc):
    """Une phase du phasage technique — pendant d'une `Phase` du JSON d'étude.

    `prix_phase` n'existe pas ici : c'est un champ **calculé** du JSON d'étude (MET-06), que
    le fournisseur n'a ni à lire ni à produire.

    Ni intervenant ni répartition (amendement du 2026-10-05) : un phasage réel ne les écrit
    pas. L'analyse les prend des contacts « Intervenant.e » de la transaction (PHA-04), et
    aucun nom de personne n'est demandé au document (NFR-05).
    """

    numero: int = Field(ge=1, description="Numéro de la phase dans le document, à partir de 1.")
    titre: str = Field(
        min_length=1,
        max_length=LONGUEUR_MAX_COURTE,
        description="Titre de la phase tel qu'il est écrit dans le document.",
    )
    description: TexteFacultatif = _texte_absent_vide(
        f"Ce que le document décrit du contenu de la phase. S'il en énumère les actions : "
        f"{_UN_PAR_LIGNE}"
    )
    #: Nombre de JEH de la phase, tous intervenants confondus.
    nb_jeh: int | None = Field(
        ge=0,
        description=(
            "Nombre de JEH de la phase, tous intervenants confondus, uniquement s'il est "
            "écrit. Ne jamais le déduire d'un total d'étude ni d'une somme d'autres phases."
        ),
    )
    #: Prix unitaire du JEH, en euros — souvent absent : le prix par défaut des paramètres le
    #: remplace (PHA-04, ADM-04), et son absence n'est pas un manque.
    prix_jeh: float | None = Field(
        ge=0,
        description=(
            "Prix unitaire du JEH en euros, uniquement s'il est écrit. "
            "Ne jamais le calculer à partir d'un prix total."
        ),
    )
    #: Semaines comptées depuis le début de l'étude, telles qu'écrites (« Start_week »,
    #: « Last_week », « semaines 2 à 4 ») : c'est la planification d'un phasage réel.
    semaine_debut: int | None = Field(
        ge=1,
        description=(
            "Numéro de la semaine où la phase commence, compté depuis le début de l'étude, "
            "uniquement s'il est écrit. Ne jamais le convertir en date."
        ),
    )
    semaine_fin: int | None = Field(
        ge=1,
        description=(
            "Numéro de la semaine où la phase se termine, compté depuis le début de l'étude, "
            "uniquement s'il est écrit. Ne jamais le convertir en date."
        ),
    )
    date_debut: DateISO | None = Field(
        description="Date de début au format AAAA-MM-JJ, uniquement si le document la donne."
    )
    date_fin: DateISO | None = Field(
        description="Date de fin au format AAAA-MM-JJ, uniquement si le document la donne."
    )
    #: Offerte, optionnelle (GEN-16) : par exception aux feuilles « obligatoires et
    #: nullables », ces champs ont une **valeur par défaut**. Les résultats conservés avant leur
    #: ajout ne les portent pas, et `analyse_phasage.resultat_valide` les écarterait sans bruit.
    #: Une phase que le document ne dit ni offerte ni optionnelle est facturée : ce n'est pas un
    #: manque, et `False` dit exactement cela.
    offerte: bool = Field(
        default=False,
        description=(
            "Vrai seulement si le document dit la phase offerte, ou gratuite : elle compte "
            "alors 0 JEH."
        ),
    )
    optionnelle: bool = Field(
        default=False,
        description=(
            "Vrai seulement si le document présente la phase comme une option, proposée en "
            "plus de la prestation de base."
        ),
    )

    @property
    def en_semaines(self) -> bool:
        """Vrai si le document donne les deux semaines de la phase — seule paire recopiée."""
        return self.semaine_debut is not None and self.semaine_fin is not None

    @property
    def planifiee(self) -> bool:
        """Vrai si le document situe la phase dans le temps : ses deux semaines, ou une date."""
        return self.en_semaines or self.date_debut is not None or self.date_fin is not None

    @model_validator(mode="before")
    @classmethod
    def _offerte(cls, donnees: Any) -> Any:
        """Offerte et 0 JEH vont ensemble, comme dans le JSON d'étude : une phase offerte n'a
        pas de JEH à chercher."""
        return normaliser_offerte(donnees)

    @model_validator(mode="after")
    def _coherence(self) -> PhaseExtraite:
        """Mêmes invariants que le JSON d'étude : refuser ici, pas à l'application. Une
        optionnelle à 0 JEH n'est pas refusée : c'est un manque (`phasage_resultat`)."""
        if self.offerte and self.optionnelle:
            raise ValueError("une phase ne peut pas être à la fois offerte et optionnelle")
        if self.date_debut and self.date_fin and self.date_fin < self.date_debut:
            raise ValueError("la date de fin de phase précède sa date de début")
        if self.semaine_debut and self.semaine_fin and self.semaine_fin < self.semaine_debut:
            raise ValueError("la semaine de fin de phase précède sa semaine de début")
        return self


class _ElementExtrait(_Bloc):
    """Champs texte communs à un livrable et à un élément à fournir par le client (§5.4.1)."""

    nom: str = Field(
        min_length=1,
        max_length=LONGUEUR_MAX_COURTE,
        description="Nom tel qu'il est écrit dans le document.",
    )
    fonctionnalites: TexteFacultatif = _texte_absent_vide(
        f"Fonctionnalités décrites par le document. {_UN_PAR_LIGNE}"
    )
    utilisation: TexteFacultatif = _texte_absent_vide("Usage prévu, décrit par le document.")
    ressources: TexteFacultatif = _texte_absent_vide(
        "Ressources nécessaires, si le document les cite."
    )
    format: TexteCourtFacultatif = _texte_absent_vide(
        "Format de livraison, si le document le précise."
    )


class LivrableExtrait(_ElementExtrait):
    """Livrable fourni au client — mêmes champs que le JSON d'étude (§5.4.1).

    `phase` (GEN-16) a une valeur par défaut, comme l'offerte d'une phase : un résultat
    conservé avant son ajout reste lisible. Un livrable sans phase n'est pas un manque déclaré
    par le fournisseur mais un manque bloquant calculé (`phasage_resultat.manques_bloquants`) :
    l'analyse ne s'applique pas tant qu'il n'est pas rattaché.

    `limites` a une valeur par défaut pour la même raison ; absentes du document, elles ne sont
    jamais un manque (`_CHEMIN_LIMITES_LIVRABLE`) : la plupart des livrables n'en ont pas.
    """

    limites: TexteFacultatif = Field(
        default=None,
        description=(
            "Ce que le document dit que la junior-entreprise n'assurera pas pour ce livrable "
            "(« n'assurera pas : … »), uniquement s'il l'écrit pour ce livrable ; ni les limites "
            f"de l'étude, ni une déduction. {_UN_PAR_LIGNE} Chaîne vide sinon, sans la déclarer "
            "manquante."
        ),
    )
    phase: int | None = Field(
        default=None,
        ge=1,
        description=(
            "Numéro de la phase qui produit ce livrable, uniquement si le document le dit ou "
            "le montre (livrable cité dans une phase, ou rendu à sa fin)."
        ),
    )


class ElementClientExtrait(_ElementExtrait):
    """Élément à fournir **par le client** — mêmes champs texte, sémantique opposée, sans
    identifiant, et les phases pendant lesquelles il est nécessaire.

    Type distinct plutôt qu'un alias, comme dans le JSON d'étude : le schéma envoyé au
    fournisseur doit nommer les deux listes séparément pour que le modèle ne confonde pas ce
    qu'ETIC produit avec ce qu'il attend du client.

    `phases` (GEN-16, 2026-10-20) a une valeur par défaut, comme la phase d'un livrable : un
    résultat conservé avant son ajout reste lisible (`resultat_valide`). Vide, ce n'est pas un
    manque déclaré par le fournisseur mais un manque bloquant calculé
    (`phasage_resultat.manques_bloquants`), comme la phase d'un livrable.
    """

    phases: list[Annotated[int, Field(ge=1)]] = Field(
        default_factory=list,
        description=(
            "Numéros des phases pendant lesquelles cet élément est nécessaire, uniquement si "
            "le document les dit ou les montre (élément cité dans une phase, ou attendu à son "
            "début) ; liste vide sinon."
        ),
    )


class AcompteExtrait(_Bloc):
    """Acompte que le document prévoit (GEN-18, PHA-09) — pendant du bloc `acompte` du JSON.

    Le pourcentage tient dans la plage du JSON d'étude (`v6.pourcentage_acompte_admis`), qui
    devra l'accepter à l'application ; absent, l'application garde celui de l'étude, ou prend
    le pourcentage par défaut des paramètres.
    """

    actif: bool = Field(
        description=(
            "Vrai si le document demande un acompte au client, faux s'il dit qu'aucun acompte "
            "n'est demandé."
        )
    )
    pourcentage: float | None = Field(
        description=(
            "Part du montant total demandée en acompte, en pourcentage (40 pour 40 %), "
            "uniquement si elle est écrite."
        )
    )

    @model_validator(mode="after")
    def _plage(self) -> AcompteExtrait:
        if self.pourcentage is not None and not pourcentage_acompte_admis(self.pourcentage):
            raise ValueError("le pourcentage d'acompte doit aller de 1 % à 99 %, au centième")
        return self


class DatesExtraites(_Bloc):
    """Dates de la transaction que le document écrit (PHA-09) — complètes seulement : une date
    sans jour, sans mois ou sans année n'en est pas une (PHA-02)."""

    signature: DateISO | None = Field(
        description=(
            "Date de signature du document, au format AAAA-MM-JJ, uniquement si le jour, le "
            "mois et l'année sont écrits."
        )
    )
    fin_etude: DateISO | None = Field(
        description=(
            "Date de fin de l'étude, au format AAAA-MM-JJ, uniquement si le jour, le mois et "
            "l'année sont écrits."
        )
    )

    @model_validator(mode="after")
    def _coherence(self) -> DatesExtraites:
        if self.signature and self.fin_etude and self.fin_etude < self.signature:
            raise ValueError("la date de fin d'étude précède la date de signature")
        return self


class FicheEtude(_Bloc):
    """Ce que l'étude sait déjà (PHA-09) : les blocs du JSON que l'analyse écrit, transmis à
    l'IA avec le document — synthèse, phases sans leurs intervenants, livrables, éléments à
    fournir par le client, acompte, type de client.

    Mêmes blocs, mêmes champs que le résultat d'extraction : le fournisseur reprend ce que le
    document ne dit pas sans table de correspondance. `extra="forbid"` tient la minimisation
    (NFR-05) : ni intervenant, ni identifiant de contact ou de transaction, ni identifiant de
    livrable n'y entre.
    """

    synthese: SyntheseExtraite
    phases: list[PhaseExtraite]
    livrables: list[LivrableExtrait]
    elements_client: list[ElementClientExtrait]
    acompte: AcompteExtrait | None
    type_client: TypeClient | None

    @property
    def vide(self) -> bool:
        """Vrai si l'étude ne sait encore rien de ce que l'analyse écrit : sans fiche, l'analyse
        procède comme sur un premier phasage (PHA-02)."""
        return (
            not (self.phases or self.livrables or self.elements_client)
            and not any(self.synthese.model_dump().values())
            and self.acompte is None
            and self.type_client is None
        )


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
    dire pourquoi dans `manques`, que le schéma place en dernier (`_manques_en_dernier`) ; une
    liste de livrables ou d'éléments client vide, elle, n'est pas un manque
    (`_CHEMIN_LISTE_FACULTATIVE`).
    """

    model_config = ConfigDict(json_schema_extra=_manques_en_dernier)

    synthese: SyntheseExtraite
    phases: list[PhaseExtraite]
    livrables: list[LivrableExtrait]
    elements_client: list[ElementClientExtrait]
    #: Ce qu'une PC, une CE ou un BC écrivent en plus du phasage (PHA-09). Par exception aux
    #: feuilles « obligatoires et nullables », facultatifs **avec valeur par défaut** : un
    #: résultat conservé avant leur ajout reste lisible. Absents du document, ils ne sont jamais
    #: un manque (`_CHEMIN_JAMAIS_MANQUANT`) : l'application garde alors ce que l'étude porte.
    acompte: AcompteExtrait | None = Field(
        default=None,
        description=(
            "Acompte demandé au client, uniquement si le document en parle ; nul sinon, sans "
            "le déclarer manquant."
        ),
    )
    type_client: TypeClient | None = Field(
        default=None,
        description=(
            "« particulier » ou « entreprise », uniquement si le document dit clairement qui "
            "est le client ; nul sinon, sans le déclarer manquant."
        ),
    )
    dates: DatesExtraites | None = Field(
        default=None,
        description=(
            "Date de signature et date de fin de l'étude, uniquement si le document en écrit "
            "une ; nul sinon, sans le déclarer manquant."
        ),
    )
    montant_total_imprime: float | None = Field(
        default=None,
        ge=0,
        description=(
            "Montant total de l'étude hors taxes, frais compris, en euros, tel que le document "
            "l'imprime ; nul s'il n'en imprime pas, sans le déclarer manquant. Ne jamais le "
            "calculer."
        ),
    )
    #: Écrite dans HubSpot à l'application, comme les dates (`garantie`, PHA-09).
    garantie_mois: MoisFacultatif = Field(
        default=None,
        description=(
            "Durée de la garantie accordée au client, en mois, uniquement si le document "
            "l'écrit ; 0 sinon, sans la déclarer manquante. Une durée écrite en années ne se "
            "convertit que si elle compte des années entières (« un an » : 12) ; aucune autre "
            "conversion."
        ),
    )

    @model_validator(mode="after")
    def _completer_manques(self) -> ExtractionPhasage:
        """Filet de sécurité : la liste des manques dit exactement ce qui manque (PHA-02).

        Le comportement attendu est obtenu du modèle par le prompt système ; ce filet ne
        fabrique **aucune valeur**, il ne touche qu'à la liste des manques, dans les deux sens :

        - il **retire** ceux qui ne sont pas des manques du document : le prix du JEH et les
          intervenants, que l'analyse complète depuis la transaction (PHA-04), les dates ou
          les semaines d'une phase déjà située dans le temps, et l'absence de livrable ou
          d'élément à fournir par le client. Le
          fournisseur les déclare volontiers ; les garder ferait dire à l'écran, au journal et
          au résultat renvoyé lors d'un « compléter » qu'il manque ce qui ne manque pas ;
        - il **ajoute** le trou que PHA-02 nomme explicitement — une phase ni datée ni située
          en semaines. Un champ nul silencieux passerait sinon pour une information connue à
          l'aperçu (PHA-06), ce qui est exactement le risque que cette exigence écarte.

        Ne rejette rien : un manque oublié par le fournisseur ne doit pas faire échouer une
        analyse par ailleurs exploitable. L'ordre est celui des phases, donc stable d'un appel
        à l'autre.

        Deux phases du même numéro ne sont pas refusées ici — une réponse facturée serait
        perdue, et un résultat déjà stocké relu en échec —, mais **déclarées** sur la seconde :
        le JSON d'étude, qui rattache les livrables par ce numéro (GEN-16), les refuserait à
        l'application.
        """
        self.manques = [m for m in self.manques if not self._complete_ailleurs(m.champ)]
        declares = {manque.champ for manque in self.manques}
        ajouts: list[Manque] = []

        def ajouter(champ: str, raison: str) -> None:
            if champ not in declares:
                declares.add(champ)
                ajouts.append(Manque(champ=champ, raison=raison))

        numeros_vus: set[int] = set()
        for rang, phase in enumerate(self.phases):
            chemin = f"phases[{rang}]"
            if not phase.planifiee and not _declare(declares, chemin, CHAMPS_PLANIFICATION):
                ajouter(f"{chemin}.semaine_debut", RAISON_PLANIFICATION_ABSENTE)
            if phase.numero in numeros_vus:
                ajouter(f"{chemin}.numero", RAISON_NUMERO_EN_DOUBLE)
            numeros_vus.add(phase.numero)

        self.manques = [*self.manques, *ajouts]
        return self

    def _complete_ailleurs(self, champ: str) -> bool:
        """Vrai si ce chemin porte sur ce que l'analyse complète elle-même, sur ce qui n'est
        jamais un manque (offerte, optionnelle, phases d'un livrable ou d'un élément client :
        GEN-16 ; limites d'un livrable ; livrables ou éléments client d'un phasage qui n'en
        prévoit aucun), ou sur la planification d'une phase qui en a déjà une."""
        if any(
            motif.match(champ)
            for motif in (_CHEMIN_RATTACHEMENT, _CHEMIN_LIMITES_LIVRABLE, _CHEMIN_JAMAIS_MANQUANT)
        ):
            return True
        listes = {"livrables": self.livrables, "elements_client": self.elements_client}
        if (liste := _CHEMIN_LISTE_FACULTATIVE.match(champ)) and not listes[liste[1]]:
            return True
        trouve = _CHEMIN_PHASE.match(champ)
        if trouve is None:
            return False
        rang, nom = int(trouve[1]), trouve[2]
        if nom in CHAMPS_COMPLETES:
            return True
        return (
            nom in CHAMPS_PLANIFICATION and rang < len(self.phases) and self.phases[rang].planifiee
        )


#: Champs d'une phase dont l'absence du document n'est pas un manque : ce que l'analyse complète
#: (PHA-04) — prix du JEH par défaut, intervenants de la transaction —, et les marques offerte
#: et optionnelle — une phase qui n'en porte aucune est une phase facturée ordinaire (GEN-16).
CHAMPS_COMPLETES: Final[tuple[str, ...]] = ("prix_jeh", "intervenants", "offerte", "optionnelle")

#: Chemin d'un champ de phase dans un manque : `phases[2].prix_jeh`, `phases[0].intervenants[1]`.
_CHEMIN_PHASE: Final[re.Pattern[str]] = re.compile(r"^phases\[(\d+)\]\.(\w+)")

#: Phase de rattachement d'un livrable (`livrables[1].phase`) ou phases d'un élément à fournir
#: par le client (`elements_client[0].phases`) : jamais un manque — un rattachement absent est
#: une incohérence du JSON, signalée après application (GEN-16).
_CHEMIN_RATTACHEMENT: Final[re.Pattern[str]] = re.compile(
    r"^(livrables\[\d+\]\.phase|elements_client\[\d+\]\.phases(\[\d+\])?)$"
)

#: Limites propres à un livrable (`livrables[0].limites`) : jamais un manque — la plupart des
#: livrables n'en ont pas, et celles de l'étude sont dans la synthèse.
_CHEMIN_LIMITES_LIVRABLE: Final[re.Pattern[str]] = re.compile(r"^livrables\[\d+\]\.limites$")

#: Acompte, type de client, dates, montant imprimé et garantie (PHA-09), ou l'un de leurs champs :
#: jamais un manque — absents du document, l'étude garde ce qu'elle porte.
_CHEMIN_JAMAIS_MANQUANT: Final[re.Pattern[str]] = re.compile(
    r"^(acompte|type_client|dates|montant_total_imprime|garantie_mois)(?:$|[.\[])"
)

#: Liste des livrables ou des éléments à fournir par le client, ou l'un de leurs champs
#: (`livrables`, `elements_client[0].nom`) : sur un phasage qui n'en prévoit aucun, jamais un
#: manque — une mission sans livrable client est courante (décision du 2026-10-22), et beaucoup
#: se font sans rien recevoir du client. Le groupe nomme la liste.
_CHEMIN_LISTE_FACULTATIVE: Final[re.Pattern[str]] = re.compile(
    r"^(livrables|elements_client)(?:$|[.\[])"
)


#: Champs qui situent une phase dans le temps : un manque sur l'un vaut pour tous.
CHAMPS_PLANIFICATION: Final[tuple[str, ...]] = (
    "semaine_debut",
    "semaine_fin",
    "date_debut",
    "date_fin",
)


def _declare(champs: set[str], chemin: str, noms: tuple[str, ...]) -> bool:
    """Vrai si un manque porte déjà sur l'un de ces champs de la phase.

    Le dédoublonnage par chemin exact ne suffit pas : un fournisseur qui déclare
    `phases[0].date_fin` a déjà signalé que la phase n'est pas située dans le temps, et
    ajouter `phases[0].semaine_debut` afficherait deux manques là où il n'y en a qu'un.
    """
    return any(f"{chemin}.{nom}" in champs for nom in noms)
