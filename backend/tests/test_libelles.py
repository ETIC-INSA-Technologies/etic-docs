"""Libellés des listes contrôlées — une seule source, `app/core/libelles.py`.

L'API sert chaque libellé à côté de son code (`*_libelle`) : l'admin et la carte n'en recopient
aucun pour afficher une valeur. Ils avaient divergé quand chaque pile tenait sa table
(« Saisie admin » / « admin ETIC Docs », « Identifiant en double » / « Identifiant d'étude déjà
attribué »).

Reste une copie, assumée : les **options des listes déroulantes** de l'admin (filtres,
formulaires), qui doivent exister avant toute réponse. Ce test lit
`frontend/src/lib/libelles.ts` et exige que chacune de ses tables ait exactement les clés et les
textes du backend — le même principe que `test_contrat_carte.py` pour la carte.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import get_args

import pytest

from app.core import constants, libelles
from app.core.errors import external_service_unavailable
from app.integrations import base as integrations_base
from app.integrations.docs_slides import MIMES_TEMPLATE_SUPPORTES
from app.integrations.signature.base import StatutSignataire, StatutSignature
from app.schemas.etude import ActionCorrection
from app.schemas.signature import RoleSignataire
from app.services import audit
from tests.test_messages_utilisateur import MOTIF_INTERDIT

pytestmark = pytest.mark.croise

#: `details.service` des erreurs `502` du SSO, posé par `etic_auth` (`erreurs.py`).
SERVICE_ETIC_MEMBERS = "etic_members"

#: Module des options de l'admin.
LIBELLES_FRONT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "libelles.ts"

#: Table du front → table du backend qu'elle recopie. Une table du front absente d'ici fait
#: échouer le test : elle serait une traduction locale de plus, hors de tout contrôle.
CORRESPONDANCES: dict[str, Mapping[str, str]] = {
    "LIBELLES_STATUT": libelles.STATUTS_DOCUMENT,
    "LIBELLES_FAMILLE": libelles.FAMILLES_DOCUMENT,
    "LIBELLES_ROLE": libelles.ROLES_METIER,
    "LIBELLES_TYPE_CONTRAT": libelles.TYPES_CONTRAT,
    "LIBELLES_FORMAT": libelles.FORMATS_BALISE,
    "LIBELLES_ACTION_AUDIT": libelles.ACTIONS_AUDIT,
    "LIBELLES_CIBLE_AUDIT": libelles.CIBLES_AUDIT,
    "LIBELLES_NIVEAU_ERREUR": libelles.NIVEAUX_ERREUR,
    "LIBELLES_DOMAINE_ERREUR": libelles.DOMAINES_ERREUR,
    "LIBELLES_SERVICE_ERREUR": libelles.SERVICES_ERREUR,
}


def _tables_du_front() -> dict[str, dict[str, str]]:
    """Tables `const LIBELLES_X: Record<…> = { cle: "texte", … };` de `lib/libelles.ts`."""
    source = LIBELLES_FRONT.read_text(encoding="utf-8")
    tables = {}
    motif = re.compile(r"const (LIBELLES_\w+)\s*:\s*Record<[^>]+>\s*=\s*\{(.*?)\};", re.S)
    for trouve in motif.finditer(source):
        entrees = re.findall(r'^\s*"?([\w.]+)"?\s*:\s*"([^"]*)",?\s*$', trouve[2], re.M)
        tables[trouve[1]] = dict(entrees)
    assert tables, f"aucune table LIBELLES_… lue dans {LIBELLES_FRONT}"
    return tables


def test_chaque_table_du_front_recopie_mot_pour_mot_celle_du_backend() -> None:
    ecarts = []
    for nom, table in _tables_du_front().items():
        attendue = CORRESPONDANCES.get(nom)
        if attendue is None:
            ecarts.append(f"{nom} : table locale sans équivalent dans app/core/libelles.py")
        elif table != dict(attendue):
            ecarts.append(f"{nom} : {table} ≠ backend {dict(attendue)}")
    assert not ecarts, "\n".join(ecarts)


@pytest.mark.parametrize(
    ("table", "valeurs"),
    [
        (libelles.STATUTS_DOCUMENT, constants.STATUTS_DOCUMENT),
        (libelles.ORIGINES_DOCUMENT, constants.ORIGINES_DOCUMENT),
        (libelles.TYPES_CONTRAT, constants.TYPES_CONTRAT),
        (libelles.TYPES_CONTACT, constants.TYPES_CONTACT),
        (libelles.VALIDITES_INTERVENANT, constants.VALIDITES_INTERVENANT),
        (libelles.DESIGNATIONS_CONTRAT, constants.TYPES_CONTRAT),
        (libelles.FAMILLES_DOCUMENT, constants.FAMILLES_DOCUMENT),
        (libelles.ROLES_METIER, constants.ROLES_METIER),
        (libelles.NATURES_INCOHERENCE, constants.NATURES_INCOHERENCE),
        (libelles.CHAMPS_JSON_ETUDE, constants.CHAMPS_JSON_HUBSPOT),
        (libelles.CONTROLES_PHASAGE, constants.CONTROLES_PHASAGE),
        (libelles.ETATS_ANALYSE, constants.ETATS_ANALYSE),
        (libelles.ECARTS_PHASAGE, constants.ECARTS_PHASAGE),
        (libelles.SOURCES_ANALYSE, constants.SOURCES_ANALYSE),
        (libelles.FORMATS_BALISE, constants.FORMATS_BALISE),
        # Les deux formats remplissables d'un template (ADM-03, GEN-03) : le domaine vit dans
        # `integrations/docs_slides.py`, comme celui des services externes dans `base.py`.
        (libelles.TYPES_TEMPLATE, tuple(sorted(MIMES_TEMPLATE_SUPPORTES))),
        (libelles.ORIGINES_DONNEE, constants.ORIGINES_DONNEE),
        # Chaque provenance d'une donnée manquante dit où la corriger (GEN-04).
        (libelles.ACTIONS_ORIGINE_DONNEE, constants.ORIGINES_DONNEE),
        (libelles.PROVENANCES_BALISE, constants.PROVENANCES_BALISE),
        (libelles.ACTEURS_AUDIT, constants.ACTEUR_TYPES),
        (libelles.ACTIONS_AUDIT, audit.ACTIONS_CONNUES),
        (libelles.ACTIONS_CORRECTION, get_args(ActionCorrection)),
        (
            libelles.SERVICES_EXTERNES,
            (
                integrations_base.SERVICE_HUBSPOT,
                integrations_base.SERVICE_DRIVE,
                integrations_base.SERVICE_ANNUAIRE,
                SERVICE_ETIC_MEMBERS,
                integrations_base.SERVICE_SIGNATURE,
                integrations_base.SERVICE_SLACK,
            ),
        ),
        (libelles.STATUTS_SIGNATURE, tuple(statut.value for statut in StatutSignature)),
        (libelles.STATUTS_SIGNATAIRE, tuple(statut.value for statut in StatutSignataire)),
        (libelles.ROLES_SIGNATAIRE, get_args(RoleSignataire)),
    ],
)
def test_chaque_valeur_controlee_a_son_libelle(table: Mapping[str, str], valeurs) -> None:
    """Une valeur ajoutée au domaine sans libellé s'afficherait brute ; un libellé sans valeur
    est mort. L'ordre des tables est celui des domaines : les options suivent le cycle de vie."""
    assert list(table) == list(valeurs)


def test_chaque_cible_d_audit_a_son_libelle() -> None:
    """Les types de cible sont les constantes `CIBLE_*` du service d'audit, sans liste recopiée :
    une cible ajoutée sans libellé s'afficherait brute. L'ordre est celui du filtre du journal,
    propre à la table."""
    cibles = {valeur for nom, valeur in vars(audit).items() if nom.startswith("CIBLE_")}
    assert cibles
    assert set(libelles.CIBLES_AUDIT) == cibles


def test_aucun_libelle_ne_renvoie_au_cahier() -> None:
    """Un libellé est servi tel quel à un membre : ni code d'exigence, ni renvoi de section."""
    tables = [
        valeur
        for nom, valeur in vars(libelles).items()
        if nom.isupper() and isinstance(valeur, Mapping)
    ]
    # Dix-neuf depuis le Lot 2 : les états d'analyse de phasage et ses écarts (§5.6), les
    # champs et listes d'un résultat d'extraction (chemin d'un manque), les formats de balise
    # et les provenances d'une donnée manquante (§5.5, §8.3), l'origine d'un document (GEN-03,
    # GEN-06), le format d'un template du Drive (ADM-03). Dix-huit depuis la v4 du JSON
    # d'étude : la provenance d'une synchronisation n'existe plus. Dix-neuf depuis le référentiel
    # des balises (§15.15) : la provenance d'une balise. Vingt depuis que les consignes citent
    # les propriétés de la transaction (`PROPRIETES_HUBSPOT`, venue de la correspondance).
    # Vingt et un depuis que la phrase d'action d'une donnée manquante a quitté la résolution
    # des balises (`ACTIONS_ORIGINE_DONNEE`). Vingt-deux depuis que le contrat en vigueur se
    # désigne sous toute convention (`DESIGNATIONS_CONTRAT`, §15.29). Vingt-cinq avec la
    # signature électronique (Lot 3) : statuts d'un envoi, d'un signataire, rôles des signataires.
    # Vingt-six avec les valeurs du type de contact (`TYPES_CONTACT`, SIG-02). Vingt-sept avec la
    # validité d'un intervenant (`VALIDITES_INTERVENANT`). Vingt-neuf avec les sources d'une
    # analyse et les blocs qu'elle écrit (PHA-08, PHA-09). Trente avec les valeurs de la
    # civilité d'un contact (`CIVILITES_CONTACT`, correspondance HubSpot). Trente-trois avec le
    # journal des erreurs (ADM-07) : niveau, domaine et service d'une erreur. Trente-quatre avec
    # le type de la cible d'un événement d'audit (`CIBLES_AUDIT`). Trente-cinq avec la sorte
    # d'une correction d'incohérence proposée (`ACTIONS_CORRECTION`). Trente-six avec le titre
    # d'une incohérence des phases qu'un seul contrôle met en cause (`TITRES_CONTROLE_SEUL`).
    # Trente-sept avec les champs d'un livrable nommés autrement (`CHAMPS_LIVRABLE_PHASAGE`).
    # Trente-huit avec ce qu'attend un champ de livrable (`EXPLICATIONS_ELEMENT`).
    assert len(tables) == 38
    fautifs = [
        texte for table in tables for texte in table.values() if MOTIF_INTERDIT.search(texte)
    ]
    assert not fautifs


def test_une_indisponibilite_nomme_le_service_par_son_libelle() -> None:
    """La carte affiche `details.service_libelle`, jamais le code du service."""
    erreur = external_service_unavailable(service=integrations_base.SERVICE_DRIVE)
    assert erreur.details["service_libelle"] == "Google Drive"


@pytest.mark.parametrize(
    ("chemin", "attendu"),
    [
        ("synthese.objectifs", "Synthèse · objectifs de l'étude"),
        ("phases", "Phases"),
        ("livrables[2].format", "Livrable 3 · format de livraison"),
        # Les limites d'un livrable ne sont pas celles de l'étude.
        ("livrables[0].limites", "Livrable 1 · limites du livrable"),
        ("synthese.limites", "Synthèse · limites de l'étude"),
        ("phases[1].semaine_debut", "Phase 2 · semaine de début"),
        ("elements_client[0].nom", "Élément client 1 · nom"),
        # Un champ que la table ne connaît pas apparaît brut plutôt que de disparaître.
        ("phases[0].cadence_livraison", "Phase 1 · cadence_livraison"),
        ("", ""),
    ],
)
def test_le_chemin_d_un_manque_se_lit_en_langage_metier(chemin: str, attendu: str) -> None:
    """Les listes comptent depuis 1 ; seule la tête est capitalisée. L'admin regroupe les
    manques en coupant sur `SEPARATEUR_CHAMP` : la forme exacte fait partie du contrat."""
    assert libelles.libelle_champ_phasage(chemin) == attendu


@pytest.mark.parametrize(
    ("chemin", "attendu"),
    [
        ("phases[1].nb_jeh", "Phase 2 - nombre de JEH"),
        ("phases", "Phases"),
        ("synthese.limites", "Synthèse - limites de l'étude"),
    ],
)
def test_une_ligne_a_completer_nomme_l_element_puis_son_champ(chemin: str, attendu: str) -> None:
    """PHA-10 : « Phase 2 — nombre de JEH »."""
    assert libelles.libelle_element_phasage(chemin) == attendu


def test_un_champ_se_nomme_selon_la_liste_qui_le_porte() -> None:
    """L'aperçu de ce qui change nomme un champ seul, sous son élément : sa liste est dite à
    part."""
    assert libelles.libelle_champ_phasage("limites", "livrables") == "Limites du livrable"
    assert libelles.libelle_champ_phasage("limites", "synthese") == "Limites de l'étude"
