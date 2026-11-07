"""Import des balises de référence — celles des templates d'ETIC (ADM-03, §15.15).

Le référentiel des balises ne se sème pas (`services/balises.py`) : la liste des balises
qu'emploient les templates d'ETIC est versionnée dans `seeds/balises_reference.json` et s'importe
**à la demande**, par `scripts/importer_balises.py`, lancé dans le conteneur de l'API.

L'import **complète**, il n'écrase jamais :

- chaque entrée est normalisée une fois, au chargement (`charger_liste`, `balises.normaliser`
  de l'admin) : c'est cette forme, celle de la base, que l'import compare et crée ;
- une balise absente est créée, par la vérification de l'admin sur le portail
  (`balises.verifier_sur_le_portail`) et son insertion (`balises.ajouter`) ;
- une balise déjà présente n'est jamais modifiée : une source ou un format qui diffère de la
  liste est un **écart**, un titre ou une description qui diffère un **libellé différent**, tous
  signalés et laissés tels quels ;
- un rattachement manquant à un type de la liste est ajouté, après le contrôle de l'admin
  (`types_document.refuser_inemployables`), sur la source **en base** ; rien n'est jamais détaché
  ni supprimé. Une balise que l'admin a retirée d'un type de la liste y est donc remise — et
  signalée à part (`BilanImport.remises`), d'après le journal ;
- un type de la liste absent de la base est signalé ; la balise est créée pour les autres.

Un refus unitaire (propriété absente du portail, balise qu'un type ne remplirait pas) est
rapporté et n'arrête pas l'import ; une entrée que la normalisation refuse (clé mal formée,
source inconnue) arrête le chargement, avant toute écriture. Tout s'écrit dans la transaction
de l'appelant, et se journalise comme l'admin, par l'acteur système (`details.origine =
"import"`, comme le seed) :
une `balise.creation` par balise créée, une `type.modification` (`operation = "balises"`) par
type dont le choix des balises change.

Les propriétés du portail sont vérifiées sur **une** lecture des définitions par objet HubSpot,
pour toute la liste (`balises.definitions_du_portail`), avec un seul client.

Fonction asynchrone (la vérification sur le portail l'est) dont les accès à la base sont
synchrones : elle sert le script, jamais une route de l'API.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from pydantic import Field, TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.integrations.hubspot import HubSpotClient
from app.models import Balise, EvenementAudit, TypeDocument
from app.schemas.balise import BaliseIn
from app.services import audit, balises, resolution_balises, types_document

#: La liste versionnée, dans l'image de l'API (`seeds/` est copié avec le code).
LISTE_REFERENCE: Final[Path] = (
    Path(__file__).resolve().parents[2] / "seeds" / "balises_reference.json"
)

#: `details.origine` des entrées d'audit de l'import, comme `"seed"` pour le seed.
ORIGINE_IMPORT: Final[str] = "import"


class BaliseReference(BaliseIn):
    """Une entrée de la liste : la définition de la balise et les codes des types de référence
    (natures, `core/natures.py`) qui l'emploient."""

    types: list[str] = Field(min_length=1)


def charger_liste(chemin: Path = LISTE_REFERENCE) -> list[BaliseReference]:
    """La liste lue, validée, et chaque entrée normalisée une fois, comme une saisie de l'admin
    (`balises.normaliser` : clé et source sans espace de bord, description vide → `None`) —
    l'import ne compare et ne crée que cette forme, celle de la base.

    Raises:
        ValidationError: la liste est mal formée.
        AppError: une entrée que l'admin refuserait (clé mal formée, source inconnue, format
            inadmis) — la liste versionnée ne doit en porter aucune.
    """
    liste = TypeAdapter(list[BaliseReference]).validate_json(chemin.read_bytes())
    return [
        BaliseReference(**balises.normaliser(entree).model_dump(), types=entree.types)
        for entree in liste
    ]


@dataclass(frozen=True, slots=True)
class Ecart:
    """Un champ d'une balise existante qui diffère de la liste, laissé tel qu'en base."""

    cle: str
    champ: str
    en_base: str | None
    liste: str | None


@dataclass(frozen=True, slots=True)
class Refus:
    """Une création (`type_code` nul) ou un rattachement refusé, et pourquoi."""

    cle: str
    type_code: str | None
    motif: str


@dataclass(slots=True)
class BilanImport:
    """Ce que l'import a fait (ou ferait, en simulation)."""

    creees: list[str] = field(default_factory=list)
    deja_presentes: list[str] = field(default_factory=list)
    #: Par code de type, les clés rattachées pour la première fois.
    rattachements: dict[str, list[str]] = field(default_factory=dict)
    #: Par code de type, les clés rattachées **de nouveau** : l'admin les en avait retirées
    #: (`type.modification` qui les nomme dans `retirees`).
    remises: dict[str, list[str]] = field(default_factory=dict)
    ecarts: list[Ecart] = field(default_factory=list)
    libelles_differents: list[Ecart] = field(default_factory=list)
    refus: list[Refus] = field(default_factory=list)
    #: Par code de type absent de la base, les clés qui s'y seraient rattachées.
    types_absents: dict[str, list[str]] = field(default_factory=dict)

    @property
    def nb_rattachements(self) -> int:
        """Rattachements ajoutés, remises comprises."""
        return sum(len(cles) for cles in (*self.rattachements.values(), *self.remises.values()))

    @property
    def nb_remises(self) -> int:
        return sum(len(cles) for cles in self.remises.values())

    @property
    def ecrit(self) -> bool:
        return bool(self.creees or self.rattachements or self.remises)


def _noter_ecarts(balise: Balise, entree: BaliseReference, bilan: BilanImport) -> None:
    """Écarts de définition (source, format) et de libellé entre la base et la liste."""
    bilan.ecarts.extend(
        Ecart(balise.cle, champ, getattr(balise, champ), getattr(entree, champ))
        for champ in ("source", "format")
        if getattr(balise, champ) != getattr(entree, champ)
    )
    bilan.libelles_differents.extend(
        Ecart(balise.cle, champ, getattr(balise, champ), getattr(entree, champ))
        for champ in ("titre", "description")
        if (getattr(balise, champ) or None) != (getattr(entree, champ) or None)
    )


async def _creer(
    db: Session,
    entree: BaliseReference,
    bilan: BilanImport,
    *,
    hubspot: HubSpotClient,
    definitions: balises.DefinitionsPortail,
) -> Balise | None:
    """La balise créée par les vérifications de l'admin, ou `None` (refus rapporté) — l'entrée
    est déjà normalisée (`charger_liste`)."""
    try:
        await balises.verifier_sur_le_portail(
            entree.source, hubspot=hubspot, definitions=definitions
        )
        balise = balises.ajouter(db, entree)
    except AppError as refus:
        bilan.refus.append(Refus(entree.cle, None, refus.message))
        return None
    bilan.creees.append(balise.cle)
    return balise


def _retirees_par_l_admin(db: Session, types: Iterable[TypeDocument]) -> dict[int, set[str]]:
    """Par type, les clés que le journal dit retirées de son choix de balises
    (`type.modification`, `operation = "balises"`). Le filtre sur `details` se fait ici : un
    opérateur JSON ne serait pas le même en SQLite et en PostgreSQL."""
    par_id = {str(type_document.id): type_document.id for type_document in types}
    retirees: dict[int, set[str]] = {}
    if not par_id:
        return retirees
    for cible_id, details in db.execute(
        select(EvenementAudit.cible_id, EvenementAudit.details).where(
            EvenementAudit.action == audit.ACTION_TYPE_MODIFICATION,
            EvenementAudit.cible_type == audit.CIBLE_TYPE_DOCUMENT,
            EvenementAudit.cible_id.in_(list(par_id)),
        )
    ):
        if not isinstance(details, dict):
            continue
        if details.get("operation") == types_document.OPERATION_BALISES:
            cles = details.get("retirees") or []
            retirees.setdefault(par_id[cible_id], set()).update(str(cle) for cle in cles)
    return retirees


def _journaliser(
    db: Session,
    creees: list[Balise],
    ajoutees: dict[TypeDocument, list[str]],
    *,
    remises: dict[str, list[str]],
) -> None:
    """Comme l'admin, par l'acteur système : une `balise.creation` par balise créée, une
    `type.modification` par type dont le choix des balises change (`retirees` toujours vide :
    l'import ne détache rien ; `remises` : celles que l'admin en avait retirées)."""
    for balise in creees:
        audit.enregistrer_systeme(
            db,
            action=audit.ACTION_BALISE_CREATION,
            cible_type=audit.CIBLE_BALISE,
            cible_id=str(balise.id),
            details={
                "cle": balise.cle,
                "source": balise.source,
                "format": balise.format,
                "origine": ORIGINE_IMPORT,
            },
        )
    for type_document, cles in ajoutees.items():
        audit.enregistrer_systeme(
            db,
            action=audit.ACTION_TYPE_MODIFICATION,
            cible_type=audit.CIBLE_TYPE_DOCUMENT,
            cible_id=str(type_document.id),
            details={
                "operation": types_document.OPERATION_BALISES,
                "code": type_document.code,
                "ajoutees": sorted(cles),
                "retirees": [],
                "remises": sorted(remises.get(type_document.nature, [])),
                "origine": ORIGINE_IMPORT,
            },
        )


async def importer(
    db: Session, liste: list[BaliseReference], *, hubspot: HubSpotClient | None = None
) -> BilanImport:
    """Crée les balises absentes et ajoute les rattachements manquants (voir l'en-tête)."""
    client = hubspot or HubSpotClient()
    bilan = BilanImport()
    codes = sorted({code for entree in liste for code in entree.types})
    types = {
        type_document.nature: type_document
        for type_document in db.execute(
            select(TypeDocument)
            .where(TypeDocument.nature.in_(codes))
            .options(selectinload(TypeDocument.balises), selectinload(TypeDocument.types_parents))
        ).scalars()
    }
    existantes = {
        balise.cle: balise
        for balise in db.execute(
            select(Balise).where(Balise.cle.in_([entree.cle for entree in liste]))
        ).scalars()
    }
    # Une lecture des définitions par objet du portail, pour toutes les balises à créer.
    definitions = await balises.definitions_du_portail(
        (
            designee.objet
            for entree in liste
            if entree.cle not in existantes
            and (designee := resolution_balises.propriete_designee(entree.source)) is not None
        ),
        hubspot=client,
    )
    retirees = _retirees_par_l_admin(db, types.values())

    creees: list[Balise] = []
    ajoutees: dict[TypeDocument, list[str]] = {}
    for entree in liste:
        balise = existantes.get(entree.cle)
        if balise is not None:
            bilan.deja_presentes.append(balise.cle)
            _noter_ecarts(balise, entree, bilan)
        else:
            balise = await _creer(db, entree, bilan, hubspot=client, definitions=definitions)
            if balise is None:
                continue
            creees.append(balise)
        for code in entree.types:
            type_document = types.get(code)
            if type_document is None:
                bilan.types_absents.setdefault(code, []).append(balise.cle)
                continue
            if balise in type_document.balises:
                continue
            try:
                types_document.refuser_inemployables(type_document, [balise])
            except AppError as refus:
                bilan.refus.append(Refus(balise.cle, code, refus.message))
                continue
            type_document.balises.append(balise)
            ajoutees.setdefault(type_document, []).append(balise.cle)
            remise = balise.cle in retirees.get(type_document.id, set())
            (bilan.remises if remise else bilan.rattachements).setdefault(code, []).append(
                balise.cle
            )

    if bilan.ecrit:
        db.flush()
        _journaliser(db, creees, ajoutees, remises=bilan.remises)
    return bilan
