"""Référentiel des balises — ADM-03, décision §15.15 (2026-10-06).

Une balise s'écrit `{{cle}}` dans un template. Elle se **définit une fois** — sa clé, la donnée
qu'elle affiche (sa **source**) et son **format** — puis chaque type de document choisit celles
que ses documents remplissent (`types_document.remplacer_balises`). C'est ce qui évite de
recréer `{{date_signature}}` pour chaque convention, chaque avenant, chaque proposition.

Rien n'est semé : chaque Junior-Entreprise paramètre ses balises, contre son propre portail
HubSpot. Celles des templates d'ETIC s'importent à la demande (`services/import_balises.py`,
`scripts/importer_balises.py`), par les mêmes vérifications. Deux sortes de sources, toutes
deux vérifiées **à l'enregistrement** — trop tard à la génération, où le template est déjà
copié sur le Drive :

- une **donnée préparée** par ETIC Docs — catalogue de `services/resolution_balises.py` : JSON
  d'étude, phasage, annuaire, document d'origine d'un avenant, noms assemblés ;
- une **propriété du portail HubSpot** de la transaction, de son entreprise, d'un contact tenu
  par son rôle (client, signataire, payeur) ou de l'intervenant du document :
  `hubspot.<provenance>.<nom interne>`. L'admin la choisit dans la liste que le portail sert
  (`proprietes_hubspot`) ; un nom que le portail ne connaît pas est refusé. HubSpot injoignable
  à ce moment-là n'empêche pas d'enregistrer : la forme du nom est vérifiée, et une propriété
  absente se signalerait à la génération comme toute donnée manquante (GEN-04).

Toute écriture est journalisée (`balise.creation`, `balise.modification`, `balise.suppression`,
NFR-04). Supprimer une balise la **retire** des types qui l'employaient : l'écran le dit avant
de confirmer, et l'entrée d'audit nomme ces types. C'est refusé tant qu'un de leurs templates
l'écrit, comme son retrait d'un type (`types_document.choisir_balises`).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import libelles
from app.core.asynchrone import ensemble
from app.core.constants import (
    FORMAT_BALISE_DATE,
    FORMAT_BALISE_TEXTE,
    OBJETS_HUBSPOT_PAR_PROVENANCE,
    PROVENANCES_BALISE,
)
from app.core.db import conflit_si_doublon
from app.core.errors import champ_refuse, conflict, not_found
from app.integrations.base import IntegrationError
from app.integrations.docs_slides import DocsSlidesClient
from app.integrations.drive import DriveClient
from app.integrations.hubspot import HubSpotClient
from app.models import Balise, TypeDocument, TypeDocumentBalise
from app.schemas.balise import (
    BaliseIn,
    ProprieteHubSpotOut,
    ProvenanceOut,
    SourceBaliseOut,
    SourcesBalisesOut,
)
from app.services import audit, resolution_balises, types_document

logger = logging.getLogger(__name__)

#: `details.errors[0].type` des refus `422`.
RAISON_CLE_INVALIDE: Final[str] = "cle_invalide"
RAISON_TITRE_INVALIDE: Final[str] = "titre_invalide"
RAISON_CLE_PRISE: Final[str] = "cle_deja_prise"
RAISON_SOURCE_INCONNUE: Final[str] = "source_inconnue"
RAISON_PROPRIETE_INCONNUE: Final[str] = "propriete_inconnue"
RAISON_FORMAT_INCOMPATIBLE: Final[str] = "format_incompatible"
#: `details.raison` du refus de faire désigner l'intervenant à une balise que des types qui n'ont
#: pas l'intervenant pour cible emploient (`409`).
RAISON_EMPLOYEE_HORS_FAMILLE: Final[str] = "balise_employee_hors_famille"
#: Même refus quand la balise passerait au document d'origine d'un avenant alors que des types
#: qui ne sont pas des avenants l'emploient.
RAISON_EMPLOYEE_HORS_AVENANT: Final[str] = "balise_employee_hors_avenant"
#: Même refus quand la balise passerait au livrable désigné (MET-20) alors que des types qui
#: n'ont pas le livrable pour cible l'emploient.
RAISON_EMPLOYEE_HORS_LIVRABLE: Final[str] = "balise_employee_hors_livrable"
#: `details.raison` du refus de supprimer une balise qu'un template d'un type qui l'emploie écrit.
RAISON_ECRITE_DANS_TEMPLATE: Final[str] = "balise_ecrite_dans_template"

#: Une clé telle qu'un template peut l'écrire et que le relevé la retrouve
#: (`resolution_balises.MOTIF_BALISE`) : ni accolade, ni saut de ligne, ni espace en bord.
_MOTIF_CLE: Final[re.Pattern[str]] = re.compile(r"\A[^{}\s](?:[^{}\n]*[^{}\s])?\Z")


# --------------------------------------------------------------------------------------
# Lecture
# --------------------------------------------------------------------------------------


def lister(db: Session) -> Sequence[Balise]:
    """Toutes les balises, triées par clé, avec les types qui les emploient."""
    return (
        db.execute(select(Balise).options(selectinload(Balise.types_document)).order_by(Balise.cle))
        .scalars()
        .all()
    )


def identifiants_par_cle(db: Session, cles: Sequence[str]) -> dict[str, int]:
    """Clé → identifiant, pour celles des clés qu'une balise du référentiel porte."""
    if not cles:
        return {}
    return dict(db.execute(select(Balise.cle, Balise.id).where(Balise.cle.in_(cles))).all())


def obtenir(db: Session, balise_id: int) -> Balise:
    """Balise par identifiant, ou 404 explicite."""
    balise = db.get(Balise, balise_id)
    if balise is None:
        raise not_found("Balise introuvable.", balise_id=balise_id)
    return balise


def sources() -> SourcesBalisesOut:
    """Provenances et données préparées proposables comme source d'une balise."""
    return SourcesBalisesOut(
        provenances=[
            ProvenanceOut(
                cle=provenance,  # type: ignore[arg-type]
                libelle=libelles.libelle(libelles.PROVENANCES_BALISE, provenance),
                hubspot=provenance in OBJETS_HUBSPOT_PAR_PROVENANCE,
            )
            for provenance in PROVENANCES_BALISE
        ],
        sources=[
            SourceBaliseOut(
                chemin=source.chemin,
                libelle=source.libelle,
                provenance=source.provenance,  # type: ignore[arg-type]
                origine=source.origine,
                origine_libelle=source.origine_libelle,
                format_defaut=source.format_defaut,  # type: ignore[arg-type]
                formats_admis=list(source.formats_admis),  # type: ignore[arg-type]
                liste=source.liste,
                intervenant=source.intervenant,
                indexable=source.indexable,
                formats_admis_element=list(source.formats_admis_element),  # type: ignore[arg-type]
                format_defaut_element=source.format_defaut_element,  # type: ignore[arg-type]
            )
            for source in resolution_balises.catalogue()
        ],
        formats_propriete=list(resolution_balises.FORMATS_PROPRIETE),  # type: ignore[arg-type]
    )


def _format_conseille(type_hubspot: str) -> str:
    return FORMAT_BALISE_DATE if type_hubspot in {"date", "datetime"} else FORMAT_BALISE_TEXTE


async def proprietes_hubspot(
    provenance: str, *, hubspot: HubSpotClient | None = None
) -> list[ProprieteHubSpotOut]:
    """Propriétés du portail qu'une balise de cette provenance peut afficher, par libellé.

    Lues sur le portail à chaque appel : c'est lui qui fait autorité sur ses propriétés. Les
    propriétés masquées de l'interface HubSpot sont écartées. HubSpot indisponible :
    `IntegrationError`, donc `502 service=hubspot` (NFR-06).
    """
    objet = OBJETS_HUBSPOT_PAR_PROVENANCE.get(provenance)
    if objet is None:
        raise not_found("Cette provenance ne désigne pas un objet HubSpot.", provenance=provenance)
    definitions = await (hubspot or HubSpotClient()).definitions_proprietes(objet)
    proprietes = [
        ProprieteHubSpotOut(
            nom=nom,
            libelle=str(definition.get("label") or nom),
            groupe=definition.get("groupName") or None,
            type=str(definition.get("type") or "string"),
            format_conseille=_format_conseille(str(definition.get("type") or "")),  # type: ignore[arg-type]
            liste_de_choix=bool(definition.get("options")),
        )
        for nom, definition in definitions.items()
        if not definition.get("hidden") and resolution_balises.nom_propriete_valide(nom)
    ]
    return sorted(proprietes, key=lambda propriete: propriete.libelle.casefold())


# --------------------------------------------------------------------------------------
# Écriture
# --------------------------------------------------------------------------------------


def normaliser(donnees: BaliseIn) -> BaliseIn:
    """Clé, titre et source sans espace de bord, description vide → `None` ; puis la forme de
    la clé, le titre (non vide, sur une ligne) et le couple source + format, vérifiés sans accès
    externe (`422` sur le champ fautif). Partagée avec l'import des balises de référence."""
    cle = donnees.cle.strip()
    titre = donnees.titre.strip()
    source = donnees.source.strip()
    description = (donnees.description or "").strip() or None
    if not titre or "\n" in titre or "\r" in titre:
        raise champ_refuse(
            "titre", "Donnez à la balise un titre d'une ligne.", type_=RAISON_TITRE_INVALIDE
        )
    if not _MOTIF_CLE.match(cle):
        raise champ_refuse(
            "cle",
            "Une clé s'écrit sans accolades ni saut de ligne : « date_signature » pour "
            "« {{date_signature}} ».",
            type_=RAISON_CLE_INVALIDE,
        )
    if not resolution_balises.source_connue(source):
        raise champ_refuse(
            "source",
            "Cette source ne désigne aucune donnée connue : choisissez-la dans la liste.",
            type_=RAISON_SOURCE_INCONNUE,
            source=source,
        )
    if donnees.format not in resolution_balises.formats_admis(source):
        raise champ_refuse(
            "format",
            "Ce format ne convient pas à la donnée choisie.",
            type_=RAISON_FORMAT_INCOMPATIBLE,
            formats_admis=list(resolution_balises.formats_admis(source)),
        )
    return BaliseIn(
        cle=cle, titre=titre, source=source, description=description, format=donnees.format
    )


#: Définitions des propriétés du portail par objet HubSpot (`deals`, `companies`, `contacts`) ;
#: `None` pour un objet dont la lecture n'a pas abouti (journalisée).
DefinitionsPortail = Mapping[str, Mapping[str, Any] | None]


async def definitions_du_portail(
    objets: Iterable[str], *, hubspot: HubSpotClient | None
) -> dict[str, Mapping[str, Any] | None]:
    """Les définitions des propriétés de chaque objet, lues **sur le portail** (jamais en
    cache : la vérification suit une modification du portail), une lecture par objet, ensemble.

    Un objet que HubSpot ne sert pas (injoignable, accès refusé) vaut `None`, et l'incident est
    journalisé : ce n'est pas un refus (`verifier_sur_le_portail`).
    """
    client = hubspot or HubSpotClient()

    async def lire(objet: str) -> Mapping[str, Any] | None:
        try:
            return await client.definitions_proprietes(objet)
        except IntegrationError as erreur:
            logger.warning(
                "propriété de balise non vérifiée : HubSpot n'a pas répondu",
                extra={"service": erreur.service, "code": erreur.code, "objet": objet},
            )
            return None

    lus = sorted(set(objets))
    return dict(zip(lus, await ensemble(*(lire(objet) for objet in lus)), strict=True))


async def verifier_sur_le_portail(
    source: str, *, hubspot: HubSpotClient | None, definitions: DefinitionsPortail | None = None
) -> None:
    """Une propriété du portail doit exister sur le portail — `422` sinon.

    HubSpot injoignable ou accès refusé : la balise s'enregistre quand même (la forme du nom est
    déjà vérifiée), et l'incident est journalisé. Bloquer la configuration sur une panne du CRM
    serait pire qu'une propriété mal nommée, que la génération signalerait de toute façon.

    `definitions` : celles que l'appelant a déjà lues (`definitions_du_portail`) — l'import des
    balises de référence les lit une fois par objet pour toute la liste. Sans elles, ou sans
    l'objet que désigne la source, le portail est lu ici (l'admin, une balise à la fois).
    """
    designee = resolution_balises.propriete_designee(source)
    if designee is None:
        return
    if definitions is None or designee.objet not in definitions:
        definitions = await definitions_du_portail((designee.objet,), hubspot=hubspot)
    connues = definitions[designee.objet]
    if connues is None:
        return
    if designee.nom not in connues:
        raise champ_refuse(
            "source",
            f"La propriété « {designee.nom} » n'existe pas sur le portail HubSpot : "
            "choisissez-la dans la liste.",
            type_=RAISON_PROPRIETE_INCONNUE,
            propriete=designee.nom,
        )


def _refuser_cle_prise(db: Session, cle: str, *, sauf: int | None = None) -> None:
    requete = select(Balise.id).where(Balise.cle == cle)
    if sauf is not None:
        requete = requete.where(Balise.id != sauf)
    if db.execute(requete).first() is not None:
        raise champ_refuse(
            "cle", f"Une balise porte déjà la clé « {cle} ».", type_=RAISON_CLE_PRISE, cle=cle
        )


async def creer(
    db: Session,
    *,
    donnees: BaliseIn,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> Balise:
    """Crée une balise, journalisée (`balise.creation`). Clé déjà prise : `422` sur `cle`."""
    propre = normaliser(donnees)
    await verifier_sur_le_portail(propre.source, hubspot=hubspot)
    return await run_in_threadpool(_inserer, db, propre, principal=principal, request=request)


def ajouter(db: Session, donnees: BaliseIn) -> Balise:
    """Insère une balise déjà normalisée (`normaliser`, `verifier_sur_le_portail`), sans la
    journaliser : l'appelant le fait — une entrée par création dans l'admin, une par import."""
    _refuser_cle_prise(db, donnees.cle)
    balise = Balise(
        cle=donnees.cle,
        titre=donnees.titre,
        description=donnees.description,
        source=donnees.source,
        format=donnees.format,
    )
    db.add(balise)
    with conflit_si_doublon("Une balise porte déjà cette clé.", cle=donnees.cle):
        db.flush()
    return balise


def _inserer(db: Session, donnees: BaliseIn, *, principal: Principal, request: Any) -> Balise:
    balise = ajouter(db, donnees)
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_BALISE_CREATION,
        cible_type=audit.CIBLE_BALISE,
        cible_id=str(balise.id),
        details={"cle": balise.cle, "source": balise.source, "format": balise.format},
        request=request,
    )
    # Relue avec ses types (aucun) : la sortie les liste.
    db.refresh(balise, attribute_names=["types_document"])
    return balise


async def modifier(
    db: Session,
    *,
    balise_id: int,
    donnees: BaliseIn,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> Balise:
    """Remplace la définition d'une balise, journalisée (`balise.modification`).

    Les types qui l'emploient suivent : c'est l'intérêt d'une définition unique. Une source qui
    passe à l'intervenant alors qu'un type qui n'a pas l'intervenant pour cible l'emploie, ou au
    document d'origine d'un avenant alors qu'un type qui n'est pas un avenant l'emploie, est
    refusée (`409`) — elle n'y serait plus jamais remplie. Le portail n'est consulté que si la
    source change.
    """
    propre = normaliser(donnees)
    balise = await run_in_threadpool(obtenir, db, balise_id)
    if propre.source != balise.source:
        await verifier_sur_le_portail(propre.source, hubspot=hubspot)
    return await run_in_threadpool(
        _appliquer, db, balise, propre, principal=principal, request=request
    )


def _appliquer(
    db: Session, balise: Balise, donnees: BaliseIn, *, principal: Principal, request: Any
) -> Balise:
    _refuser_cle_prise(db, donnees.cle, sauf=balise.id)
    employeurs = balise.types_document
    if hors_famille := [
        employeur.code
        for employeur in employeurs
        if not types_document.remplit_intervenant(employeur.cible, donnees.source)
    ]:
        raise conflict(
            "Des types qui ne désignent pas d'intervenant emploient cette balise : elle ne peut "
            "pas désigner l'intervenant. Retirez-la d'abord de ces types.",
            raison=RAISON_EMPLOYEE_HORS_FAMILLE,
            balise_id=balise.id,
            types=hors_famille,
        )
    if hors_livrable := [
        employeur.code
        for employeur in employeurs
        if not types_document.remplit_livrable(employeur.cible, donnees.source)
    ]:
        raise conflict(
            "Des types qui ne désignent pas de livrable emploient cette balise : elle ne peut pas "
            "lire le livrable désigné. Retirez-la d'abord de ces types.",
            raison=RAISON_EMPLOYEE_HORS_LIVRABLE,
            balise_id=balise.id,
            types=hors_livrable,
        )
    # La source d'abord : hors `avenant.*`, inutile de charger les liens de chaque type.
    if resolution_balises.source_avenant(donnees.source) and (
        hors_avenant := [
            employeur.code
            for employeur in employeurs
            if not types_document.est_type_avenant(employeur)
        ]
    ):
        raise conflict(
            "Des types qui ne sont pas des avenants emploient cette balise : elle ne peut pas lire "
            "le document d'origine d'un avenant. Retirez-la d'abord de ces types.",
            raison=RAISON_EMPLOYEE_HORS_AVENANT,
            balise_id=balise.id,
            types=hors_avenant,
        )
    champs = donnees.model_dump()
    avant = {champ: getattr(balise, champ) for champ in champs}
    modifies = sorted(champ for champ, valeur in champs.items() if avant[champ] != valeur)
    for champ, valeur in champs.items():
        setattr(balise, champ, valeur)
    with conflit_si_doublon("Une balise porte déjà cette clé.", cle=donnees.cle):
        db.flush()
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_BALISE_MODIFICATION,
        cible_type=audit.CIBLE_BALISE,
        cible_id=str(balise.id),
        details={
            "cle": balise.cle,
            "champs_modifies": modifies,
            "avant": {champ: avant[champ] for champ in modifies},
        },
        request=request,
    )
    return balise


async def supprimer(
    db: Session,
    *,
    balise_id: int,
    principal: Principal,
    request: Any = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
) -> None:
    """Supprime une balise et la retire des types qui l'employaient (`balise.suppression`).

    Refusée (`409 balise_ecrite_dans_template`, `details.types` : code → templates) tant qu'un
    template d'un type qui l'emploie l'écrit : la retirer de ce type le serait aussi
    (`types_document.choisir_balises`), et la génération de ce template serait refusée
    (GEN-04). Les templates ne sont lus que si des types l'emploient ; Google indisponible :
    `502`, rien n'est supprimé. Pour le reste, l'écran nomme les types concernés avant de
    confirmer, et l'entrée d'audit les garde.
    """
    balise, employeurs = await run_in_threadpool(_balise_et_employeurs, db, balise_id)
    lus = await ensemble(
        *(
            types_document.templates_ecrivant(
                employeur, [balise.cle], drive=drive, docs_slides=docs_slides
            )
            for employeur in employeurs
        )
    )
    ecrivant = {
        employeur.code: ecrites[balise.cle]
        for employeur, ecrites in zip(employeurs, lus, strict=True)
        if ecrites
    }
    if ecrivant:
        raise conflict(
            f"La balise {resolution_balises.marqueur(balise.cle)} est encore écrite dans des "
            f"templates ({types_document.nommer_templates(ecrivant)}) : retirez-la d'abord de "
            "ces templates.",
            raison=RAISON_ECRITE_DANS_TEMPLATE,
            balise_id=balise.id,
            types=ecrivant,
        )
    await run_in_threadpool(
        _supprimer,
        db,
        balise,
        controles={employeur.id for employeur in employeurs},
        principal=principal,
        request=request,
    )


def _balise_et_employeurs(db: Session, balise_id: int) -> tuple[Balise, list[TypeDocument]]:
    """La balise, et les types qui l'emploient, chargés avec leurs templates par contrat (lus
    ensuite hors de l'exécuteur : rien ne doit y rester paresseux)."""
    balise = obtenir(db, balise_id)
    employeurs = db.scalars(
        select(TypeDocument)
        .join(TypeDocumentBalise, TypeDocumentBalise.type_document_id == TypeDocument.id)
        .where(TypeDocumentBalise.balise_id == balise_id)
        .order_by(TypeDocument.code)
        .options(selectinload(TypeDocument.templates_par_contrat))
        .execution_options(populate_existing=True)
    ).all()
    return balise, list(employeurs)


def _supprimer(
    db: Session, balise: Balise, *, controles: set[int], principal: Principal, request: Any
) -> None:
    """La suppression, une fois les templates des types `controles` lus : un type qui s'est mis
    à l'employer entre-temps, non contrôlé, la fait refuser (`409 selection_changee`)."""
    db.refresh(balise, attribute_names=["types_document"])
    if {employeur.id for employeur in balise.types_document} - controles:
        raise conflict(
            "Des types se sont mis à employer cette balise entre-temps : rechargez la page, puis "
            "recommencez.",
            raison=types_document.RAISON_SELECTION_CHANGEE,
            balise_id=balise.id,
        )
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_BALISE_SUPPRESSION,
        cible_type=audit.CIBLE_BALISE,
        cible_id=str(balise.id),
        details={
            "cle": balise.cle,
            "source": balise.source,
            "types_retires": [type_document.code for type_document in balise.types_document],
        },
        request=request,
    )
    db.delete(balise)
    db.flush()
