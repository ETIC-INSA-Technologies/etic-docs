"""Service Google Drive simulé — support des tests d'INT-03, INT-04 et ADM-02.

`googleapiclient` ne passe pas par `httpx` : `respx`, qui intercepte tout le reste du trafic
sortant, ne le voit pas. La simulation se place donc au niveau le plus bas possible, l'objet
`service` construit par `DriveClient._service`, pour que **tout le code du client** — langage
de requête `q`, `corpora`/`driveId`, création de dossier, téléversement par blocs, traduction
des erreurs — soit réellement exercé.

Ce qui est simulé est l'API Google, pas notre client : les tests qui s'appuient sur ce module
échoueraient si `DriveClient` cessait de poser `supportsAllDrives`, et c'est le but.
"""

from __future__ import annotations

import itertools
import json
import re
from typing import Any

_MOTIF_PARENT = re.compile(r"'([^']*)' in parents")
_MOTIF_NOM = re.compile(r"name = '([^']*)'")

MIME_DOSSIER = "application/vnd.google-apps.folder"

#: Clé de service **complète dans sa forme** mais à la clé privée illisible : le cas M8 — une
#: variable collée tronquée ou réencodée. Rien ne part sur le réseau : l'échec a lieu au
#: décodage de la clé, avant la construction du service.
CLE_PRIVEE_CORROMPUE = json.dumps(
    {
        "type": "service_account",
        "project_id": "etic-docs",
        "private_key_id": "cle-0421",
        "private_key": "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n",
        "client_email": "eticdocs@etic-docs.iam.gserviceaccount.test",
        "token_uri": "https://oauth2.test/token",
    }
)


class FauxServiceDrive:
    """Drive en mémoire : dossiers, fichiers téléversés, et journal des appels."""

    def __init__(self) -> None:
        self.dossiers: dict[tuple[str, str], str] = {}
        self.fichiers: list[dict[str, Any]] = []
        #: Contenu des fichiers, par identifiant — `files().get_media` le ressert.
        self.contenus: dict[str, bytes] = {}
        self.appels: list[tuple[str, dict[str, Any]]] = []
        #: Exception levée par le prochain appel — simule une panne Drive (NFR-06).
        self.erreur: BaseException | None = None
        #: Échecs **transitoires**, consommés un par tentative. `execute(num_retries=n)` les
        #: rejoue comme `googleapiclient` (`429`, `5xx`, erreurs réseau) : c'est ce qui permet
        #: de vérifier que le client transmet bien `EXTERNAL_MAX_RETRIES` (NFR-07).
        self.erreurs_transitoires: list[BaseException] = []
        #: `num_retries` reçu par chaque exécution, dans l'ordre.
        self.num_retries_recus: list[int] = []
        self._sequence = itertools.count(1)

    # -- API `googleapiclient` ------------------------------------------------------------

    def files(self) -> _FauxFichiers:
        return _FauxFichiers(self)

    # -- Lecture des appels par les tests ---------------------------------------------------

    def parametres(self, methode: str) -> list[dict[str, Any]]:
        """Paramètres de chaque appel d'une méthode, dans l'ordre."""
        return [parametres for nom, parametres in self.appels if nom == methode]

    def _identifiant(self, prefixe: str) -> str:
        return f"{prefixe}-{next(self._sequence)}"

    # -- Préparation par les tests ----------------------------------------------------------

    def ajouter_fichier(
        self,
        nom: str,
        *,
        parents: tuple[str, ...],
        mime_type: str = "application/vnd.google-apps.document",
        corbeille: bool = False,
        contenu: bytes = b"",
    ) -> str:
        """Dépose un fichier « existant » (déposé par un membre, hors ETIC Docs)."""
        identifiant = self._identifiant("fichier")
        self.contenus[identifiant] = contenu
        self.fichiers.append(
            {
                "id": identifiant,
                "name": nom,
                "mimeType": mime_type,
                "webViewLink": f"https://drive.google.com/open?id={identifiant}",
                "parents": list(parents),
                "trashed": corbeille,
            }
        )
        return identifiant

    def dossier(self, parent: str, nom: str) -> str:
        """Identifiant du dossier `nom` sous `parent`, créé s'il n'existe pas."""
        cle = (parent, nom)
        if cle not in self.dossiers:
            self.dossiers[cle] = self._identifiant("dossier")
        return self.dossiers[cle]

    def deposer_template(self, nom: str, *, racine: str, **options: Any) -> str:
        """Template déposé par un membre dans `<racine>/Templates` (ADM-03, INT-03)."""
        return self.ajouter_fichier(nom, parents=(self.dossier(racine, "Templates"),), **options)


def _contenu_televerse(media: Any) -> bytes:
    """Octets portés par un `MediaIoBaseUpload`, ou `b""` — la vraie API les lirait de même."""
    if media is None:
        return b""
    taille = media.size()
    return bytes(media.getbytes(0, taille) or b"") if taille else b""


def _reessayable(erreur: BaseException) -> bool:
    """Ce que `googleapiclient` rejoue de lui-même : `429`, `5xx` et erreurs réseau."""
    status = getattr(getattr(erreur, "resp", None), "status", None)
    if status is not None:
        return int(status) == 429 or int(status) >= 500
    return isinstance(erreur, (OSError, TimeoutError))


class _Requete:
    """Requête paresseuse : `googleapiclient` sépare la construction de l'exécution."""

    def __init__(
        self, service: FauxServiceDrive, resultat: Any, *, erreur: BaseException | None = None
    ) -> None:
        self._service = service
        self._resultat = resultat
        self._erreur = erreur

    def execute(self, num_retries: int = 0) -> Any:
        """Exécution avec les rejeux internes de `googleapiclient` (sans attente)."""
        self._service.num_retries_recus.append(num_retries)
        for tentative in range(num_retries + 1):
            if not self._service.erreurs_transitoires:
                break
            erreur = self._service.erreurs_transitoires.pop(0)
            if tentative == num_retries or not _reessayable(erreur):
                raise erreur
        if self._service.erreur is not None:
            raise self._service.erreur
        if self._erreur is not None:
            raise self._erreur
        return self._resultat

    def next_chunk(self, num_retries: int = 0) -> tuple[None, Any]:
        """Téléversement repris par blocs : un seul bloc suffit à la simulation."""
        return None, self.execute(num_retries=num_retries)


class _FauxFichiers:
    def __init__(self, service: FauxServiceDrive) -> None:
        self._service = service

    def list(self, **kw: Any) -> _Requete:
        self._service.appels.append(("list", kw))
        requete = str(kw.get("q", ""))
        parent = _MOTIF_PARENT.search(requete)
        nom = _MOTIF_NOM.search(requete)
        if nom is not None and parent is not None:
            identifiant = self._service.dossiers.get((parent.group(1), nom.group(1)))
            fichiers = [] if identifiant is None else [{"id": identifiant, "name": nom.group(1)}]
        else:
            fichiers = [
                fichier
                for fichier in self._service.fichiers
                if parent is None or parent.group(1) in fichier.get("parents", ())
            ]
        return _Requete(self._service, {"files": fichiers})

    def get(self, **kw: Any) -> _Requete:
        """Métadonnées d'un fichier ou d'un dossier ; `404` s'il est inconnu du Drive."""
        self._service.appels.append(("get", kw))
        identifiant = kw.get("fileId")
        for fichier in self._service.fichiers:
            if fichier["id"] == identifiant:
                return _Requete(self._service, {"trashed": False, **fichier})
        for (parent, nom), valeur in self._service.dossiers.items():
            if valeur == identifiant:
                dossier = {"id": valeur, "name": nom, "mimeType": MIME_DOSSIER, "parents": [parent]}
                return _Requete(self._service, {**dossier, "trashed": False})
        return _Requete(self._service, None, erreur=erreur_http(404))

    def create(self, **kw: Any) -> _Requete:
        self._service.appels.append(("create", kw))
        corps = dict(kw.get("body") or {})
        parents = tuple(corps.get("parents") or ())
        if corps.get("mimeType") == MIME_DOSSIER:
            identifiant = self._service._identifiant("dossier")
            if parents:
                self._service.dossiers[(parents[0], str(corps.get("name")))] = identifiant
            return _Requete(self._service, {"id": identifiant, "name": corps.get("name")})

        identifiant = self._service._identifiant("fichier")
        fichier = {
            "id": identifiant,
            "name": corps.get("name"),
            "mimeType": "application/pdf",
            "webViewLink": f"https://drive.google.com/open?id={identifiant}",
            "parents": list(parents),
        }
        self._service.fichiers.append(fichier)
        # Contenu conservé pour `get_media` : c'est ce qui permet d'exercer la relecture du
        # phasage déjà déposé (PHA-05, « compléter ») sans inventer un second Drive.
        self._service.contenus[identifiant] = _contenu_televerse(kw.get("media_body"))
        return _Requete(self._service, fichier)

    def get_media(self, **kw: Any) -> _Requete:
        """Contenu brut d'un fichier ; `404` s'il est inconnu du Drive."""
        self._service.appels.append(("get_media", kw))
        contenu = self._service.contenus.get(str(kw.get("fileId")))
        if contenu is None:
            return _Requete(self._service, None, erreur=erreur_http(404))
        return _Requete(self._service, contenu)

    def update(self, **kw: Any) -> _Requete:
        """Renommage d'un dossier : seul usage de `files().update` par le client."""
        self._service.appels.append(("update", kw))
        identifiant = kw.get("fileId")
        nom = str((kw.get("body") or {}).get("name"))
        for (parent, ancien), valeur in list(self._service.dossiers.items()):
            if valeur == identifiant:
                del self._service.dossiers[(parent, ancien)]
                self._service.dossiers[(parent, nom)] = valeur
        return _Requete(self._service, {"id": identifiant, "name": nom})


def erreur_http(status: int) -> BaseException:
    """`HttpError` telle que `googleapiclient` la lève — pour exercer sa traduction."""
    import httplib2
    from googleapiclient.errors import HttpError

    return HttpError(httplib2.Response({"status": status}), b"", uri="https://drive.test")
