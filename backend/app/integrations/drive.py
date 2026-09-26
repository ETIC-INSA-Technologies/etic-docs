"""Client Google Drive — compte de service, **Drive partagé « ETIC Docs » uniquement**.

INT-03/04/05, NFR-03, NFR-07. Ce module :

- résout et crée l'arborescence imposée par INT-03 et le cahier §5.1.1 —
  `Etudes/<identifiant> - <type>`, `Etudes/<identifiant> - <type>/Intervenants/<Prénom Nom>` et
  `Templates` — **dans le Drive partagé** identifié par `GOOGLE_SHARED_DRIVE_ID`, sous le dossier
  `GOOGLE_DRIVE_ROOT_FOLDER_ID` si cette variable est renseignée (elle confine aujourd'hui toutes
  les écritures dans « ETIC Docs TEMPORARY ») et à la racine du Drive partagé sinon ;
- téléverse **en flux** (`resumable`, par blocs) : aucun fichier n'est matérialisé en RAM, et
  **aucun contenu binaire ne transite vers PostgreSQL** (INT-04) ;
- borne chaque appel par le timeout et les retries communs (`EXTERNAL_TIMEOUT_SECONDS`,
  `EXTERNAL_MAX_RETRIES`) — les quotas Drive sont un risque identifié (§14.3) ;
- **minimise les appels** : les identifiants de dossiers résolus sont mis en cache mémoire, et les
  métadonnées de documents sont servies depuis PostgreSQL, pas depuis Drive (INT-04). Ce cache et
  le verrou de création de dossiers n'ont d'effet que sur un client **partagé par le processus** :
  `client_drive_partage()`, et non un `DriveClient()` neuf par requête.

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
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Final
from urllib.parse import quote

from app.core.config import get_settings
from app.core.constants import (
    MOTIF_NUMERO_BC,
    MOTIF_NUMERO_CONVENTION,
    TYPE_CONTRAT_BC,
    TYPES_CONTRAT,
)
from app.integrations.base import (
    SERVICE_DRIVE,
    IntegrationError,
    max_retries_externe,
    timeout_externe,
)

logger = logging.getLogger(__name__)

#: Scope OAuth du compte de service (voir l'avertissement « moindre privilège » ci-dessus).
SCOPES_DRIVE: Final[tuple[str, ...]] = ("https://www.googleapis.com/auth/drive",)

MIME_DOSSIER: Final[str] = "application/vnd.google-apps.folder"

#: Forme publique et universelle d'un lien Drive : `open?id=` redirige vers le bon visualiseur
#: quel que soit le type, là où `file/d/<id>/view` ne convient qu'aux fichiers binaires.
BASE_LIEN_DRIVE: Final[str] = "https://drive.google.com/open?id="

#: Arborescence imposée par INT-03. Sa racine est le dossier `GOOGLE_DRIVE_ROOT_FOLDER_ID` s'il est
#: configuré, sinon le Drive partagé lui-même — qui s'appelant « ETIC Docs », donne
#: `ETIC Docs/Etudes/3732 - CE` = dossier `Etudes/3732 - CE` du Drive partagé. Les deux niveaux
#: ci-dessous sont créés sous cette racine, quelle qu'elle soit ; aucune autre convention n'est
#: devinée ici.
SOUS_DOSSIER_ETUDES: Final[str] = "Etudes"
SOUS_DOSSIER_TEMPLATES: Final[str] = "Templates"
#: Niveau intermédiaire des documents intervenants (INT-03) :
#: `Etudes/<identifiant> - <type>/Intervenants/<Prénom Nom>`.
SOUS_DOSSIER_INTERVENANTS: Final[str] = "Intervenants"

#: Blocs de 5 Mio : compromis usuel entre nombre de requêtes et empreinte mémoire par téléversement.
TAILLE_BLOC_OCTETS: Final[int] = 5 * 1024 * 1024

#: Champs demandés à Drive — le strict nécessaire (moins de données, réponses plus légères).
_CHAMPS_FICHIER: Final[str] = "id, name, mimeType, parents"


@dataclass(frozen=True, slots=True)
class FichierDrive:
    """Métadonnées d'un fichier Drive — ce que PostgreSQL référence (INT-04), jamais le contenu."""

    id: str
    nom: str
    mime_type: str
    parents: tuple[str, ...] = ()
    #: Fichier mis à la corbeille : toujours lisible par son identifiant, mais plus utilisable.
    corbeille: bool = False

    @classmethod
    def depuis_api(cls, brut: dict[str, Any]) -> FichierDrive:
        return cls(
            id=str(brut.get("id", "")),
            nom=str(brut.get("name", "")),
            mime_type=str(brut.get("mimeType", "")),
            parents=tuple(brut.get("parents") or ()),
            corbeille=bool(brut.get("trashed", False)),
        )


def lien_fichier(file_id: str) -> str:
    """Lien d'ouverture d'un fichier Drive, **calculé sans appel réseau** (INT-04, §14.3).

    `https://drive.google.com/open?id=…` redirige vers la bonne visionneuse quel que soit le type
    (PDF, Google Docs, Slides). Éviter un aller-retour `webViewLink` par document est ce qui rend
    l'explorateur (ADM-01) et la carte (HUB-01) insensibles aux quotas Drive.

    **Implémentation unique** du lien Drive dans tout le dépôt : `services/documents.py` délègue
    ici plutôt que de reconstruire la même URL avec ses propres règles d'échappement.
    """
    return f"{BASE_LIEN_DRIVE}{quote(str(file_id), safe='')}"


def nom_dossier_etude(numero: str, type_contrat: str) -> str:
    """Nom du dossier Drive d'une étude (cahier §5.1.1) : `3732 - CE`, `4117 - CC`, `41171 - BC1`.

    L'identifiant ouvre toujours le nom : une recherche Drive sur « 41171 » retrouve le dossier
    quel que soit son type. Pour un BC, le suffixe reprend le numéro du bon de commande — les
    chiffres qui suivent les 4 de la convention cadre.

    `numero` et `type_contrat` viennent d'une étude déjà créée, donc dérivés en amont par
    `services/numero_etude.py`. Une valeur non conforme ici est un défaut de programmation, pas
    une saisie : on lève `ValueError`, pas une erreur métier.
    """
    numero = str(numero).strip()
    if type_contrat not in TYPES_CONTRAT:
        raise ValueError(f"Type de contrat inconnu : {type_contrat!r}")
    if type_contrat == TYPE_CONTRAT_BC:
        if not MOTIF_NUMERO_BC.match(numero):
            raise ValueError(f"Identifiant de bon de commande invalide : {numero!r}")
        return f"{numero} - BC{numero[4:]}"
    if not MOTIF_NUMERO_CONVENTION.match(numero):
        raise ValueError(f"Identifiant d'étude invalide (4 chiffres attendus) : {numero!r}")
    return f"{numero} - {type_contrat}"


def nom_dossier_intervenant(prenom: str | None, nom: str | None) -> str:
    """Nom du dossier Drive d'un intervenant (INT-03) : `Jeanne Martin`.

    Prénom et nom viennent de HubSpot et ne servent **qu'à nommer ce dossier** : ETIC Docs ne
    les persiste nulle part (MET-18, NFR-05). Les espaces multiples sont réduits et les
    caractères de contrôle écartés — un nom de dossier Drive tolère presque tout, mais un
    « Jeanne\\nMartin » rendrait le dossier irretrouvable à l'œil.

    `ValueError` si les deux champs sont vides : un dossier sans nom ne désigne personne, et
    déposer un récapitulatif de mission dans un « Intervenants/ » anonyme serait pire que
    refuser l'import. L'appelant traduit ce refus en erreur métier.
    """
    parties = [" ".join(str(champ or "").split()) for champ in (prenom, nom)]
    complet = " ".join(partie for partie in parties if partie)
    complet = "".join(caractere for caractere in complet if caractere.isprintable())
    if not complet:
        raise ValueError("Prénom et nom de l'intervenant absents : aucun dossier à nommer.")
    return complet


def _echapper_q(valeur: str) -> str:
    """Échappe une valeur littérale du langage de requête Drive (`q=`)."""
    return valeur.replace("\\", "\\\\").replace("'", "\\'")


class DriveClient:
    """Accès au Drive partagé « ETIC Docs » (INT-03, INT-04, INT-05).

    Le client est réutilisable et sûr vis-à-vis des threads : `googleapiclient` s'appuie sur
    `httplib2`, dont les objets `Http` ne sont **pas** thread-safe ; un service est donc construit
    **par thread** de l'exécuteur (`asyncio.to_thread`).

    En production, passer par `client_drive_partage()` : le cache de dossiers et le verrou sont
    portés par l'instance, et un client neuf par requête n'en garderait aucun effet. Instancier
    directement reste utile aux tests et aux configurations explicites.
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
        settings = get_settings()
        self._identifiants_bruts = service_account_json or settings.GOOGLE_SERVICE_ACCOUNT_JSON
        self._drive_id = shared_drive_id or settings.GOOGLE_SHARED_DRIVE_ID
        # Précédence : argument explicite, puis `GOOGLE_DRIVE_ROOT_FOLDER_ID`, puis — à défaut —
        # le Drive partagé lui-même (voir ci-dessus).
        self._racine_id = (
            racine_id or settings.GOOGLE_DRIVE_ROOT_FOLDER_ID.strip() or self._drive_id
        )
        self._timeout = timeout_externe() if timeout is None else float(timeout)
        self._max_retries = max_retries_externe() if max_retries is None else int(max_retries)
        self._local = threading.local()
        self._cache_dossiers: dict[tuple[str, str], str] = {}
        self._verrou = asyncio.Lock()

    # ------------------------------------------------------------------ API publique

    async def dossier_etude(self, numero: str, type_contrat: str) -> str:
        """Identifiant du dossier d'une étude, **créé s'il n'existe pas** (INT-03, §5.1.1).

        Dossiers **à plat** sous `Etudes`, nommés d'après l'identifiant : voir `nom_dossier_etude`.
        """
        nom = nom_dossier_etude(numero, type_contrat)
        async with self._verrou:
            parent = await self._dossier(self._racine_id, SOUS_DOSSIER_ETUDES)
            return await self._dossier(parent, nom)

    async def dossier_intervenant(
        self, numero: str, type_contrat: str, *, nom_intervenant: str
    ) -> str:
        """Identifiant du dossier d'un intervenant, **créé s'il n'existe pas** (INT-03).

        `Etudes/<identifiant> - <type>/Intervenants/<Prénom Nom>` : les quatre niveaux sont
        résolus ou créés sous **une seule** prise du verrou. `self._verrou` est un
        `asyncio.Lock`, donc **non réentrant** : appeler `dossier_etude()` d'ici se bloquerait
        sur lui-même — la chaîne est déroulée sur place, elle ne délègue pas.

        Aucun renommage automatique n'accompagne cette création : contrairement au dossier
        d'étude, dont l'ancien nom se redérive de la base (`renommer_dossier_etude`), le nom
        d'un intervenant n'est **stocké nulle part** (MET-18) — il n'y a pas d'ancien nom à
        chercher. Un contact renommé dans HubSpot reçoit donc un nouveau dossier au prochain
        import ; les documents déjà déposés restent désignés par leur identifiant Drive
        (INT-04) et restent ouvrables. Le regroupement, s'il est voulu, est manuel.
        """
        nom_etude = nom_dossier_etude(numero, type_contrat)
        async with self._verrou:
            etudes = await self._dossier(self._racine_id, SOUS_DOSSIER_ETUDES)
            etude = await self._dossier(etudes, nom_etude)
            intervenants = await self._dossier(etude, SOUS_DOSSIER_INTERVENANTS)
            return await self._dossier(intervenants, nom_intervenant)

    async def televerser_dans_intervenant(
        self,
        numero: str,
        type_contrat: str,
        *,
        nom_intervenant: str,
        nom: str,
        flux: BinaryIO,
        mime_type: str,
    ) -> FichierDrive:
        """Dépose un document intervenant dans son dossier (INT-03, MET-16, ADM-02)."""
        dossier_id = await self.dossier_intervenant(
            numero, type_contrat, nom_intervenant=nom_intervenant
        )
        return await self.televerser(dossier_id=dossier_id, nom=nom, flux=flux, mime_type=mime_type)

    async def renommer_dossier_etude(
        self, *, ancien_numero: str, ancien_type: str, nouveau_numero: str, nouveau_type: str
    ) -> str | None:
        """Renomme le dossier d'une étude alignée sur sa transaction HubSpot (§5.1.1).

        Le dossier est désigné par son nom (`3732 - CE`) : sans ce renommage, le premier import
        qui suit un alignement créerait un second dossier (`3732 - CC`, `3733 - CE`) à côté des
        documents déjà déposés. Rend l'identifiant du dossier renommé, ou `None` s'il n'y avait
        rien à renommer — aucun dossier à l'ancien nom (jamais d'import), ou un dossier au nouveau
        nom déjà présent, qu'on ne double pas d'un homonyme : ce cas est journalisé pour reprise
        manuelle.

        Le sous-arbre `Intervenants/<Prénom Nom>` suit le dossier renommé : il en est un enfant,
        et Drive ne déplace rien quand un parent change de nom.
        """
        ancien_nom = nom_dossier_etude(ancien_numero, ancien_type)
        nouveau_nom = nom_dossier_etude(nouveau_numero, nouveau_type)
        async with self._verrou:
            parent = await self._dossier(self._racine_id, SOUS_DOSSIER_ETUDES)
            dossier_id = await self._chercher_dossier(parent, ancien_nom)
            if dossier_id is None:
                return None
            if await self._chercher_dossier(parent, nouveau_nom) is not None:
                logger.warning(
                    "dossier d'étude non renommé : le nouveau nom existe déjà",
                    extra={"ancien_nom": ancien_nom, "nouveau_nom": nouveau_nom},
                )
                return None

            _, http_error = _charger_google()

            def _renommer() -> dict[str, Any]:
                return (
                    self._service()
                    .files()
                    .update(
                        fileId=dossier_id,
                        body={"name": nouveau_nom},
                        fields="id, name",
                        supportsAllDrives=True,
                    )
                    .execute(num_retries=self._max_retries)
                )

            await self._appeler(_renommer, http_error, f"renommer dossier {ancien_nom}")
            del self._cache_dossiers[(parent, ancien_nom)]
            self._cache_dossiers[(parent, nouveau_nom)] = dossier_id
            return dossier_id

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
        taille_bloc: int = TAILLE_BLOC_OCTETS,
    ) -> FichierDrive:
        """Téléverse un fichier **en flux** dans un dossier du Drive partagé (ADM-02, INT-04).

        `flux` est lu par blocs (`resumable`) : un PDF de 200 Mio ne devient jamais un `bytes` en
        mémoire, et son contenu ne touche jamais PostgreSQL.
        """
        media_upload, http_error = _charger_google()
        media = media_upload(flux, mimetype=mime_type, chunksize=taille_bloc, resumable=True)
        corps: dict[str, Any] = {"name": nom, "parents": [dossier_id]}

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

        brut = await self._appeler(_executer, http_error, "televerser un fichier")
        return FichierDrive.depuis_api(brut)

    async def televerser_dans_etude(
        self, numero: str, type_contrat: str, *, nom: str, flux: BinaryIO, mime_type: str
    ) -> FichierDrive:
        """Raccourci d'ADM-02 : dépose le fichier dans le dossier de l'étude (INT-03, §5.1.1)."""
        dossier_id = await self.dossier_etude(numero, type_contrat)
        return await self.televerser(dossier_id=dossier_id, nom=nom, flux=flux, mime_type=mime_type)

    async def lister(
        self, *, dossier_id: str, mime_type: str | None = None, limite: int = 200
    ) -> list[FichierDrive]:
        """Liste les fichiers d'un dossier du Drive partagé.

        Réservé aux cas où Drive fait autorité (choix d'un template, ADM-03). L'explorateur de
        documents (ADM-01) lit PostgreSQL, pas Drive : les métadonnées y vivent (INT-04, §14.3).

        TODO(Lot 2 — ADM-03, §8.3) : sans appelant dans l'application ; servira au choix du
        template d'un type parmi les fichiers de `ETIC Docs/Templates`.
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

    async def fichier(self, file_id: str) -> FichierDrive | None:
        """Métadonnées d'un fichier du Drive partagé par son identifiant, ou `None` (ADM-03).

        `None` sur `404` : identifiant faux, ou fichier hors de portée du compte de service —
        membre du **seul** Drive partagé (INT-05), il ne voit rien d'autre. C'est une réponse
        exploitable, pas une panne ; toute autre erreur reste une `IntegrationError`.
        """
        _, http_error = _charger_google()

        def _lire() -> dict[str, Any]:
            return (
                self._service()
                .files()
                .get(
                    fileId=file_id,
                    fields=f"{_CHAMPS_FICHIER}, trashed",
                    supportsAllDrives=True,
                )
                .execute(num_retries=self._max_retries)
            )

        try:
            brut = await self._appeler(_lire, http_error, "lire un fichier")
        except IntegrationError as exc:
            if exc.status == 404:
                return None
            raise
        return FichierDrive.depuis_api(brut)

    async def telecharger(self, file_id: str) -> bytes:
        """Contenu d'un fichier du Drive partagé, en mémoire (§5.6, PHA-05).

        Seul usage aujourd'hui : renvoyer au fournisseur d'IA le phasage déjà déposé, quand
        l'utilisateur ajoute un contexte complémentaire. Le contenu est rendu **en un bloc**,
        contrairement au téléversement qui, lui, est en flux : une API d'IA reçoit le document
        encodé dans le corps de sa requête, il doit y être entier de toute façon, et la taille
        est déjà bornée au dépôt.

        `get_media` rend le corps brut plutôt qu'un objet JSON : `googleapiclient` n'en fait
        aucun post-traitement, et ses rejeux internes s'appliquent comme partout ailleurs.
        """
        _, http_error = _charger_google()

        def _lire() -> bytes:
            return (
                self._service()
                .files()
                .get_media(fileId=file_id, supportsAllDrives=True)
                .execute(num_retries=self._max_retries)
            )

        contenu = await self._appeler(_lire, http_error, "télécharger un fichier")
        return bytes(contenu or b"")

    # ------------------------------------------------------------------ interne

    async def _dossier(self, parent_id: str, nom: str) -> str:
        """Résout un sous-dossier par son nom, le crée s'il est absent (INT-03), et le mémorise.

        **Deux limites assumées**, l'une et l'autre sans conséquence sur l'intégrité des données :

        - le cache n'est **pas invalidé** : un dossier mis à la corbeille reste mémorisé jusqu'au
          redémarrage du processus, et les téléversements suivants atterriraient dans un dossier
          supprimé. Mettre à la corbeille un dossier d'étude est un acte d'administration
          exceptionnel — l'invalider automatiquement supposerait de re-vérifier son existence à
          chaque import, c'est-à-dire de payer un appel Drive par document (§14.3) ;
        - le verrou est un `asyncio.Lock` **d'instance**, partagé par tout le processus via
          `client_drive_partage()`. Ce qu'il **garantit** : dans un worker, deux imports
          simultanés sur une étude dont le dossier n'existe pas encore n'en créent qu'un — le
          second attend, puis trouve le dossier en cache. Ce qu'il **ne garantit pas** : l'exclusion
          entre deux workers (processus uvicorn distincts), qui ont chacun leur client, leur cache
          et leur verrou ; deux imports tombant sur deux workers peuvent encore créer deux
          `0421 - CE` — Drive autorise les homonymes. Les documents restent référencés par leur
          identifiant de fichier (INT-04) : aucun n'est perdu, mais un dossier en double demande
          une reprise manuelle. Un verrou réparti (verrou consultatif PostgreSQL) serait la
          réponse ; il n'est pas justifié par le volume d'imports du Lot 1.
        """
        existant = await self._chercher_dossier(parent_id, nom)
        if existant is not None:
            return existant

        _, http_error = _charger_google()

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
        self._cache_dossiers[(parent_id, nom)] = identifiant
        return identifiant

    async def _chercher_dossier(self, parent_id: str, nom: str) -> str | None:
        """Sous-dossier existant par son nom, ou `None` — **ne crée rien**. Mémorisé s'il existe."""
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
        if not existants:
            return None
        identifiant = str(existants[0]["id"])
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

        try:
            identifiants = service_account.Credentials.from_service_account_info(
                self._identifiants_service_account(), scopes=list(SCOPES_DRIVE)
            )
        except ValueError as exc:
            # Clé privée illisible (`ValueError` nu de `cryptography`) ou champ manquant
            # (`MalformedError`, qui en dérive aussi) : une erreur de configuration du service
            # Drive, donc un `502 service=drive` (NFR-06) — pas un `500` anonyme. Le message
            # d'origine n'est pas repris : il pourrait citer un fragment de la clé (NFR-02).
            raise IntegrationError(
                SERVICE_DRIVE,
                "configuration_invalide",
                "GOOGLE_SERVICE_ACCOUNT_JSON ne décrit pas une clé de compte de service "
                f"exploitable ({type(exc).__name__}).",
            ) from exc
        # Le timeout est posé sur le transport : `googleapiclient` n'en propose pas d'autre point
        # d'entrée, et un appel Drive sans timeout violerait NFR-07 au même titre qu'un appel HTTP.
        transport = google_auth_httplib2.AuthorizedHttp(
            identifiants, http=httplib2.Http(timeout=self._timeout)
        )
        return build("drive", "v3", http=transport, cache_discovery=False)

    def _identifiants_service_account(self) -> dict[str, Any]:
        """Accepte le JSON en clair **ou** un chemin de fichier — les deux usages existent en prod.

        Le contenu n'est jamais journalisé : il porte une clé privée (NFR-02) — d'où le message
        d'erreur qui dit *que* le JSON est illisible sans jamais en citer un fragment.
        """
        brut = self._identifiants_bruts.strip()
        if not brut:
            raise IntegrationError(
                SERVICE_DRIVE,
                "configuration_absente",
                "GOOGLE_SERVICE_ACCOUNT_JSON n'est pas configuré.",
            )
        if brut.startswith("{"):
            return self._charger_json(brut, origine="la variable d'environnement")
        chemin = Path(brut)
        if not chemin.is_file():
            raise IntegrationError(
                SERVICE_DRIVE,
                "configuration_invalide",
                "GOOGLE_SERVICE_ACCOUNT_JSON n'est ni un JSON ni un chemin de fichier lisible.",
            )
        return self._charger_json(chemin.read_text(encoding="utf-8"), origine=str(chemin))

    @staticmethod
    def _charger_json(texte: str, *, origine: str) -> dict[str, Any]:
        """Décode la clé de service — un JSON malformé est une erreur de **configuration**.

        Sans cette enveloppe, un `GOOGLE_SERVICE_ACCOUNT_JSON` tronqué remonterait en
        `JSONDecodeError` donc en `500`, juste à côté de l'`IntegrationError` prévue pour ce cas.
        """
        try:
            charge = json.loads(texte)
        except ValueError as exc:
            raise IntegrationError(
                SERVICE_DRIVE,
                "configuration_invalide",
                f"GOOGLE_SERVICE_ACCOUNT_JSON n'est pas un JSON valide ({origine}).",
            ) from exc
        if not isinstance(charge, dict):
            raise IntegrationError(
                SERVICE_DRIVE,
                "configuration_invalide",
                f"GOOGLE_SERVICE_ACCOUNT_JSON n'est pas un objet JSON ({origine}).",
            )
        return charge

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
        except _erreurs_transport() as exc:
            # `httplib2.ServerNotFoundError` (échec DNS) et les erreurs de `google.auth`
            # (clé de service invalide, horloge décalée) ne dérivent ni d'`OSError` ni de
            # `TimeoutError` : sans elles, une panne de configuration sortirait en `500`.
            raise IntegrationError(
                SERVICE_DRIVE,
                "network_error",
                f"Échec de transport Drive ({libelle}) : {type(exc).__name__}.",
            ) from exc
        except (TimeoutError, OSError) as exc:
            raise IntegrationError(
                SERVICE_DRIVE, "timeout", f"Délai dépassé ou erreur réseau Drive ({libelle})."
            ) from exc


#: Client partagé par le processus — voir `client_drive_partage`.
_client_partage: DriveClient | None = None


def client_drive_partage() -> DriveClient:
    """Le client Drive **du processus**, créé au premier appel (INT-03, §14.3).

    Un client par processus, et non par requête : c'est lui qui porte le cache des dossiers
    résolus et le verrou qui sérialise leur création (voir `DriveClient._dossier` pour ce que
    ce verrou garantit, et ce qu'il ne garantit pas entre plusieurs workers). Paresseux : la
    configuration est lue au premier usage, pas à l'import du module.
    """
    global _client_partage
    if _client_partage is None:
        _client_partage = DriveClient()
    return _client_partage


def reinitialiser_client_drive() -> None:
    """Oublie le client partagé — entre deux tests (`ARCHITECTURE.md` §11).

    Indispensable à la suite : le verrou d'un client se lie à la boucle d'événements qui l'a
    utilisé, et chaque test en ouvre une nouvelle ; la configuration peut aussi changer.
    """
    global _client_partage
    _client_partage = None


def _erreurs_transport() -> tuple[type[BaseException], ...]:
    """Exceptions de transport Google à traduire en `IntegrationError` (NFR-06).

    Résolues à l'appel, et non à l'import : `googleapiclient` et ses dépendances sont importés
    à l'usage (voir `_charger_google`). Un import absent ne doit pas empêcher la traduction des
    autres. Un tuple vide est valide : `except ():` ne capte rien.
    """
    erreurs: list[type[BaseException]] = []
    try:
        import httplib2

        erreurs.append(httplib2.HttpLib2Error)
    except ImportError:  # pragma: no cover - dépendance présente en production
        pass
    try:
        from google.auth import exceptions as erreurs_google_auth

        erreurs.append(erreurs_google_auth.GoogleAuthError)
    except ImportError:  # pragma: no cover - dépendance présente en production
        pass
    return tuple(erreurs)


def _charger_google() -> tuple[Any, Any]:
    """Importe les dépendances Google à l'usage.

    Import différé volontaire : `googleapiclient` est lourd, et un module qui ne touche pas au
    Drive (annuaire, HubSpot, tests unitaires du socle) ne doit pas payer son import.
    """
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaIoBaseUpload

    return MediaIoBaseUpload, HttpError
