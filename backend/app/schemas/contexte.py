"""Contexte d'étude agrégé — GEN-01 (cahier §5.5).

Ces types ont été écrits **avant** leur alimentation, et n'ont pas eu à changer : la
génération remplace les balises d'un template par des valeurs issues de ce contexte
(`services/resolution_balises.py`), et le référentiel de balises (ADM-03) se définit contre
cette structure. Seul le poste des officiers a bougé, pour suivre la forme réelle de
l'annuaire (objet, non chaîne).

Les propriétés HubSpot sont exposées en dictionnaires libres (`proprietes`) plutôt qu'en
champs nommés : inventer une liste de champs aurait créé un contrat faux, plus coûteux à
corriger qu'un dictionnaire à resserrer. Le portail est désormais relevé
(`INTEGRATIONS.md` §1.5, qui dit de chaque propriété lue où elle va) : le resserrement est
possible, et le catalogue des sources de balises nomme déjà celles qu'il lit.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.etude import EtudeJsonOut, EtudeOut


class TransactionHubSpot(BaseModel):
    """Transaction HubSpot rattachée à l'étude (INT-01)."""

    hubspot_deal_id: str
    #: Propriété `dealname` : source de dérivation du numéro d'étude (MET-13).
    dealname: str | None = None
    proprietes: dict[str, Any] = Field(default_factory=dict)


class ContactHubSpot(BaseModel):
    """Contact associé à la transaction, avec son rôle métier (§5.2)."""

    hubspot_contact_id: str
    #: Clé de rôle **métier** (`client`, `intervenant`, `signataire`, `payeur`), résolue par
    #: `services/roles_hubspot.py` depuis le nom interne du libellé d'association HubSpot.
    #: Le nom interne n'apparaît jamais dans ce contrat (MET-03).
    role_metier: str | None = None
    proprietes: dict[str, Any] = Field(default_factory=dict)


class EntrepriseHubSpot(BaseModel):
    """Entreprise associée à la transaction (INT-01)."""

    hubspot_company_id: str
    nom: str | None = None
    proprietes: dict[str, Any] = Field(default_factory=dict)


class PosteAnnuaire(BaseModel):
    """Poste tenu sur l'année de mandat — `ExtPositionBrief` d'ETIC Members (AUTH-07).

    ETIC Members le sert en **objet** `{code, name, category, is_board}` (`DIRECTORY_API.md` §2),
    jamais en chaîne : c'est ce modèle, champ pour champ, sous les noms français du contexte.
    Les quatre champs sont requis, comme côté ETIC Members : un poste incomplet est une réponse
    hors contrat, traitée en indisponibilité de l'annuaire (NFR-06), pas complétée à l'aveugle.
    """

    #: `code` — identifiant stable du poste (`president`, `respo_dsi`…).
    code: str
    #: `name` — libellé affichable, tel que saisi dans ETIC Members.
    libelle: str
    #: `category` — `president`, `secretary_general`, `treasurer`, `board`, `member` ou `other`.
    categorie: str
    #: `is_board` — le poste siège au conseil d'administration.
    membre_du_ca: bool


class Officier(BaseModel):
    """Titulaire d'un siège de l'annuaire ETIC Members (AUTH-07).

    Traduction d'un `ExtDirectoryMember` restreint aux champs demandés par
    `integrations/annuaire.py::CHAMPS_OFFICIERS`. `genre` (`male`, `female` ou `null`) est
    servi tel que l'annuaire le rend ; aucune balise du catalogue ne le lit aujourd'hui
    (`services/resolution_balises.CHAMPS`) — un accord « le président » / « la présidente »
    s'écrit dans le template, ou via l'intitulé du poste (`president.poste`) ; `nom_affiche`
    est le libellé prêt à afficher calculé par ETIC Members, jamais vide quand il est servi.
    """

    membre_id: str | None = None
    prenom: str | None = None
    nom: str | None = None
    nom_affiche: str | None = None
    genre: str | None = None
    poste: PosteAnnuaire | None = None


class OfficiersAnnuaire(BaseModel):
    """Les trois sièges exigés par AUTH-07. Un siège vacant vaut `null`."""

    president: Officier | None = None
    secretaire_general: Officier | None = None
    tresorier: Officier | None = None


class ContexteEtude(BaseModel):
    """Tout ce qu'il faut pour générer un document d'étude (GEN-01).

    `sources_indisponibles` porte l'état dégradé exigé par NFR-06 : si HubSpot ou l'annuaire
    ne répond pas, le contexte est servi **partiel et explicitement marqué comme tel**,
    plutôt qu'échoué en bloc ou — pire — complété par des valeurs par défaut qui
    finiraient imprimées dans une convention signée.
    """

    etude: EtudeOut
    json_etude: EtudeJsonOut | None = None
    transaction: TransactionHubSpot | None = None
    contacts: list[ContactHubSpot] = Field(default_factory=list)
    entreprise: EntrepriseHubSpot | None = None
    officiers: OfficiersAnnuaire = Field(default_factory=OfficiersAnnuaire)

    genere_le: datetime
    sources_indisponibles: list[str] = Field(default_factory=list)


# --- Contexte intervenant (GEN-07) -----------------------------------------------------


class PhaseIntervenant(BaseModel):
    """Une phase sur laquelle l'intervenant travaille, et **ses** JEH sur cette phase.

    Reprise du JSON d'étude (bloc Phases) : rien n'est recalculé ici, et `nb_jeh` est le
    nombre de JEH **de cet intervenant** sur la phase, jamais le total de la phase.
    """

    numero: int
    titre: str
    nb_jeh: int
    date_debut: date | None = None
    date_fin: date | None = None


class ContexteIntervenant(BaseModel):
    """Ce qu'ajoute au contexte d'étude un document intervenant (GEN-07, cahier §5.5).

    ⚠️ **Ce modèle porte des données personnelles et n'est jamais persisté** (MET-18,
    NFR-05). Il est construit en mémoire au moment de la génération, consommé par la
    résolution des balises, et disparaît avec la requête : aucune table ne le reçoit, aucun
    schéma de sortie de l'API ne l'expose, aucune entrée d'audit ni aucun journal ne le cite.
    `DATABASE.md` §10 en fait la revue.

    Trois provenances s'y rejoignent, et c'est ce qui permet de dire **où corriger** une
    donnée manquante (GEN-04) : les champs d'identité viennent des propriétés du contact
    HubSpot, `phases` et `nb_jeh` du JSON d'étude écrit par l'analyse du phasage, et
    `taux_retribution` de la fenêtre de rétribution ouverte à la génération de la proposition
    commerciale (GEN-08).

    `code_postal` et `numero_securite_sociale` sont des **chaînes**, recopiées telles que
    HubSpot les sert : les propriétés correspondantes du portail sont numériques mais non
    formatées, donc à zéros de tête conservés (`01190`). Les convertir en nombre les perdrait.
    """

    model_config = ConfigDict(frozen=True)

    #: Seule donnée que le JSON d'étude conserve de cette personne (MET-11, MET-18).
    hubspot_contact_id: str

    civilite: str | None = None
    prenom: str | None = None
    nom: str | None = None
    email: str | None = None
    adresse: str | None = None
    #: Chaîne, zéros de tête compris — jamais un entier.
    code_postal: str | None = None
    #: Telle que saisie dans HubSpot : la propriété y est un champ texte, pas une date.
    date_naissance: str | None = None
    nationalite: str | None = None
    #: Chaîne, zéros de tête compris — jamais un entier.
    numero_securite_sociale: str | None = None

    #: Phases de l'intervenant, dans l'ordre du JSON d'étude.
    phases: list[PhaseIntervenant] = Field(default_factory=list)
    #: Total de ses JEH sur l'étude, tel que le calcule le JSON (MET-06).
    nb_jeh: int = 0
    #: Fraction du prix du JEH qui lui revient (`0.55` = 55 %) ; `null` tant que la fenêtre
    #: de rétribution n'a pas été confirmée, et la génération le refuse alors (GEN-04).
    taux_retribution: float | None = None
