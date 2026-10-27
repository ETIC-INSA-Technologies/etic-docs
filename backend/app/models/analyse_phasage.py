"""Table `analyses_phasage` — analyse du phasage technique (DATABASE.md §4.14)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import ETATS_ANALYSE, ETATS_ANALYSE_OUVERTS
from app.models.base import Base, JSONBType, TimestampMixin, bigint_pk, check_in

if TYPE_CHECKING:
    from app.models.etude import Etude

#: Nom de l'index unique partiel qui tient « une seule analyse ouverte par étude » (PHA-03).
#: Cité tel quel dans le message de conflit : c'est lui que `conflit_si_doublon` rapporte.
INDEX_ANALYSE_OUVERTE = "uq_analyses_phasage_ouverte"


def _etats_ouverts_sql() -> str:
    """Prédicat de l'index partiel, dérivé de la liste d'états — jamais recopié à la main."""
    valeurs = ", ".join(f"'{etat}'" for etat in ETATS_ANALYSE_OUVERTS)
    return f"etat IN ({valeurs})"


class AnalysePhasage(TimestampMixin, Base):
    """Une analyse du phasage technique d'une étude, de son dépôt à son application (§5.6).

    **Traitement asynchrone à état persisté** (PHA-03) : l'analyse est lancée par le dépôt du
    PDF (PHA-01), traitée en arrière-plan, et son état comme son résultat vivent ici. La carte
    et l'admin la suivent en relisant cette ligne — jamais en attendant le fournisseur d'IA.

    **Une seule analyse ouverte par étude**, et c'est la base qui le tient : un index unique
    **partiel** sur `etude_id` restreint aux états ouverts. Deux dépôts simultanés se
    départagent dessus, quel que soit le nombre de workers (la fermeture des analyses
    interrompues au démarrage, elle, suppose un processus unique) ; les états terminaux
    (`appliquee`, `abandonnee`, `echouee`) en sortent, si bien qu'une étude accumule autant
    d'analyses closes que son histoire en compte — elles sont conservées sans limite de durée
    pour la traçabilité (§9.4, PHA-07).

    **Ce qui n'est pas ici : le PDF.** Le fichier vit sur le Drive (INT-04) et n'est désigné
    que par son `drive_file_id`. « Compléter » (PHA-05) le relit à ce moment-là plutôt que de
    garder plusieurs mégaoctets en base pour un usage qui n'aura peut-être jamais lieu. Ce
    n'est pas un document d'étude (§15.11) : il n'a pas de ligne dans `documents`.

    **Ce qui n'est pas ici non plus : un nom de personne** (NFR-05). Le résultat d'extraction
    ne nomme personne (amendement du 2026-10-05), et le complément tiré de la transaction
    (PHA-04) n'ajoute que des identifiants de contact.
    """

    __tablename__ = "analyses_phasage"
    __table_args__ = (
        sa.CheckConstraint(check_in("etat", ETATS_ANALYSE), name="etat"),
        # Index unique **partiel** : l'unicité ne vaut que pour les états ouverts. Déclaré pour
        # les deux dialectes — sans le `sqlite_where`, la suite de tests n'exercerait pas
        # l'invariant qu'elle est censée garantir.
        sa.Index(
            INDEX_ANALYSE_OUVERTE,
            "etude_id",
            unique=True,
            postgresql_where=sa.text(_etats_ouverts_sql()),
            sqlite_where=sa.text(_etats_ouverts_sql()),
        ),
    )

    id: Mapped[int] = bigint_pk()

    etude_id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        # Nom de la base, antérieur à la convention `fk_<table>_<colonne>`.
        sa.ForeignKey("etudes.id", ondelete="CASCADE", name="fk_analyses_phasage_etude_id_etudes"),
        nullable=False,
        index=True,
    )

    #: PDF déposé dans le dossier Drive de l'étude (PHA-01) — la source analysée.
    drive_file_id: Mapped[str] = mapped_column(sa.Text, nullable=False)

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

    #: Contextes complémentaires rédigés par les utilisateurs (PHA-05), dans l'ordre :
    #: `{"texte": …, "membre_id": …, "ajoute_le": …}`. Conservés pour la traçabilité (PHA-07) :
    #: ils expliquent pourquoi un résultat a changé d'un appel à l'autre.
    contextes: Mapped[list[Any]] = mapped_column(JSONBType, nullable=False, default=list)

    #: Cause d'un échec (`etat = 'echouee'`), ou d'une attente sans contrôle possible
    #: (`en_attente`, HubSpot indisponible) : `{"code": …, "message": …}`, message déjà rédigé
    #: pour l'utilisateur. `NULL` dans tout autre cas.
    erreur: Mapped[dict[str, Any] | None] = mapped_column(JSONBType, nullable=True)

    #: Nom du fichier analysé, tel qu'il a été déposé — recopié dans le bloc Phasage du JSON
    #: d'étude à l'application (§5.4.1), et texte du lien vers le PDF dans l'admin et la carte.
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
