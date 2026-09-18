"""JSON d'étude — schéma Pydantic **versionné** (MET-06, MET-07, MET-11, cahier §5.4).

Point d'entrée unique du schéma d'étude. Le reste du code ne doit connaître que trois
symboles : `SCHEMA_VERSION_COURANTE`, `valider_payload()` et `recalculer()`.

`v1` est le schéma **normatif** ; l'exemple JSON du cahier §5.4.1 est illustratif.

------------------------------------------------------------------------------------------
Procédure de migration de version de schéma (exigée par MET-07)
------------------------------------------------------------------------------------------

Chaque document persisté porte sa `schema_version`, dénormalisée dans la colonne
`etudes_json.schema_version` (`DATABASE.md` §4.2) précisément pour qu'une migration puisse
cibler les lignes concernées sans parcourir tous les payloads.

**Ce qui reste dans la version publiée, ce qui impose une nouvelle version.** Le critère est
unique : *tout payload déjà écrit dans la version N doit rester lisible par le module N.*

- **Ajout optionnel avec valeur par défaut** (champ `X | None = None`, bloc
  `Field(default_factory=…)`) : reste **dans la version N**, en modifiant son module en place.
  Les payloads écrits avant l'ajout se relisent, le nouveau champ prenant son défaut ; la
  réécriture suivante le matérialise. C'est ainsi que `etude.type_contrat`, `etude.titre` et le
  bloc `transaction` ont rejoint la v1 (preuve : `test_met07_un_json_v1_d_avant_les_ajouts_*`).
- **Changement cassant** — champ rendu requis, suppression, renommage, resserrement d'un type
  ou d'une contrainte (motif, borne, `Literal` réduit), changement de sens d'un champ — :
  **nouvelle version N+1**, selon la procédure ci-dessous. Garde-fou :
  `test_met07_les_champs_requis_de_la_v1_publiee_sont_figes`.
- ⚠️ **Retour arrière du code non supporté après un ajout.** `extra="forbid"` rejette toute clé
  inconnue : un code antérieur à l'ajout ne relirait plus les payloads réécrits depuis — il y
  trouverait la nouvelle clé et répondrait `json_schema_invalid`. Revenir à une version de code
  antérieure suppose donc de retirer d'abord ces clés des payloads (migration de données
  écrite pour l'occasion), ou de ne revenir qu'à un code qui les connaît déjà.

Passer de la version N à N+1 :

1. **Créer `vN_plus_1.py`** en copiant le module de la version N, et l'y modifier. On ne
   modifie **jamais** un module de version déjà publiée de façon cassante : des payloads en
   base s'appuient dessus, et une relecture doit rester possible (seuls les ajouts optionnels
   ci-dessus y sont admis).
2. **Écrire la fonction de conversion** `migrer_vN_vers_vN_plus_1(payload: dict) -> dict`
   dans le nouveau module. Elle est pure et testable, sans accès base.
3. **Enregistrer la version** dans `SCHEMAS_PAR_VERSION` ci-dessous et porter
   `SCHEMA_VERSION_COURANTE` à N+1.
4. **Migration Alembic de données** : pour chaque ligne de `etudes_json` en version N,
   appliquer la conversion, revalider avec le schéma N+1, réécrire `payload` **et**
   `schema_version`. Migration réversible (`downgrade` = conversion inverse) ou impossibilité
   documentée dans la migration (`DATABASE.md` §8).
5. **Mettre à jour `DATABASE.md`** (§8 et historique) dans le même commit.
6. **Le type de réponse de l'API** (`schemas/etude.py::EtudeJsonOut.payload`) désigne le
   modèle courant : le porter à N+1 régénère `openapi.gen.ts` et fait apparaître les
   changements comme des erreurs de compilation côté front (§8), pas comme des `undefined`
   au runtime.

Tant que l'étape 4 n'a pas été jouée sur un environnement, `valider_payload()` continue de
relire les payloads en version N avec le schéma N : aucune lecture ne casse pendant la
fenêtre de migration.
"""

from __future__ import annotations

from typing import Any, Final

from pydantic import BaseModel, ValidationError

from app.core.errors import CODE_JSON_SCHEMA_INVALID, AppError
from app.schemas.etude_json.v1 import (
    DateISO,
    Dates,
    ElementClient,
    EtudeJsonV1,
    EtudeRef,
    Livrable,
    Personne,
    Personnes,
    Phase,
    SyncMeta,
    SyncSource,
    Synthese,
    Taux,
    Totaux,
    Transaction,
    appliquer_calculs,
    arrondir_montant,
)

#: Version utilisée pour **écrire** tout nouveau document (MET-07).
SCHEMA_VERSION_COURANTE: Final[int] = 1

#: Toutes les versions **relisibles**. Une version publiée n'en sort jamais : des payloads
#: en base en dépendent tant que la migration de données (étape 4 ci-dessus) n'a pas tourné.
SCHEMAS_PAR_VERSION: Final[dict[int, type[BaseModel]]] = {1: EtudeJsonV1}

#: Nombre maximal d'erreurs de validation détaillées renvoyées au client. Au-delà, la liste
#: n'aide plus personne et alourdit la réponse.
_ERREURS_MAX: Final[int] = 20


def _erreur_schema(message: str, **details: Any) -> AppError:
    """`json_schema_invalid` (422) — MET-07 : tout rejet est explicite."""
    return AppError(CODE_JSON_SCHEMA_INVALID, message, 422, details=details)


def _assainir_erreurs(exc: ValidationError) -> list[dict[str, str]]:
    """Traduit les erreurs Pydantic en détails **sans valeurs saisies**.

    Même politique que `core/errors.py` pour `RequestValidationError` : on garde `loc`,
    `type` et `msg`, on jette `input` et `ctx`. Une erreur de validation ne doit pas
    renvoyer au client — ni écrire dans les journaux — la donnée qui l'a provoquée, qui
    peut contenir n'importe quoi.
    """
    details: list[dict[str, str]] = []
    for erreur in exc.errors()[:_ERREURS_MAX]:
        chemin = ".".join(str(element) for element in erreur.get("loc", ()))
        details.append(
            {
                "champ": chemin or "(racine)",
                "type": str(erreur.get("type", "")),
                "message": str(erreur.get("msg", "")),
            }
        )
    return details


def version_du_payload(payload: Any) -> int:
    """Version déclarée par le payload, ou la version courante à défaut.

    Un payload sans `schema_version` est traité comme courant : l'éditeur JSON de l'admin
    peut ainsi soumettre un document neuf sans avoir à connaître le numéro de version, que
    le serveur réécrit de toute façon.
    """
    if isinstance(payload, dict):
        declaree = payload.get("schema_version")
        if isinstance(declaree, int) and not isinstance(declaree, bool):
            return declaree
    return SCHEMA_VERSION_COURANTE


def valider_payload(payload: Any, *, version: int | None = None) -> EtudeJsonV1:
    """Valide un JSON d'étude et retourne le modèle **avec ses champs recalculés**.

    C'est LE point de passage obligé de toute écriture (DATA-01 : aucune écriture ne peut
    contourner la validation via l'API) et de toute relecture typée.

    - `version` force le schéma de lecture (relecture d'un document ancien) ; à défaut,
      la version déclarée par le payload, sinon `SCHEMA_VERSION_COURANTE`.
    - Rejet explicite → `AppError("json_schema_invalid", 422)` (MET-07), détails assainis.
    - Le recalcul des champs calculés (MET-06) est appliqué par le modèle lui-même : ce
      qui sort d'ici est cohérent, quoi qu'ait envoyé l'appelant.
    """
    if not isinstance(payload, dict):
        raise _erreur_schema(
            "Le JSON d'étude doit être un objet.",
            type_recu=type(payload).__name__,
        )

    version_cible = version if version is not None else version_du_payload(payload)
    modele = SCHEMAS_PAR_VERSION.get(version_cible)
    if modele is None:
        raise _erreur_schema(
            f"Version de schéma de JSON d'étude inconnue : {version_cible}.",
            schema_version=version_cible,
            versions_supportees=sorted(SCHEMAS_PAR_VERSION),
        )

    try:
        valide = modele.model_validate(payload)
    except ValidationError as exc:
        raise _erreur_schema(
            "Le JSON d'étude est invalide : corrigez les champs signalés et réessayez.",
            schema_version=version_cible,
            erreurs=_assainir_erreurs(exc),
        ) from exc

    return valide  # type: ignore[return-value]


def recalculer(modele: EtudeJsonV1) -> EtudeJsonV1:
    """Réapplique les champs calculés (MET-06) et retourne le modèle.

    Redondant après `valider_payload()` — qui recalcule déjà — mais nécessaire dès qu'on
    modifie un modèle en mémoire (ajout d'une phase par la resynchronisation, par exemple)
    avant de le persister.
    """
    appliquer_calculs(modele)
    return modele


def payload_normalise(modele: EtudeJsonV1) -> dict[str, Any]:
    """Forme JSON persistable : dates en `AAAA-MM-JJ`, horodatages ISO 8601.

    `mode="json"` n'est pas cosmétique : c'est lui qui garantit que les dates arrivent en
    base sous la forme de chaînes ISO exploitables par les index d'expression de
    `DATABASE.md` §5.
    """
    return modele.model_dump(mode="json")


__all__ = [
    "SCHEMAS_PAR_VERSION",
    "SCHEMA_VERSION_COURANTE",
    "DateISO",
    "Dates",
    "ElementClient",
    "EtudeJsonV1",
    "EtudeRef",
    "Livrable",
    "Personne",
    "Personnes",
    "Phase",
    "SyncMeta",
    "SyncSource",
    "Synthese",
    "Taux",
    "Totaux",
    "Transaction",
    "arrondir_montant",
    "payload_normalise",
    "recalculer",
    "valider_payload",
    "version_du_payload",
]
