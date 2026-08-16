"""Client Google Drive — compte de service, **Drive partagé « ETIC Docs » uniquement**.

INT-03/04/05, NFR-03, NFR-07. Ce module :

- résout et crée l'arborescence imposée par INT-03 — `Etudes/ETUDE <numéro 4 chiffres>` et
  `Templates` — **dans le Drive partagé** identifié par `GOOGLE_SHARED_DRIVE_ID` ;
- téléverse **en flux** (`resumable`, par blocs) : aucun fichier n'est matérialisé en RAM, et
  **aucun contenu binaire ne transite vers PostgreSQL** (INT-04) ;
- borne chaque appel par le timeout et les retries communs (`EXTERNAL_TIMEOUT_SECONDS`,
  `EXTERNAL_MAX_RETRIES`) — les quotas Drive sont un risque identifié (§14.3) ;
- **minimise les appels** : les identifiants de dossiers résolus sont mis en cache mémoire, et les
  métadonnées de documents sont servies depuis PostgreSQL, pas depuis Drive (INT-04).

**Moindre privilège (INT-05, NFR-03) — configuration humaine à faire côté Google :**

- un **compte de service** dédié, **sans délégation à l'échelle du domaine** (une délégation lui
  donnerait accès au « My Drive » de chaque membre : c'est exactement ce qu'on refuse) ;
- ce compte est ajouté comme **membre du seul Drive partagé « ETIC Docs »** (rôle *Gestionnaire de
  contenu* : créer et lire, sans droit d'administration du Drive). Sa clé JSON est fournie par
  variable d'environnement (NFR-02) ;
- scope OAuth demandé : `https://www.googleapis.com/auth/drive`. Google n'offre **aucun** scope
  limité à un Drive partagé ; la limitation réelle est l'appartenance ci-dessus. `drive.file` ne
  conviendrait pas (il ne voit que les fichiers créés par l'application, donc pas les templates
  déposés par les membres — ADM-03).

Tous les appels posent `supportsAllDrives=True` / `includeItemsFromAllDrives=True` et
`corpora="drive"` + `driveId=…` : les recherches restent **confinées au Drive partagé**, jamais de
parcours de « My Drive ».
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Final

from app.integrations.base import (
    SERVICE_DRIVE,
    IntegrationError,
    max_retries_externe,
    parametre_configuration,
    timeout_externe,
)

#: Scope OAuth du compte de service (voir l'avertissement « moindre privilège » ci-dessus).
SCOPES_DRIVE: Final[tuple[str, ...]] = ("https://www.googleapis.com/auth/drive",)

MIME_DOSSIER: Final[str] = "application/vnd.google-apps.folder"

#: Arborescence imposée par INT-03. Le Drive partagé s'appelant lui-même « ETIC Docs », c'est lui
#: la racine : `ETIC Docs/Etudes/ETUDE 0421` = dossier `Etudes/ETUDE 0421` du Drive partagé.
#: Si l'arborescence cible vivait sous un dossier intermédiaire, passer son identifiant en
#: `racine_id` — aucune autre convention n'est devinée ici.
SOUS_DOSSIER_ETUDES: Final[str] = "Etudes"
SOUS_DOSSIER_TEMPLATES: Final[str] = "Templates"

#: Blocs de 5 Mio : compromis usuel entre nombre de requêtes et empreinte mémoire par téléversement.
TAILLE_BLOC_OCTETS: Final[int] = 5 * 1024 * 1024

#: Champs demandés à Drive — le strict nécessaire (moins de données, réponses plus légères).
_CHAMPS_FICHIER: Final[str] = "id, name, mimeType, webViewLink, size, parents, modifiedTime"

_MOTIF_NUMERO: Final[re.Pattern[str]] = re.compile(r"^\d{4}$")


@dataclass(frozen=True, slots=True)
class FichierDrive:
    """Métadonnées d'un fichier Drive — ce que PostgreSQL référence (INT-04), jamais le contenu."""

    id: str
    nom: str
    mime_type: str
    lien: str
    taille: int | None = None
    parents: tuple[str, ...] = ()
    modifie_le: str | None = None

    @classmethod
    def depuis_api(cls, brut: dict[str, Any]) -> FichierDrive:
        identifiant = str(brut.get("id", ""))
        taille = brut.get("size")
        return cls(
            id=identifiant,
            nom=str(brut.get("name", "")),
            mime_type=str(brut.get("mimeType", "")),
            lien=str(brut.get("webViewLink") or lien_fichier(identifiant)),
            taille=int(taille) if taille is not None else None,
            parents=tuple(brut.get("parents") or ()),
            modifie_le=brut.get("modifiedTime"),
        )


def lien_fichier(file_id: str) -> str:
    """Lien d'ouverture d'un fichier Drive, **calculé sans appel réseau** (INT-04, §14.3).

    `https://drive.google.com/open?id=…` redirige vers la bonne visionneuse quel que soit le type
    (PDF, Google Docs, Slides). Éviter un aller-retour `webViewLink` par document est ce qui rend
    l'explorateur (ADM-01) et la carte (HUB-01) insensibles aux quotas Drive.
    """
    return f"https://drive.google.com/open?id={file_id}"


def _echapper_q(valeur: str) -> str:
    """Échappe une valeur littérale du langage de requête Drive (`q=`)."""
    return valeur.replace("\\", "\\\\").replace("'", "\\'")


class DriveClient:
    """Accès au Drive partagé « ETIC Docs » (INT-03, INT-04, INT-05).

    Le client est réutilisable et sûr vis-à-vis des threads : `googleapiclient` s'appuie sur
    `httplib2`, dont les objets `Http` ne sont **pas** thread-safe ; un service est donc construit
    **par thread** de l'exécuteur (`asyncio.to_thread`).
    """

    def __init__(
        self,
        *,
        service_account_json: str | None = None,
        shared_drive_id: str | None = None,
        racine_id: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        self._identifiants_bruts = service_account_json or str(
            parametre_configuration("GOOGLE_SERVICE_ACCOUNT_JSON", "") or ""
        )
        self._drive_id = shared_drive_id or str(
            parametre_configuration("GOOGLE_SHARED_DRIVE_ID", "") or ""
        )
        # Par défaut, la racine de l'arborescence est le Drive partagé lui-même (voir ci-dessus).
        self._racine_id = racine_id or self._drive_id
        self._timeout = timeout_externe() if timeout is None else float(timeout)
        self._max_retries = max_retries_externe() if max_retries is None else int(max_retries)
        self._local = threading.local()
        self._cache_dossiers: dict[tuple[str, str], str] = {}
        self._verrou = asyncio.Lock()

    # ------------------------------------------------------------------ API publique

    async def dossier_etude(self, numero: str) -> str:
        """Identifiant du dossier `Etudes/ETUDE <numéro>`, **créé s'il n'existe pas** (INT-03).

        `numero` est le numéro d'étude à 4 chiffres dérivé du `dealname` (MET-13) ; il est validé
        en amont par `services/numero_etude.py`. Un numéro non conforme ici est un défaut de
        programmation, pas une erreur utilisateur : on lève `ValueError`, pas une erreur métier.
        """
        numero = str(numero).strip()
        if not _MOTIF_NUMERO.match(numero):
            raise ValueError(f"Numéro d'étude invalide (4 chiffres attendus) : {numero!r}")
        async with self._verrou:
            parent = await self._dossier(self._racine_id, SOUS_DOSSIER_ETUDES)
            return await self._dossier(parent, f"ETUDE {numero}")

    async def dossier_templates(self) -> str:
        """Identifiant du dossier `Templates`, créé s'il n'existe pas (INT-03, ADM-03)."""
        async with self._verrou:
            return await self._dossier(self._racine_id, SOUS_DOSSIER_TEMPLATES)

    async def televerser(
        self,
        *,
        dossier_id: str,
        nom: str,
        flux: BinaryIO,
        mime_type: str,
        description: str | None = None,
        taille_bloc: int = TAILLE_BLOC_OCTETS,
    ) -> FichierDrive:
        """Téléverse un fichier **en flux** dans un dossier du Drive partagé (ADM-02, INT-04).

        `flux` est lu par blocs (`resumable`) : un PDF de 200 Mio ne devient jamais un `bytes` en
        mémoire, et son contenu ne touche jamais PostgreSQL.
        """
        media_upload, http_error = _charger_google()
        media = media_upload(flux, mimetype=mime_type, chunksize=taille_bloc, resumable=True)
        corps: dict[str, Any] = {"name": nom, "parents": [dossier_id]}
        if description:
            corps["description"] = description

        def _executer() -> dict[str, Any]:
            requete = (
                self._service()
                .files()
                .create(
                    body=corps,
                    media_body=media,
                    fields=_CHAMPS_FICHIER,
                    supportsAllDrives=True,
                )
            )
            reponse = None
            while reponse is None:
                _, reponse = requete.next_chunk(num_retries=self._max_retries)
            return reponse

        brut = await self._appeler(_executer, http_error, f"televerser {nom}")
        return FichierDrive.depuis_api(brut)

    async def televerser_dans_etude(
        self, numero: str, *, nom: str, flux: BinaryIO, mime_type: str
    ) -> FichierDrive:
        """Raccourci d'ADM-02 : dépose le fichier dans `Etudes/ETUDE <numéro>` (INT-03)."""
        dossier_id = await self.dossier_etude(numero)
        return await self.televerser(dossier_id=dossier_id, nom=nom, flux=flux, mime_type=mime_type)

    async def lister(
        self, *, dossier_id: str, mime_type: str | None = None, limite: int = 200
    ) -> list[FichierDrive]:
        """Liste les fichiers d'un dossier du Drive partagé.

        Réservé aux cas où Drive fait autorité (choix d'un template, ADM-03). L'explorateur de
        documents (ADM-01) lit PostgreSQL, pas Drive : les métadonnées y vivent (INT-04, §14.3).
        """
        clauses = [f"'{_echapper_q(dossier_id)}' in parents", "trashed = false"]
        if mime_type:
            clauses.append(f"mimeType = '{_echapper_q(mime_type)}'")
        requete = " and ".join(clauses)
        _, http_error = _charger_google()

        fichiers: list[FichierDrive] = []
        jeton: str | None = None
        while len(fichiers) < limite:
            page_size = min(100, limite - len(fichiers))

            def _executer(jeton: str | None = jeton, page_size: int = page_size) -> dict[str, Any]:
                return (
                    self._service()
                    .files()
                    .list(
                        q=requete,
                        corpora="drive",
                        driveId=self._drive_id,
                        includeItemsFromAllDrives=True,
                        supportsAllDrives=True,
                        pageSize=page_size,
                        pageToken=jeton,
                        orderBy="name",
                        fields=f"nextPageToken, files({_CHAMPS_FICHIER})",
                    )
                    .execute(num_retries=self._max_retries)
                )

            page = await self._appeler(_executer, http_error, f"lister {dossier_id}")
            fichiers.extend(FichierDrive.depuis_api(f) for f in page.get("files") or [])
            jeton = page.get("nextPageToken")
            if not jeton:
                break
        return fichiers

    def lien_fichier(self, file_id: str) -> str:
        """Voir `lien_fichier` (module) — exposé aussi sur le client pour l'ergonomie d'appel."""
        return lien_fichier(file_id)

    # ------------------------------------------------------------------ interne

    async def _dossier(self, parent_id: str, nom: str) -> str:
        """Résout un sous-dossier par son nom, le crée s'il est absent (INT-03), et le mémorise."""
        cle = (parent_id, nom)
        if cle in self._cache_dossiers:
            return self._cache_dossiers[cle]

        _, http_error = _charger_google()
        requete = (
            f"'{_echapper_q(parent_id)}' in parents and name = '{_echapper_q(nom)}' "
            f"and mimeType = '{MIME_DOSSIER}' and trashed = false"
        )

        def _chercher() -> dict[str, Any]:
            return (
                self._service()
                .files()
                .list(
                    q=requete,
                    corpora="drive",
                    driveId=self._drive_id,
                    includeItemsFromAllDrives=True,
                    supportsAllDrives=True,
                    pageSize=1,
                    fields="files(id, name)",
                )
                .execute(num_retries=self._max_retries)
            )

        page = await self._appeler(_chercher, http_error, f"resoudre dossier {nom}")
        existants = page.get("files") or []
        if existants:
            identifiant = str(existants[0]["id"])
            self._cache_dossiers[cle] = identifiant
            return identifiant

        def _creer() -> dict[str, Any]:
            return (
                self._service()
                .files()
                .create(
                    body={"name": nom, "mimeType": MIME_DOSSIER, "parents": [parent_id]},
                    fields="id, name",
                    supportsAllDrives=True,
                )
                .execute(num_retries=self._max_retries)
            )

        cree = await self._appeler(_creer, http_error, f"creer dossier {nom}")
        identifiant = str(cree["id"])
        self._cache_dossiers[cle] = identifiant
        return identifiant

    def _service(self) -> Any:
        """Service Drive **propre au thread courant** (`httplib2` n'est pas thread-safe)."""
        service = getattr(self._local, "service", None)
        if service is None:
            service = self._construire_service()
            self._local.service = service
        return service

    def _construire_service(self) -> Any:
        import google_auth_httplib2
        import httplib2
        from google.oauth2 import service_account
        from googleapiclient.discovery import build

        identifiants = service_account.Credentials.from_service_account_info(
            self._identifiants_service_account(), scopes=list(SCOPES_DRIVE)
        )
        # Le timeout est posé sur le transport : `googleapiclient` n'en propose pas d'autre point
        # d'entrée, et un appel Drive sans timeout violerait NFR-07 au même titre qu'un appel HTTP.
        transport = google_auth_httplib2.AuthorizedHttp(
            identifiants, http=httplib2.Http(timeout=self._timeout)
        )
        return build("drive", "v3", http=transport, cache_discovery=False)

    def _identifiants_service_account(self) -> dict[str, Any]:
        """Accepte le JSON en clair **ou** un chemin de fichier — les deux usages existent en prod.

        Le contenu n'est jamais journalisé : il porte une clé privée (NFR-02).
        """
        brut = self._identifiants_bruts.strip()
        if not brut:
            raise IntegrationError(
                SERVICE_DRIVE,
                "configuration_absente",
                "GOOGLE_SERVICE_ACCOUNT_JSON n'est pas configuré.",
            )
        if brut.startswith("{"):
            return json.loads(brut)
        chemin = Path(brut)
        if not chemin.is_file():
            raise IntegrationError(
                SERVICE_DRIVE,
                "configuration_invalide",
                "GOOGLE_SERVICE_ACCOUNT_JSON n'est ni un JSON ni un chemin de fichier lisible.",
            )
        return json.loads(chemin.read_text(encoding="utf-8"))

    async def _appeler(self, fonction: Any, http_error: Any, libelle: str) -> Any:
        """Exécute un appel Drive bloquant hors de la boucle et traduit toute panne (NFR-06).

        `googleapiclient` rejoue lui-même `429` et `5xx` avec backoff + jitter via `num_retries` :
        la politique de NFR-07 est donc respectée sans réimplémenter un second étage de retries.
        """
        try:
            return await asyncio.to_thread(fonction)
        except http_error as exc:  # googleapiclient.errors.HttpError
            status = getattr(getattr(exc, "resp", None), "status", None)
            raise IntegrationError(
                SERVICE_DRIVE,
                f"http_{status}" if status else "http_error",
                f"Échec Drive ({libelle}).",
                status,
            ) from exc
        except (TimeoutError, OSError) as exc:
            raise IntegrationError(
                SERVICE_DRIVE, "timeout", f"Délai dépassé ou erreur réseau Drive ({libelle})."
            ) from exc


def _charger_google() -> tuple[Any, Any]:
    """Importe les dépendances Google à l'usage.

    Import différé volontaire : `googleapiclient` est lourd, et un module qui ne touche pas au
    Drive (annuaire, HubSpot, tests unitaires du socle) ne doit pas payer son import.
    """
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaIoBaseUpload

    return MediaIoBaseUpload, HttpError
