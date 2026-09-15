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
import re
from typing import Any

_MOTIF_PARENT = re.compile(r"'([^']*)' in parents")
_MOTIF_NOM = re.compile(r"name = '([^']*)'")


class FauxServiceDrive:
    """Drive en mémoire : dossiers, fichiers téléversés, et journal des appels."""

    def __init__(self) -> None:
        self.dossiers: dict[tuple[str, str], str] = {}
        self.fichiers: list[dict[str, Any]] = []
        self.appels: list[tuple[str, dict[str, Any]]] = []
        #: Exception levée par le prochain appel — simule une panne Drive (NFR-06).
        self.erreur: BaseException | None = None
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


class _Requete:
    """Requête paresseuse : `googleapiclient` sépare la construction de l'exécution."""

    def __init__(self, service: FauxServiceDrive, resultat: Any) -> None:
        self._service = service
        self._resultat = resultat

    def execute(self, num_retries: int = 0) -> Any:
        if self._service.erreur is not None:
            raise self._service.erreur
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

    def create(self, **kw: Any) -> _Requete:
        self._service.appels.append(("create", kw))
        corps = dict(kw.get("body") or {})
        parents = tuple(corps.get("parents") or ())
        if corps.get("mimeType") == "application/vnd.google-apps.folder":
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
        return _Requete(self._service, fichier)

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
