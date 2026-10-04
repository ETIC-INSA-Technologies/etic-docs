"""JSON d'étude — schéma Pydantic **versionné** (MET-06, MET-07, MET-11, cahier §5.4).

Point d'entrée unique du schéma d'étude. Le reste du code ne doit connaître que trois
symboles : `SCHEMA_VERSION_COURANTE`, `valider_payload()` et `payload_normalise()`.

`v2` est le schéma **normatif** ; l'exemple JSON du cahier §5.4.1 est illustratif.

------------------------------------------------------------------------------------------
Procédure de migration de version de schéma (exigée par MET-07)
------------------------------------------------------------------------------------------

Chaque document persisté porte sa `schema_version`, dénormalisée dans la colonne
`etudes_json.schema_version` (`DATABASE.md` §4.2) précisément pour qu'une migration puisse
cibler les lignes concernées sans parcourir tous les payloads.

**Le paquet ne connaît qu'une version : la courante.** Une version remplacée est convertie
**une fois**, par une migration de base, puis plus aucun code ne la relit (MET-07, règle du
dépôt : pas de code de compatibilité). Conséquence directe, à tenir au déploiement : tant que
la migration n'a pas tourné, une ligne restée dans l'ancienne version est refusée à la lecture
par un `json_schema_invalid` explicite (« version de schéma inconnue »). La migration est donc
un **prérequis de mise en service**, pas une opération de fond différable.

**Ce qui reste dans la version publiée, ce qui impose une nouvelle version.** Le critère est
unique : *tout payload déjà écrit dans la version N doit rester lisible par le module N.*

- **Ajout optionnel avec valeur par défaut** (champ `X | None = None`, bloc
  `Field(default_factory=…)`) : reste **dans la version N**, en modifiant son module en place.
  Les payloads écrits avant l'ajout se relisent, le nouveau champ prenant son défaut ; la
  réécriture suivante le matérialise. C'est ainsi que `etude.type_contrat`, `etude.titre` et le
  bloc `transaction` avaient rejoint la v1.
- **Changement cassant** — champ rendu requis, suppression, renommage, resserrement d'un type
  ou d'une contrainte (motif, borne, `Literal` réduit), changement de sens d'un champ — :
  **nouvelle version N+1**, selon la procédure ci-dessous. Garde-fou :
  `test_met07_les_champs_requis_de_la_v2_publiee_sont_figes`.
- ⚠️ **Retour arrière du code non supporté après un ajout.** `extra="forbid"` rejette toute clé
  inconnue : un code antérieur à l'ajout ne relirait plus les payloads réécrits depuis — il y
  trouverait la nouvelle clé et répondrait `json_schema_invalid`. Revenir à une version de code
  antérieure suppose donc de retirer d'abord ces clés des payloads (migration de données
  écrite pour l'occasion), ou de ne revenir qu'à un code qui les connaît déjà.

Passer de la version N à N+1 :

1. **Renommer `vN.py` en `vN_plus_1.py`** et l'y modifier. Le module de l'ancienne version ne
   survit pas : aucun payload ne restera dans cette version une fois la migration jouée, et un
   module que personne ne lit finirait par diverger sans que rien ne le signale.
2. **Écrire la fonction de conversion dans la migration Alembic**, pas dans le paquet : elle
   est un **instantané** du passage de N à N+1, comme les tables décrites dans les migrations
   (`DATABASE.md` §8). La placer ici la ferait disparaître au passage suivant, et
   `alembic upgrade head` sur une base neuve échouerait à l'import. Elle est pure — aucun accès
   base, aucun import de `app.*` — et testée à ce titre (`test_etude_json_migration.py`, qui
   charge le module de migration et revalide sa sortie avec le schéma N+1).
3. **Porter `SCHEMA_VERSION_COURANTE` à N+1** et n'enregistrer que ce schéma dans
   `SCHEMAS_PAR_VERSION`.
4. **Migration Alembic de données** : pour chaque ligne de `etudes_json` en version N,
   appliquer la conversion et réécrire `payload` **et** `schema_version`. Migration réversible
   (`downgrade` = conversion inverse) ou impossibilité documentée dans la migration
   (`DATABASE.md` §8).
5. **Mettre à jour `DATABASE.md`** (§8 et historique) dans le même lot de modifications.
6. **Le type de réponse de l'API** (`schemas/etude.py::EtudeJsonOut.payload`) désigne le
   modèle courant : le porter à N+1 régénère `openapi.gen.ts` et fait apparaître les
   changements comme des erreurs de compilation côté front (§8), pas comme des `undefined`
   au runtime.
"""

from __future__ import annotations

from typing import Any, Final

from pydantic import BaseModel, ValidationError

from app.core.errors import CODE_JSON_SCHEMA_INVALID, AppError
from app.schemas.etude_json.v2 import (
    DateISO,
    Dates,
    ElementClient,
    EtudeJsonV2,
    EtudeRef,
    FraisSaisis,
    Intervenant,
    IntervenantPhase,
    JehIntervenant,
    Livrable,
    Personne,
    Personnes,
    Phasage,
    Phase,
    SyncMeta,
    SyncSource,
    Synthese,
    Totaux,
    Transaction,
    arrondir_montant,
)

#: Version utilisée pour **écrire** tout nouveau document (MET-07).
SCHEMA_VERSION_COURANTE: Final[int] = 2

#: Versions **relisibles** — la courante, et elle seule. Les payloads en version 1 ont été
#: convertis une fois par la migration `0010` (§5.4.3) ; une ligne qui y serait restée est
#: refusée explicitement plutôt que relue par un schéma qui n'est plus le sien.
SCHEMAS_PAR_VERSION: Final[dict[int, type[BaseModel]]] = {SCHEMA_VERSION_COURANTE: EtudeJsonV2}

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


def valider_payload(payload: Any, *, version: int | None = None) -> EtudeJsonV2:
    """Valide un JSON d'étude et retourne le modèle **avec ses champs recalculés**.

    C'est LE point de passage obligé de toute écriture (DATA-01 : aucune écriture ne peut
    contourner la validation via l'API) et de toute relecture typée.

    - `version` force le schéma de lecture (relecture d'une ligne dont la colonne
      `schema_version` fait foi) ; à défaut, la version déclarée par le payload, sinon
      `SCHEMA_VERSION_COURANTE`.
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


def payload_normalise(modele: EtudeJsonV2) -> dict[str, Any]:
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
    "EtudeJsonV2",
    "EtudeRef",
    "FraisSaisis",
    "Intervenant",
    "IntervenantPhase",
    "JehIntervenant",
    "Livrable",
    "Personne",
    "Personnes",
    "Phasage",
    "Phase",
    "SyncMeta",
    "SyncSource",
    "Synthese",
    "Totaux",
    "Transaction",
    "arrondir_montant",
    "payload_normalise",
    "valider_payload",
    "version_du_payload",
]
