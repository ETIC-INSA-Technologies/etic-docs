"""Table `analyses_phasage` — analyse du phasage technique (DATABASE.md §4.14)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import ETATS_ANALYSE, SOURCES_ANALYSE
from app.models.base import Base, JSONBType, TimestampMixin, bigint_pk, check_in

if TYPE_CHECKING:
    from app.models.etude import Etude


class AnalysePhasage(TimestampMixin, Base):
    """Une analyse du phasage technique d'une étude, de son dépôt à son application (§5.6).

    **Traitement asynchrone à état persisté** (PHA-03) : l'analyse est lancée par le dépôt du
    PDF (PHA-01), traitée en arrière-plan, et son état comme son résultat vivent ici. La carte
    et l'admin la suivent en relisant cette ligne — jamais en attendant le fournisseur d'IA.

    **Une seule analyse par étude, quel que soit son état** (§15.40), et c'est la base qui le
    tient : `etude_id` est unique. Un nouveau dépôt supprime la précédente dans la transaction
    qui crée la nouvelle, et son PDF part à la corbeille du Drive : aucun historique n'est
    gardé. Deux dépôts simultanés se départagent sur l'unicité, quel que soit le nombre de
    workers (la fermeture des analyses interrompues au démarrage, elle, suppose un processus
    unique).

    **Ce qui n'est pas ici : le PDF.** Le fichier vit sur le Drive (INT-04) et n'est désigné
    que par son `drive_file_id`. « Compléter » (PHA-05) le relit à ce moment-là plutôt que de
    garder plusieurs mégaoctets en base pour un usage qui n'aura peut-être jamais lieu. Un
    fichier déposé n'est pas un document d'étude (§15.11) : il n'a pas de ligne dans
    `documents`. Un document de l'étude choisi comme source (PHA-08) en a une, que
    `document_id` désigne.

    **Ce qui n'est pas ici non plus : un nom de personne** (NFR-05). Le résultat d'extraction
    ne nomme personne (amendement du 2026-10-05), et le complément tiré de la transaction
    (PHA-04) n'ajoute que des identifiants de contact.
    """

    __tablename__ = "analyses_phasage"
    __table_args__ = (
        sa.CheckConstraint(check_in("etat", ETATS_ANALYSE), name="etat"),
        sa.CheckConstraint(check_in("source", SOURCES_ANALYSE), name="source"),
        # Sous SQLite, le `rowid` réattribuerait l'identifiant de l'analyse qu'un dépôt vient de
        # supprimer : la tâche de fond de l'ancienne écrirait sur la nouvelle. PostgreSQL ne
        # réutilise jamais une valeur d'identité ; la suite de tests doit faire de même.
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = bigint_pk()

    etude_id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        # Nom de la base, antérieur à la convention `fk_<table>_<colonne>`.
        sa.ForeignKey("etudes.id", ondelete="CASCADE", name="fk_analyses_phasage_etude_id_etudes"),
        nullable=False,
        unique=True,
    )

    #: Fichier analysé (PHA-01, PHA-08) : le PDF déposé dans le dossier Drive de l'étude, ou
    #: le document de l'étude choisi comme source — Google Docs, Google Slides ou PDF importé —,
    #: que l'analyse ne modifie, ne déplace ni ne met jamais à la corbeille.
    drive_file_id: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Source de l'analyse (PHA-08) : `phasage`, `PC`, `CE` ou `BC` — `core/constants.
    #: SOURCES_ANALYSE`. Nature choisie au dépôt d'un fichier, ou nature du document choisi.
    source: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Document de l'étude analysé (PHA-08), quand la source en est un ; nul pour un fichier
    #: déposé. `drive_file_id` désigne alors ce document même, `nom_fichier` son nom. Le
    #: document supprimé, l'analyse le reste, sans plus le désigner.
    document_id: Mapped[int | None] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("documents.id", ondelete="SET NULL"),
        nullable=True,
    )

    #: Vrai si le fichier a été **déposé** pour l'analyse (PHA-01) — son PDF part à la corbeille
    #: quand elle est remplacée (§15.40) ; faux pour un document de l'étude (PHA-08), même
    #: supprimé depuis : `document_id` devenu nul ne dit plus d'où venait le fichier.
    fichier_depose: Mapped[bool] = mapped_column(sa.Boolean, nullable=False)

    #: État courant (PHA-03) — voir `core/constants.ETATS_ANALYSE`.
    etat: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Résultat d'extraction conservé, conforme à `schemas/extraction_phasage.ExtractionPhasage`
    #: (PHA-02). `NULL` tant que le fournisseur n'a pas répondu, ou quand il a échoué. Conservé
    #: dans tous les états d'attente : c'est lui que « revérifier » recontrôle sans nouvel appel
    #: et que « compléter » renvoie au fournisseur (PHA-05).
    resultat: Mapped[dict[str, Any] | None] = mapped_column(JSONBType, nullable=True)

    #: Complément du dernier contrôle (PHA-04) — `phasage_resultat.Complement.persiste()` :
    #: `{"prix_jeh": …, "intervenants": [<identifiants>], "repartition": [[…]] | null}`.
    #: Conservé pour que l'aperçu (PHA-06) et la saisie de la répartition se construisent **sans
    #: rappeler HubSpot** : ils restent lisibles quand le CRM est indisponible, et une
    #: consultation d'écran ne coûte pas une lecture du CRM (NFR-10). Il peut donc dater —
    #: l'application, elle, relit HubSpot et recomplète avant d'écrire quoi que ce soit.
    #: `NULL` tant qu'aucun contrôle n'a eu lieu.
    complement: Mapped[dict[str, Any] | None] = mapped_column(JSONBType, nullable=True)

    #: Répartition des JEH saisie par l'utilisateur quand la transaction a plusieurs
    #: intervenants (PHA-05) : une liste par phase de `{"hubspot_contact_id", "nb_jeh"}`.
    #: Saisie humaine, elle survit aux contrôles qui la jugent ; `NULL` tant qu'aucune ne l'a été.
    repartition: Mapped[list[Any] | None] = mapped_column(JSONBType, nullable=True)

    #: Écarts avec la transaction constatés au dernier contrôle (PHA-04) : liste d'objets
    #: `{"ecart": …, "valeurs": {…}}`. Vide quand le résultat concorde, et dans tout autre état
    #: qu'`en_attente` : chaque transition remplace les écarts du contrôle précédent.
    ecarts: Mapped[list[Any]] = mapped_column(JSONBType, nullable=False, default=list)

    #: Contexte complémentaire de l'étude (PHA-01, PHA-05) : un seul texte, commun à tous, que
    #: le dépôt et « compléter » réécrivent. Il survit au remplacement de l'analyse parce que
    #: les écrans pré-remplissent le dépôt suivant avec lui. `NULL` : aucun contexte.
    contexte: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: Cause d'un échec (`etat = 'echouee'`), ou d'une attente sans contrôle possible
    #: (`en_attente`, HubSpot indisponible) : `{"code": …, "message": …}`, message déjà rédigé
    #: pour l'utilisateur. `NULL` dans tout autre cas.
    erreur: Mapped[dict[str, Any] | None] = mapped_column(JSONBType, nullable=True)

    #: Nom du fichier sur le Drive, standardisé au dépôt (`nommage.nom_fichier_depot`), ou celui
    #: du document de l'étude analysé — recopié dans le bloc Phasage du JSON d'étude à
    #: l'application (§5.4.1), et texte du lien vers le fichier dans l'admin et la carte.
    #: Gardé ici : le Drive n'est jamais lu pour afficher une analyse (NFR-10).
    nom_fichier: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Membre à l'origine du dépôt (`membre_id` d'ETIC Members, jamais un nom — NFR-05).
    membre_id: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Traçabilité des appels au fournisseur (PHA-07) : modèle réellement servi au dernier
    #: appel, nombre d'appels et consommations cumulées. Les logs applicatifs portent le détail
    #: appel par appel ; ces colonnes donnent le total d'une analyse d'un coup d'œil.
    modele: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    nb_appels_ia: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    consommation_entree: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    consommation_sortie: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)

    #: Début et fin de la dernière analyse (NFR-10) : l'instant où le dépôt ou « compléter » a
    #: commencé, et celui où l'analyse a rendu son résultat (`analyse_phasage._poser`). Leur
    #: écart est la durée affichée ; `NULL` avant la migration 0037, et la fin pendant l'analyse.
    analyse_lancee_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    analyse_terminee_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )

    #: Instant de l'application confirmée (PHA-06) ; `NULL` dans tout autre état.
    applique_le: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)

    etude: Mapped[Etude] = relationship("Etude")

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<AnalysePhasage id={self.id!r} etude_id={self.etude_id!r} etat={self.etat!r}>"
