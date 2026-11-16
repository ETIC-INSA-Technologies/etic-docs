"""Services Google simulés — Drive (INT-03, INT-04, ADM-02) et Docs/Slides (GEN-03).

`googleapiclient` ne passe pas par `httpx` : `respx`, qui intercepte tout le reste du trafic
sortant, ne le voit pas. La simulation se place donc au niveau le plus bas possible, l'objet
`service` construit par `DriveClient._service`, pour que **tout le code du client** — langage
de requête `q`, `corpora`/`driveId`, création de dossier, téléversement par blocs, traduction
des erreurs — soit réellement exercé.

Ce qui est simulé est l'API Google, pas notre client : les tests qui s'appuient sur ce module
échoueraient si `DriveClient` cessait de poser `supportsAllDrives`, et c'est le but.

`FauxServiceDocsSlides` fait de même pour les API Google Docs et Google Slides : il applique les
`replaceAllText` d'un `batchUpdate` **dans l'ordre des requêtes**, comme les deux API, et rend
leurs `occurrencesChanged`. C'est ce qui permet d'exercer le remplissage d'un template (GEN-03)
sans réseau, y compris ses pièges d'ordre.

Pour la génération composée (§5.7), un fichier peut porter une **structure** (`structures`, voir
`tests/faux_docs_slides_structure.py`) : les requêtes structurelles d'un lot — dupliquer,
insérer une ligne, supprimer, changer une taille — la modifient, et `get` la ressert filtrée par
son masque `fields`.
"""

from __future__ import annotations

import copy
import itertools
import json
import re
import zlib
from typing import Any

from app.integrations.docs_slides import MASQUE_REVISION
from tests.faux_docs_slides_structure import (
    RequeteRefuseeError,
    analyser_masque,
    appliquer_requetes,
    filtrer,
    structure_par_defaut,
    texte_de_structure,
)

_MOTIF_PARENT = re.compile(r"'([^']*)' in parents")
_MOTIF_NOM = re.compile(r"name = '([^']*)'")
_MOTIF_MIME = re.compile(r"mimeType = '([^']*)'")
_MOTIF_PROPRIETE = re.compile(r"appProperties has \{ key='([^']*)' and value='([^']*)' \}")

MIME_DOSSIER = "application/vnd.google-apps.folder"
MIME_DOCUMENT = "application/vnd.google-apps.document"
MIME_PRESENTATION = "application/vnd.google-apps.presentation"

#: Préfixe des types natifs Google. Eux seuls s'exportent (`files.export`) ; un PDF déposé par un
#: membre ne s'exporte pas, et la vraie API répond `403 fileNotExportable`.
PREFIXE_MIME_GOOGLE = "application/vnd.google-apps."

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
        #: Dossiers à la corbeille : identifiant → `(parent, nom)`. Toujours lisibles par
        #: `files().get` (`trashed: true`), plus jamais trouvés par leur nom.
        self.dossiers_corbeille: dict[str, tuple[str, str]] = {}
        self.fichiers: list[dict[str, Any]] = []
        #: Contenu des fichiers, par identifiant — `files().get_media` le ressert.
        self.contenus: dict[str, bytes] = {}
        #: Texte des documents natifs Google, par identifiant. C'est **le Drive** qui le porte,
        #: et non le faux service Docs/Slides : un fichier est un fichier, `files().copy` doit le
        #: recopier, et `files().export` doit en tirer le PDF — exactement comme en vrai, où
        #: remplir un template puis l'exporter voit le même document par deux API.
        self.textes: dict[str, str] = {}
        #: Structure d'un document natif, de la forme de `documents.get` / `presentations.get`,
        #: par identifiant — absente tant qu'aucun test ni aucune requête structurelle ne l'a
        #: créée. Quand elle existe, elle **fait foi** : `textes` en est recalculé après chaque
        #: lot, pour que l'export PDF voie le document composé.
        self.structures: dict[str, dict[str, Any]] = {}
        self.appels: list[tuple[str, dict[str, Any]]] = []
        #: Exception levée par le prochain appel — simule une panne Drive (NFR-06).
        self.erreur: BaseException | None = None
        #: Échecs **transitoires**, consommés un par tentative. `execute(num_retries=n)` les
        #: rejoue comme `googleapiclient` (`429`, `5xx`, erreurs réseau) : c'est ce qui permet
        #: de vérifier que le client transmet bien `EXTERNAL_MAX_RETRIES` (NFR-07).
        self.erreurs_transitoires: list[BaseException] = []
        #: `num_retries` reçu par chaque exécution, dans l'ordre.
        self.num_retries_recus: list[int] = []
        #: Exception levée par la prochaine `files.copy` **après** qu'elle a créé la copie : un
        #: délai dépassé ou un `5xx` alors que Google a bien copié (`DriveClient.copier`).
        self.erreur_copie: BaseException | None = None
        #: Documents natifs dont l'export dépasserait 10 Mo : `files.export` les refuse en
        #: `403 exportSizeLimitExceeded`, comme la vraie API.
        self.exports_trop_volumineux: set[str] = set()
        self._sequence = itertools.count(1)

    # -- API `googleapiclient` ------------------------------------------------------------

    def files(self) -> _FauxFichiers:
        return _FauxFichiers(self)

    # -- Lecture des appels par les tests ---------------------------------------------------

    def parametres(self, methode: str) -> list[dict[str, Any]]:
        """Paramètres de chaque appel d'une méthode, dans l'ordre."""
        return [parametres for nom, parametres in self.appels if nom == methode]

    def dossiers_crees(self) -> list[str]:
        """Noms des dossiers créés (`files().create` d'un type dossier), dans l'ordre."""
        return [
            appel["body"]["name"]
            for appel in self.parametres("create")
            if appel["body"].get("mimeType", "").endswith("folder")
        ]

    def _identifiant(self, prefixe: str) -> str:
        return f"{prefixe}-{next(self._sequence)}"

    def _fichier(self, identifiant: str) -> dict[str, Any] | None:
        """Le fichier de cet identifiant, **modifiable en place**, ou `None` s'il est inconnu."""
        return next((f for f in self.fichiers if f["id"] == identifiant), None)

    def revision(self, identifiant: str) -> str:
        """`revisionId` d'un Google Docs ou Slides, tel que `documents.get` /
        `presentations.get` le rend : tiré de son contenu.

        Le vrai Google le change dès l'enregistrement d'une modification. Tiré ici du texte et
        de la structure au moment de la lecture, il change aussi quand un test réécrit `textes`
        ou `structures` à la main — pas seulement après un `batchUpdate` —, et le cache de
        l'analyse des templates ne sert jamais un contenu périmé.
        """
        contenu = json.dumps(
            [self.textes.get(identifiant, ""), self.structures.get(identifiant)],
            sort_keys=True,
            default=str,
        )
        return str(zlib.crc32(contenu.encode()))

    def _dossier(self, identifiant: str) -> tuple[str, str] | None:
        """`(parent, nom)` du dossier vivant de cet identifiant, ou `None`."""
        return next((cle for cle, valeur in self.dossiers.items() if valeur == identifiant), None)

    def _jeter_dossier(self, identifiant: str) -> None:
        """Corbeille d'un dossier **et de tout ce qu'il contient**, comme sur un Drive partagé :
        il n'est plus trouvé par son nom (`trashed = false`), ses fichiers non plus."""
        cle = self._dossier(identifiant)
        if cle is None:
            return
        del self.dossiers[cle]
        self.dossiers_corbeille[identifiant] = cle
        for fichier in self.fichiers:
            if identifiant in fichier.get("parents", ()):
                fichier["trashed"] = True
        for (parent, _nom), enfant in list(self.dossiers.items()):
            if parent == identifiant:
                self._jeter_dossier(enfant)

    # -- Préparation par les tests ----------------------------------------------------------

    def ajouter_fichier(
        self,
        nom: str,
        *,
        parents: tuple[str, ...],
        mime_type: str = MIME_DOCUMENT,
        corbeille: bool = False,
        contenu: bytes = b"",
        texte: str = "",
        structure: dict[str, Any] | None = None,
    ) -> str:
        """Dépose un fichier « existant » (déposé par un membre, hors ETIC Docs).

        `texte` est le contenu rédactionnel d'un document natif Google — celui que les API Docs
        et Slides modifient, et dont l'export PDF est tiré. Un template s'y écrit avec ses
        balises : `deposer_template("CE", racine=…, texte="Étude {{numero_etude}}")`.

        `structure` (fabriques de `tests/faux_docs_slides_structure.py`) dépose à la place un
        document structuré — diapositives, tableaux, identifiants — dont le texte est déduit.
        """
        identifiant = self._identifiant("fichier")
        self.contenus[identifiant] = contenu
        if structure is not None:
            self.structures[identifiant] = copy.deepcopy(structure)
            texte = texte_de_structure(structure, document=mime_type == MIME_DOCUMENT)
        self.textes[identifiant] = texte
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
        if isinstance(self._resultat, _LotDiffere):
            # Un `batchUpdate` ne modifie le document que lorsqu'il aboutit : une panne
            # programmée, même après plusieurs rejeux, doit le laisser intact (atomicité).
            return self._resultat.appliquer()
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
            # `q` est honoré, et pas seulement enregistré : un listage qui rendrait un fichier à
            # la corbeille ou d'un autre type ferait passer des tests que le vrai Drive
            # recalerait (GEN-06 met les brouillons remplacés à la corbeille).
            # `findall` et non `search` : le client demande plusieurs types d'un coup
            # (`mimeType = 'a' or mimeType = 'b'`, le choix d'un template — ADM-03), et ne
            # retenir que le premier ferait disparaître les Google Slides sans rien signaler.
            mimes = _MOTIF_MIME.findall(requete)
            hors_corbeille = "trashed = false" in requete
            propriete = _MOTIF_PROPRIETE.search(requete)
            fichiers = [
                fichier
                for fichier in self._service.fichiers
                if (parent is None or parent.group(1) in fichier.get("parents", ()))
                and (not mimes or fichier.get("mimeType") in mimes)
                and not (hors_corbeille and fichier.get("trashed"))
                and (
                    propriete is None
                    or (fichier.get("appProperties") or {}).get(propriete.group(1))
                    == propriete.group(2)
                )
            ]
        return _Requete(self._service, {"files": fichiers})

    def get(self, **kw: Any) -> _Requete:
        """Métadonnées d'un fichier ou d'un dossier ; `404` s'il est inconnu du Drive."""
        self._service.appels.append(("get", kw))
        identifiant = kw.get("fileId")
        for fichier in self._service.fichiers:
            if fichier["id"] == identifiant:
                return _Requete(self._service, {"trashed": False, **fichier})
        identifiant = str(identifiant)
        cle = self._service._dossier(identifiant)
        jete = cle is None and identifiant in self._service.dossiers_corbeille
        if jete:
            cle = self._service.dossiers_corbeille[identifiant]
        if cle is not None:
            parent, nom = cle
            dossier = {
                "id": identifiant,
                "name": nom,
                "mimeType": MIME_DOSSIER,
                "parents": [parent],
            }
            return _Requete(self._service, {**dossier, "trashed": jete})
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

    def copy(self, **kw: Any) -> _Requete:
        """Copie côté serveur d'un template (GEN-03) ; `404` si la source est inconnue.

        La copie **garde le type de sa source** et son texte : c'est ce que le client exploite
        pour choisir ensuite l'API Docs ou l'API Slides.
        """
        self._service.appels.append(("copy", kw))
        source = self._service._fichier(str(kw.get("fileId")))
        if source is None:
            return _Requete(self._service, None, erreur=erreur_http(404))
        corps = dict(kw.get("body") or {})
        identifiant = self._service._identifiant("fichier")
        copie = {
            "id": identifiant,
            "name": corps.get("name") or source["name"],
            "mimeType": source["mimeType"],
            "webViewLink": f"https://drive.google.com/open?id={identifiant}",
            "parents": list(corps.get("parents") or source.get("parents") or ()),
            "trashed": False,
        }
        if corps.get("appProperties"):
            copie["appProperties"] = dict(corps["appProperties"])
        self._service.fichiers.append(copie)
        self._service.contenus[identifiant] = self._service.contenus.get(source["id"], b"")
        self._service.textes[identifiant] = self._service.textes.get(source["id"], "")
        if source["id"] in self._service.structures:
            self._service.structures[identifiant] = copy.deepcopy(
                self._service.structures[source["id"]]
            )
        erreur, self._service.erreur_copie = self._service.erreur_copie, None
        return _Requete(self._service, copie, erreur=erreur)

    def export_media(self, **kw: Any) -> _Requete:
        """Export d'un document natif Google (GEN-05) : le PDF reflète le texte **du moment**.

        `403` sur un fichier non natif, comme la vraie API (`fileNotExportable`) : c'est ce qui
        distingue un document généré d'un PDF importé.
        """
        self._service.appels.append(("export_media", kw))
        fichier = self._service._fichier(str(kw.get("fileId")))
        if fichier is None:
            return _Requete(self._service, None, erreur=erreur_http(404))
        if not str(fichier["mimeType"]).startswith(PREFIXE_MIME_GOOGLE):
            return _Requete(self._service, None, erreur=erreur_http(403))
        if fichier["id"] in self._service.exports_trop_volumineux:
            # La vraie API refuse au-delà de 10 Mo, raison nommée dans le corps (PHA-08).
            corps = b'{"error": {"errors": [{"reason": "exportSizeLimitExceeded"}]}}'
            return _Requete(self._service, None, erreur=erreur_http(403, corps))
        texte = self._service.textes.get(fichier["id"], "")
        return _Requete(self._service, b"%PDF-1.7 " + texte.encode("utf-8"))

    def get_media(self, **kw: Any) -> _Requete:
        """Contenu brut d'un fichier ; `404` s'il est inconnu du Drive."""
        self._service.appels.append(("get_media", kw))
        contenu = self._service.contenus.get(str(kw.get("fileId")))
        if contenu is None:
            return _Requete(self._service, None, erreur=erreur_http(404))
        return _Requete(self._service, contenu)

    def update(self, **kw: Any) -> _Requete:
        """Quatre usages du client : renommer un dossier (§5.1.1) ou un fichier, mettre un
        fichier à la corbeille (`trashed`, GEN-06 et la compensation de NFR-06), et y mettre le
        dossier d'une étude supprimée, avec son contenu.

        `404` sur une corbeille visant un fichier inconnu : c'est ce cas que le client tolère,
        et il ne le tolérerait pour rien si la simulation le rendait impossible.
        """
        self._service.appels.append(("update", kw))
        identifiant = str(kw.get("fileId"))
        corps = dict(kw.get("body") or {})
        dossier = self._service._dossier(identifiant)

        if "trashed" in corps:
            fichier = self._service._fichier(identifiant)
            if fichier is not None:
                fichier["trashed"] = bool(corps["trashed"])
            elif dossier is not None:
                self._service._jeter_dossier(identifiant)
            else:
                return _Requete(self._service, None, erreur=erreur_http(404))
            return _Requete(self._service, {"id": identifiant, "trashed": bool(corps["trashed"])})

        nom = str(corps.get("name"))
        if dossier is not None:
            del self._service.dossiers[dossier]
            self._service.dossiers[(dossier[0], nom)] = identifiant
            return _Requete(self._service, {"id": identifiant, "name": nom})
        fichier = self._service._fichier(identifiant)
        if fichier is None:
            return _Requete(self._service, None, erreur=erreur_http(404))
        fichier["name"] = nom
        return _Requete(self._service, dict(fichier))


class FauxServiceDocsSlides:
    """API Google Docs **et** Google Slides en mémoire — le remplissage des balises (GEN-03).

    Construit **autour** d'un `FauxServiceDrive` : le document rempli est le fichier du Drive, pas
    une copie parallèle. C'est ce qui permet d'écrire le vrai enchaînement d'une génération —
    copier le template, remplacer ses balises, exporter le PDF — et de vérifier que le PDF exporté
    porte bien les valeurs. Les pannes programmées (`erreur`, `erreurs_transitoires`) et le journal
    des appels sont ceux du Drive : un seul compte de service, une seule simulation à régler.

    `replaceAllText` est appliqué **dans l'ordre des requêtes**, comme les deux vraies API, et
    chaque réponse porte son `occurrencesChanged`.

    Le sort d'une balise **coupée en deux fragments de mise en forme** ne se déduit d'aucune
    garantie documentée, mais il s'observe : la recherche ne la trouve pas. `insaisissables` le
    reproduit, forme par forme — la canonique `{{numero}}` comme une forme espacée — : c'est la
    seule façon d'exercer le refus qui protège un document contractuel d'un `{{…}}` resté en
    clair (`services/generation.RAISON_BALISE_NON_REMPLACEE`), puisque le texte rendu par `get`,
    lui, recolle les fragments.

    **Limite de la simulation** : une balise n'est coupée que si le test la déclare dans
    `insaisissables`, et elle l'est alors **partout** dans le document. Une même balise intacte
    à un endroit et coupée à un autre n'est pas simulable — et pas détectée par la génération,
    qui ne voit que `occurrencesChanged > 0`.
    """

    def __init__(self, drive: FauxServiceDrive) -> None:
        self.drive = drive
        #: Formes littérales que `replaceAllText` ne trouvera pas — `occurrencesChanged` nul et
        #: texte inchangé —, alors que `get` les rend. C'est une balise coupée par la mise en
        #: forme, vue du côté du remplacement.
        self.insaisissables: set[str] = set()
        #: Où le texte d'un fichier est rangé dans la structure rendue par `get`, par identifiant.
        #: Défaut : `"corps"` pour un document, `"forme"` pour une présentation. Les autres valeurs
        #: (voir `EMPLACEMENTS_DOCUMENT` et `EMPLACEMENTS_PRESENTATION`) servent à exercer chaque
        #: branche du parcours : un `{{…}}` dans une cellule de tableau ou un en-tête doit être
        #: relevé comme un autre, et c'est le genre de chemin qu'on oublie de tester.
        self.emplacements: dict[str, str] = {}

    def documents(self) -> _FauxDocuments:
        return _FauxDocuments(self, "documentId")

    def presentations(self) -> _FauxDocuments:
        return _FauxDocuments(self, "presentationId")

    def texte(self, file_id: str) -> str:
        """Texte courant d'un document — ce qu'un test relit après remplissage."""
        return self.drive.textes.get(file_id, "")


class _FauxDocuments:
    """`documents()` de l'API Docs et `presentations()` de celle de Slides : même contrat ici."""

    def __init__(self, service: FauxServiceDocsSlides, cle_identifiant: str) -> None:
        self._service = service
        self._cle = cle_identifiant

    def get(self, **kw: Any) -> _Requete:
        """Lecture du texte d'un template (`documents.get` / `presentations.get`).

        La structure rendue est celle des vraies API, et **chaque paragraphe est coupé en deux
        `textRun`** : c'est ce qui vérifie que le client recolle les fragments d'un paragraphe
        avant de relever ses balises — sans quoi une balise dont une lettre a changé de mise en
        forme serait introuvable, et le document généré aurait un trou.

        Un fichier qui porte une **structure** la rend telle quelle ; avec un masque `fields`, un
        fichier qui n'en porte pas en reçoit une par défaut, déduite de son texte. Le masque est
        appliqué **entièrement** (`filtrer`) : un champ que le client lit sans l'avoir demandé
        manque ici comme il manquerait chez Google.
        """
        drive = self._service.drive
        drive.appels.append((f"get.{self._cle}", kw))
        identifiant = str(kw.get(self._cle))
        if drive._fichier(identifiant) is None:
            return _Requete(drive, None, erreur=erreur_http(404))
        texte = drive.textes.get(identifiant, "")
        masque = kw.get("fields")
        structure = drive.structures.get(identifiant)
        if structure is None and masque:
            structure = structure_par_defaut(texte, document_=self._cle == "documentId")
        if structure is not None:
            rendu = copy.deepcopy(structure)
        else:
            emplacement = self._service.emplacements.get(identifiant)
            if self._cle == "documentId":
                rendu = _structure_document(identifiant, texte, emplacement or "corps")
            else:
                rendu = _structure_presentation(identifiant, texte, emplacement or "forme")
        rendu = {**rendu, "revisionId": drive.revision(identifiant)}
        return _Requete(drive, filtrer(rendu, analyser_masque(masque)) if masque else rendu)

    def batchUpdate(self, **kw: Any) -> _Requete:  # noqa: N802 - nom imposé par l'API Google
        drive = self._service.drive
        drive.appels.append((f"batchUpdate.{self._cle}", kw))
        identifiant = str(kw.get(self._cle))
        requetes = list((kw.get("body") or {}).get("requests") or [])
        if drive._fichier(identifiant) is None:
            return _Requete(drive, None, erreur=erreur_http(404))
        if not requetes:
            # Les deux API refusent un lot vide : le client ne doit jamais en envoyer.
            return _Requete(drive, None, erreur=erreur_http(400))

        # Le résultat n'est appliqué qu'à l'exécution : une panne programmée doit laisser le
        # document **intact**, sans quoi l'atomicité promise par Google ne serait pas simulée.
        return _Requete(
            drive,
            _LotDiffere(
                drive,
                identifiant,
                requetes,
                self._service.insaisissables,
                document=self._cle == "documentId",
            ),
        )


class _LotDiffere:
    """Lot différé — appliqué au moment où `execute()` réussit, pas avant."""

    def __init__(
        self,
        drive: FauxServiceDrive,
        identifiant: str,
        requetes: list[Any],
        insaisissables: set[str],
        *,
        document: bool,
    ) -> None:
        self._drive = drive
        self._identifiant = identifiant
        self._requetes = requetes
        self._insaisissables = insaisissables
        self._document = document

    def appliquer(self) -> dict[str, Any]:
        """Un lot de `replaceAllText` sur un fichier sans structure garde le chemin historique
        (texte plat) ; tout le reste passe par la structure, créée au besoin depuis le texte.

        Atomicité : la structure est modifiée **sur une copie**, enregistrée seulement si toutes
        les requêtes passent. Une requête que Google refuserait rend un `400` et ne laisse rien.
        """
        structure = self._drive.structures.get(self._identifiant)
        structurel = any(set(requete) != {"replaceAllText"} for requete in self._requetes)
        if structure is None and not structurel:
            return self._remplacer_texte()
        travail = copy.deepcopy(
            structure
            if structure is not None
            else structure_par_defaut(
                self._drive.textes.get(self._identifiant, ""), document_=self._document
            )
        )
        try:
            reponses = appliquer_requetes(
                travail,
                [dict(requete) for requete in self._requetes],
                document=self._document,
                insaisissables=self._insaisissables,
                nouvel_identifiant=lambda: self._drive._identifiant("objet").replace("-", "_"),
            )
        except RequeteRefuseeError as exc:
            raise erreur_http(400) from exc
        self._drive.structures[self._identifiant] = travail
        self._drive.textes[self._identifiant] = texte_de_structure(travail, document=self._document)
        return {"replies": reponses}

    def _remplacer_texte(self) -> dict[str, Any]:
        """Applique les `replaceAllText` **paragraphe par paragraphe**, comme les vraies API.

        Une recherche ne franchit pas une fin de paragraphe : le texte est cherché ligne par
        ligne, et une valeur multiligne (une liste) crée de nouveaux paragraphes que les
        requêtes suivantes voient, dans l'ordre.
        """
        texte = self._drive.textes.get(self._identifiant, "")
        reponses: list[dict[str, Any]] = []
        for requete in self._requetes:
            remplacement = dict(requete.get("replaceAllText") or {})
            recherche = str((remplacement.get("containsText") or {}).get("text", ""))
            valeur = str(remplacement.get("replaceText", ""))
            occurrences = 0
            if recherche and recherche not in self._insaisissables:
                lignes = texte.split("\n")
                occurrences = sum(ligne.count(recherche) for ligne in lignes)
                texte = "\n".join(ligne.replace(recherche, valeur) for ligne in lignes)
            reponses.append({"replaceAllText": {"occurrencesChanged": occurrences}})
        self._drive.textes[self._identifiant] = texte
        return {"replies": reponses}


#: Emplacements du texte dans un **document** simulé (`FauxServiceDocsSlides.emplacements`).
#: `sans_onglet` simule une réponse sans onglet — le cas que le client refuse de deviner.
EMPLACEMENTS_DOCUMENT = (
    "corps",
    "tableau",
    "sommaire",
    "entete",
    "pied",
    "note_de_bas_de_page",
    "onglet_enfant",
    "sans_onglet",
)

#: Emplacements du texte dans une **présentation** simulée. `notes` range le texte dans les notes
#: du présentateur, que le client ne relève **pas** délibérément.
EMPLACEMENTS_PRESENTATION = ("forme", "tableau", "groupe", "notes")

#: Aucun texte : un saut de section (Docs) ne porte rien, et sert de corps « vide mais présent ».
_SANS_TEXTE: list[dict[str, Any]] = [{"sectionBreak": {}}]


def _fragments(texte: str) -> list[dict[str, Any]]:
    """Un texte coupé en **deux** `textRun`, comme Google le fait à chaque changement de style.

    C'est la seule fidélité qui compte pour le relevé des balises : un `{{numero_etude}}` dont
    une lettre a été passée en gras arrive en deux morceaux, et seul un client qui les recolle le
    retrouve. La coupe tombe au milieu, donc en plein milieu d'une balise si elle est seule.
    """
    milieu = len(texte) // 2
    return [
        {"textRun": {"content": texte[:milieu]}},
        {"textRun": {"content": texte[milieu:]}},
    ]


def _paragraphes(texte: str) -> list[dict[str, Any]]:
    """Un `StructuralElement` par ligne — chacun coupé en deux fragments.

    Simplification assumée : le vrai Docs termine chaque paragraphe par un retour à la ligne dans
    son dernier `textRun`, ce que la simulation ne fait pas. Le client joignant les paragraphes
    par un retour à la ligne, le texte qu'il rend est donc **exactement** celui qu'on a déposé, ce
    qui rend les tests lisibles. Aucune détection de balise ne dépend de ce détail.
    """
    return [{"paragraph": {"elements": _fragments(ligne)}} for ligne in texte.split("\n")]


def _structure_document(identifiant: str, texte: str, emplacement: str) -> dict[str, Any]:
    """Réponse de `documents.get` avec `includeTabsContent=True` : le contenu vit dans `tabs`."""
    if emplacement not in EMPLACEMENTS_DOCUMENT:
        raise ValueError(f"Emplacement de document inconnu : {emplacement!r}")
    contenu = _paragraphes(texte)
    corps: dict[str, Any] = {"content": contenu if emplacement == "corps" else list(_SANS_TEXTE)}
    onglet: dict[str, Any] = {"body": corps}
    racine: dict[str, Any] = {"tabProperties": {"tabId": "t.0"}, "documentTab": onglet}
    structure: dict[str, Any] = {"documentId": identifiant, "tabs": [racine]}

    if emplacement == "tableau":
        corps["content"] = [{"table": {"tableRows": [{"tableCells": [{"content": contenu}]}]}}]
    elif emplacement == "sommaire":
        corps["content"] = [{"tableOfContents": {"content": contenu}}]
    elif emplacement in ("entete", "pied", "note_de_bas_de_page"):
        champ = {"entete": "headers", "pied": "footers", "note_de_bas_de_page": "footnotes"}
        onglet[champ[emplacement]] = {"h.0": {"content": contenu}}
    elif emplacement == "onglet_enfant":
        racine["childTabs"] = [
            {
                "tabProperties": {"tabId": "t.1", "parentTabId": "t.0"},
                "documentTab": {"body": {"content": contenu}},
            }
        ]
    elif emplacement == "sans_onglet":
        structure["tabs"] = []
    return structure


def _structure_presentation(identifiant: str, texte: str, emplacement: str) -> dict[str, Any]:
    """Réponse de `presentations.get` : une diapositive portant le texte à l'endroit demandé."""
    if emplacement not in EMPLACEMENTS_PRESENTATION:
        raise ValueError(f"Emplacement de présentation inconnu : {emplacement!r}")
    contenu = {"textElements": _fragments(texte)}
    diapositive: dict[str, Any] = {"objectId": "s.0", "pageElements": []}

    if emplacement == "forme":
        diapositive["pageElements"] = [{"shape": {"shapeType": "TEXT_BOX", "text": contenu}}]
    elif emplacement == "tableau":
        diapositive["pageElements"] = [
            {"table": {"tableRows": [{"tableCells": [{"text": contenu}]}]}}
        ]
    elif emplacement == "groupe":
        diapositive["pageElements"] = [
            {"elementGroup": {"children": [{"shape": {"text": contenu}}]}}
        ]
    elif emplacement == "notes":
        diapositive["slideProperties"] = {
            "notesPage": {"pageElements": [{"shape": {"text": contenu}}]}
        }
    return {"presentationId": identifiant, "slides": [diapositive]}


def lecture_de_contenu(kw: dict[str, Any]) -> bool:
    """Un `documents.get` / `presentations.get` qui lit le contenu — pas la seule révision
    (`DocsSlidesClient.revision`), demandée avant chaque examen de template."""
    return kw.get("fields") != MASQUE_REVISION


def requete_en_panne(service: FauxServiceDrive, status: int) -> _Requete:
    """Requête dont **l'exécution** échoue — `googleapiclient` sépare construction et exécution.

    Ce que les vrais clients construisent hors de l'exécuteur et n'exécutent qu'ensuite : une
    panne levée à la construction échapperait à la traduction en `IntegrationError` (NFR-06). À
    employer par un test qui met en panne une méthode précise d'une API Google, là où
    `FauxServiceDrive.erreur` ferait tomber tous ses appels d'un coup.
    """
    return _Requete(service, None, erreur=erreur_http(status))


def erreur_http(status: int, contenu: bytes = b"") -> BaseException:
    """`HttpError` telle que `googleapiclient` la lève — pour exercer sa traduction."""
    import httplib2
    from googleapiclient.errors import HttpError

    return HttpError(httplib2.Response({"status": status}), contenu, uri="https://drive.test")
