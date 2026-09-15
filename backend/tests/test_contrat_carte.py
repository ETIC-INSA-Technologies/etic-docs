"""Contrat consommé par la carte HubSpot — garde-fou d'alignement (HUB-01 à HUB-06).

**Pourquoi ce fichier existe.** La carte est compilée séparément du backend et ne peut pas
dériver ses types de l'OpenAPI comme le fait l'admin web (`ARCHITECTURE.md` §8) : elle en tient
un miroir écrit à la main, `hubspot-card/src/app/cards/api/types.ts`. Un miroir dérive — c'est
exactement ce qui s'était produit, et personne ne l'a vu passer : les suites étaient vertes
pendant que la carte lisait des champs que l'API n'a jamais servis.

Ce test rend la dérive **bruyante** : supprimer ou renommer côté serveur un champ que la carte
lit fait échouer la suite backend, dans le commit qui le fait. Il ne remplace pas la relecture
du miroir — il garantit seulement qu'une divergence ne peut plus rester silencieuse.

Règle d'entretien : toute modification de ce fichier va **de pair** avec `types.ts`. Si un champ
disparaît légitimement, il disparaît des deux côtés dans le même commit.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI

from app.core.errors import (
    CODE_ACCOUNT_ALUMNI,
    CODE_ACCOUNT_DISABLED,
    CODE_ACCOUNT_LINK_REQUIRED,
    CODE_CONTRACT_TYPE_MISMATCH,
    CODE_EXTERNAL_SERVICE_UNAVAILABLE,
    CODE_FORBIDDEN,
    CODE_FRAMEWORK_AGREEMENT_UNRESOLVED,
    CODE_INVALID_CONTRACT_TYPE,
    CODE_INVALID_DEAL_NAME,
    CODE_NOT_FOUND,
    CODE_NOT_IMPLEMENTED,
    CODE_STUDY_ALREADY_EXISTS,
    CODE_STUDY_IDENTIFIER_TAKEN,
    CODE_STUDY_NUMBER_MISMATCH,
    CODE_UNAUTHENTICATED,
)

#: Routes appelées par `api/client.ts`. Les renommer casse la carte en production sans qu'aucune
#: compilation ne bronche : la carte construit ses URL à partir de chaînes.
ROUTES_CARTE = (
    ("/api/v1/carte/contexte", "get"),
    ("/api/v1/carte/documents", "get"),
    ("/api/v1/carte/resynchroniser", "post"),
    ("/api/v1/carte/liaison/demarrer", "post"),
    ("/api/v1/carte/etudes", "post"),
    ("/api/v1/carte/aligner-etude", "post"),
    ("/api/v1/carte/rattacher-etude", "post"),
)

#: Champs réellement lus par la carte, schéma OpenAPI par schéma OpenAPI.
CHAMPS_LUS: dict[str, tuple[str, ...]] = {
    # `GET /carte/contexte`
    "CarteContexteOut": (
        "etude",
        "json_etude",
        "lien_admin",
        "permissions",
        "incoherences",
        "correction",
        "documents",
        "message",
    ),
    "EtudeOut": ("id", "numero", "type_contrat"),
    # §5.1.1 — bandeau d'incohérence : la carte affiche le message rédigé par le serveur.
    "IncoherenceOut": ("id", "nature", "message"),
    # Correction proposée sous le bandeau : l'action choisit la route, le libellé le bouton.
    "CorrectionOut": ("action", "libelle"),
    # HUB-04 — fraîcheur affichée en en-tête : date **et** provenance (MET-08).
    "EtudeJsonOut": ("fraicheur", "payload"),
    "FraicheurOut": ("sync_at", "sync_source", "perimee"),
    # HUB-03 — intervenants, lus dans le JSON d'étude (NFR-05 : rien d'autre que l'identifiant).
    "EtudeJsonV1": ("personnes",),
    "Personnes": ("intervenants",),
    "Personne": ("hubspot_contact_id",),
    # Documents embarqués dans `GET /carte/contexte` (et servis par `GET /carte/documents`,
    # repli d'une carte déployée avant le backend) — HUB-01 (contractuels + autres) et HUB-02.
    "CarteDocumentsOut": ("contractuels", "tresorerie", "autres", "total", "message"),
    "DocumentOut": ("id", "nom_fichier", "statut", "lien_drive", "type_code"),
    # AUTH-05 — lien de connexion rendu à l'écran de liage.
    "CarteLiageOut": ("url_liage",),
}

#: Codes d'erreur sur lesquels la carte branche un écran dédié (`components/erreurs.tsx`).
#: Ils sont recopiés littéralement dans `api/types.ts` : ce sont des chaînes des deux côtés.
CODES_AFFICHES = (
    CODE_ACCOUNT_LINK_REQUIRED,
    CODE_ACCOUNT_DISABLED,
    CODE_ACCOUNT_ALUMNI,
    CODE_FORBIDDEN,
    CODE_UNAUTHENTICATED,
    CODE_INVALID_DEAL_NAME,
    CODE_STUDY_NUMBER_MISMATCH,
    CODE_EXTERNAL_SERVICE_UNAVAILABLE,
    CODE_NOT_FOUND,
    CODE_NOT_IMPLEMENTED,
    CODE_INVALID_CONTRACT_TYPE,
    CODE_CONTRACT_TYPE_MISMATCH,
    CODE_STUDY_IDENTIFIER_TAKEN,
    CODE_STUDY_ALREADY_EXISTS,
    CODE_FRAMEWORK_AGREEMENT_UNRESOLVED,
)


@pytest.fixture
def openapi(application: FastAPI) -> dict[str, Any]:
    """Contrat réellement servi — pas une copie, pas une intention."""
    return application.openapi()


@pytest.mark.parametrize(("chemin", "methode"), ROUTES_CARTE, ids=[r[0] for r in ROUTES_CARTE])
def test_les_routes_de_la_carte_existent(openapi, chemin: str, methode: str) -> None:
    """Une route renommée casse la carte en silence : elle construit ses URL par chaînes."""
    assert methode in openapi["paths"].get(chemin, {}), f"{methode.upper()} {chemin} absent"


@pytest.mark.parametrize("schema", sorted(CHAMPS_LUS), ids=sorted(CHAMPS_LUS))
def test_les_champs_lus_par_la_carte_sont_servis(openapi, schema: str) -> None:
    """Chaque champ lu par `api/types.ts` existe dans le contrat servi."""
    composants = openapi["components"]["schemas"]
    assert schema in composants, f"schéma {schema} absent du contrat"

    proprietes = set(composants[schema].get("properties", {}))
    manquants = sorted(set(CHAMPS_LUS[schema]) - proprietes)
    assert not manquants, f"{schema} : champs lus par la carte et absents du contrat : {manquants}"


def test_les_codes_d_erreur_affiches_par_la_carte_existent() -> None:
    """Les codes branchés par la carte restent des constantes du backend.

    La carte ne branche jamais sur un message — seulement sur `error.code` (`ARCHITECTURE.md`
    §3.3). Ce test vaut donc pour l'ensemble de ses écrans d'erreur.
    """
    assert all(isinstance(code, str) and code for code in CODES_AFFICHES)
    assert len(set(CODES_AFFICHES)) == len(CODES_AFFICHES)
