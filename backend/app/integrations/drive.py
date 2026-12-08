"""Client Google Drive — compte de service, **Drive partagé « ETIC Docs » uniquement**.

INT-03/04/05, NFR-03, NFR-07. Ce module :

- résout et crée l'arborescence imposée par INT-03 et le cahier §5.1.1 —
  `Etudes/<identifiant> - <type>`, `Etudes/<identifiant> - <type>/Intervenants/<Prénom Nom>` et
  `Templates` — **dans le Drive partagé** identifié par `GOOGLE_SHARED_DRIVE_ID`, sous le dossier
  `GOOGLE_DRIVE_ROOT_FOLDER_ID` si cette variable est renseignée (elle confine aujourd'hui toutes
  les écritures dans « ETIC Docs TEMPORARY ») et à la racine du Drive partagé sinon ;
- téléverse **en flux** (`resumable`, par blocs) : aucun fichier n'est matérialisé en RAM, et
  **aucun contenu binaire ne transite vers PostgreSQL** (INT-04) ;
- borne chaque appel par un délai **propre à sa sorte** : `EXTERNAL_TIMEOUT_SECONDS` pour une
  lecture, `GOOGLE_TIMEOUT_COPIE_SECONDS` et `GOOGLE_TIMEOUT_EXPORT_SECONDS` pour la copie et
  l'export, deux appels lourds qui ne sont **jamais rejoués** ; les autres sont rejoués
  `EXTERNAL_MAX_RETRIES` fois — les quotas Drive sont un risque identifié (§14.3) ;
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
- scope OAuth demandé : `https://www.googleapis.com/auth/drive`, **et lui seul**. Google n'offre
  **aucun** scope limité à un Drive partagé ; la limitation réelle est l'appartenance ci-dessus.
  `drive.file` ne conviendrait pas (il ne voit que les fichiers créés par l'application, donc pas
  les templates déposés par les membres — ADM-03). Ce même scope autorise `documents.batchUpdate`
  et `presentations.batchUpdate` : la génération (`integrations/docs_slides.py`) n'en ajoute
  aucun — voir la note de moindre privilège de ce module.

**Corbeille plutôt que suppression définitive** : `supprimer` met à la corbeille
(`files.update trashed=true`). `files.delete` exige le rôle *organizer* sur le Drive partagé,
que le compte de service n'a délibérément pas (INT-05) ; et une compensation après un échec de
génération (NFR-06) ne doit pas être irréversible.

Tous les appels posent `supportsAllDrives=True` / `includeItemsFromAllDrives=True` et
`corpora="drive"` + `driveId=…` : les recherches restent **confinées au Drive partagé**, jamais de
parcours de « My Drive ».
"""

from __future__ import annotations

import asyncio
import contextvars
import io
import json
import logging
import threading
import time
import uuid
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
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
    BUDGET_APPEL_INTERACTIF_SECONDES,
    SERVICE_DRIVE,
    STATUTS_ACCES_REFUSE,
    IntegrationError,
    max_retries_externe,
    nettoyer_motif,
    signaler_acces_refuse,
    timeout_externe,
)

logger = logging.getLogger(__name__)

#: Scope OAuth du compte de service (voir l'avertissement « moindre privilège » ci-dessus).
SCOPES_DRIVE: Final[tuple[str, ...]] = ("https://www.googleapis.com/auth/drive",)

MIME_DOSSIER: Final[str] = "application/vnd.google-apps.folder"

#: Types natifs Google que la génération sait remplir (§5.5, GEN-03) : un template en est un, et
#: la copie garde le type de sa source — c'est lui qui désigne l'API à appeler pour les balises
#: (`integrations/docs_slides.py`).
MIME_DOCUMENT: Final[str] = "application/vnd.google-apps.document"
MIME_PRESENTATION: Final[str] = "application/vnd.google-apps.presentation"

#: Format de l'export « à la demande » de GEN-05.
MIME_PDF: Final[str] = "application/pdf"

#: Code d'un export refusé par le Drive parce qu'il dépasse 10 Mo (`exportSizeLimitExceeded`,
#: `DriveClient.exporter_pdf_en_memoire`).
CODE_EXPORT_TROP_VOLUMINEUX: Final[str] = "export_trop_volumineux"
_RAISON_EXPORT_TROP_VOLUMINEUX: Final[str] = "exportSizeLimitExceeded"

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

#: Champs du `files.get` d'un fichier (`DriveClient.fichier`) : ceux d'un fichier, la
#: corbeille et la taille — ce qui refuse un PDF trop lourd avant de le télécharger (PHA-08).
#: Ce qui dit qu'un template a changé n'est pas ici (`INTEGRATIONS.md` §3.3).
_CHAMPS_FICHIER_LU: Final[str] = f"{_CHAMPS_FICHIER}, trashed, size"

#: Propriété privée (`appProperties`) posée sur chaque copie, avec une valeur tirée au hasard
#: pour **cette** copie : c'est elle, et non le nom, qui retrouve une copie dont l'appel a
#: échoué sans dire si Google l'avait faite (`DriveClient.copier`). Un nom ne suffirait pas : le
#: brouillon qu'une régénération remplace porte le même, dans le même dossier.
CLE_MARQUE_COPIE: Final[str] = "eticdocs_copie"

#: Attentes avant chaque recherche d'une copie incertaine : la recherche Drive peut ne pas voir
#: tout de suite un fichier qui vient d'être créé. Trois recherches, 7 s au plus en tout.
ATTENTES_RECHERCHE_COPIE_SECONDES: Final[tuple[float, ...]] = (0.0, 2.0, 5.0)

#: Threads de l'exécuteur **réservé** aux appels Google. Un appel bloquant y tient son thread
#: jusqu'à son délai (40 s pour un export) : dans l'exécuteur par défaut de la boucle, celui de
#: `asyncio.to_thread` et de la résolution DNS des clients httpx, quelques appels lents
#: retarderaient tout le reste. Borné, il borne aussi le nombre de services construits
#: (un par thread et par délai, voir `ClientGoogle._service_du_thread`).
TAILLE_EXECUTEUR_GOOGLE: Final[int] = 8

#: Au-delà de cette inactivité, un thread rouvre ses connexions à Google au lieu de reprendre la
#: connexion persistante : Google la coupe, et la reprendre donnait une écriture refusée
#: (« Broken pipe », puis une nouvelle tentative) ou une requête sans réponse jusqu'au délai —
#: assez pour épuiser le budget d'une lecture interactive (`chercher_dossier_etude`). Une
#: connexion neuve ne coûte qu'une poignée de main TLS.
INACTIVITE_MAX_CONNEXION_SECONDES: Final[float] = 60.0

#: Horloge de l'inactivité : un test la remplace sans figer `time.monotonic` pour tout le
#: processus.
_horloge: Callable[[], float] = time.monotonic


class _EtatThreadGoogle(threading.local):
    """Ce qu'un client Google garde **par thread** : un `httplib2.Http` n'est pas sûr entre
    threads. `__init__` s'exécute au premier accès depuis chaque thread."""

    def __init__(self) -> None:
        #: Services construits, par `(api, version, délai)`.
        self.services: dict[tuple[str, str, float], Any] = {}
        #: Leurs connexions, fermées après une inactivité.
        self.transports: list[Any] = []
        #: Identifiants du compte de service, partagés par les services du thread.
        self.identifiants: Any = None
        self.dernier_usage = _horloge()


_executeur_google: Final[ThreadPoolExecutor] = ThreadPoolExecutor(
    max_workers=TAILLE_EXECUTEUR_GOOGLE, thread_name_prefix="google"
)

#: Exécuteur des lectures interactives bornées (`chercher_dossier_etude`). Abandonnée au bout de
#: son budget, une recherche garde son thread jusqu'à son propre délai : à part, ces threads
#: orphelins ne prennent pas la place des générations, exports et dépôts pendant une lenteur
#: de Drive, et ce qui attend ici tombe avec son budget.
_executeur_lectures_bornees: Final[ThreadPoolExecutor] = ThreadPoolExecutor(
    max_workers=2, thread_name_prefix="google-lecture"
)

#: L'exécuteur de `_appeler`, celui des lectures bornées le temps de `chercher_dossier_etude`.
_executeur_courant: contextvars.ContextVar[ThreadPoolExecutor] = contextvars.ContextVar(
    "executeur_google", default=_executeur_google
)


@dataclass(frozen=True, slots=True)
class FichierDrive:
    """Métadonnées d'un fichier Drive — ce que PostgreSQL référence (INT-04), jamais le contenu."""

    id: str
    nom: str
    mime_type: str
    parents: tuple[str, ...] = ()
    #: Fichier mis à la corbeille : toujours lisible par son identifiant, mais plus utilisable.
    corbeille: bool = False
    #: Taille en octets d'un fichier binaire (un PDF), lue par `fichier` ; `None` pour un Google
    #: Docs ou Slides, que le Drive ne mesure pas, et quand elle n'a pas été demandée.
    taille: int | None = None

    @classmethod
    def depuis_api(cls, brut: dict[str, Any]) -> FichierDrive:
        # Le Drive sert la taille en chaîne (`"204800"`).
        taille = str(brut.get("size", ""))
        return cls(
            id=str(brut.get("id", "")),
            nom=str(brut.get("name", "")),
            mime_type=str(brut.get("mimeType", "")),
            parents=tuple(brut.get("parents") or ()),
            corbeille=bool(brut.get("trashed", False)),
            taille=int(taille) if taille.isdigit() else None,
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


class ClientGoogle:
    """Socle commun des clients Google d'ETIC Docs — Drive ici, Docs et Slides à côté.

    Ce qui est mis en commun n'est pas du confort : c'est du code d'exigence, et le dupliquer
    est la façon la plus sûre de le voir diverger d'un module à l'autre —

    - la **lecture de la clé de compte de service** et ses messages d'erreur, qui disent *que* le
      JSON est illisible sans jamais en citer un fragment (NFR-02) ;
    - la construction d'un service `googleapiclient` **par thread et par délai**, le délai posé
      sur le transport (NFR-07), **dans** le thread qui l'exécute
      (`_service_du_thread`) ;
    - l'exécution hors de la boucle, sur un exécuteur réservé (`_executeur_google`), et la
      **traduction de toute panne** en `IntegrationError(service=drive)` (NFR-06).

    **Un service se construit dans la fermeture qu'exécute `_appeler`, jamais avant** :
    construit sur la boucle, il serait celui du thread de la boucle, et un seul `httplib2.Http`,
    qui n'est pas sûr entre threads, servirait alors tous les threads de l'exécuteur.

    **Délais par sorte d'appel** : `EXTERNAL_TIMEOUT_SECONDS` pour une lecture (et la création
    d'un dossier, la corbeille, un bloc de téléversement), `GOOGLE_TIMEOUT_COPIE_SECONDS`,
    `GOOGLE_TIMEOUT_LOT_SECONDS` et `GOOGLE_TIMEOUT_EXPORT_SECONDS` pour les trois appels lourds,
    qui ne sont jamais rejoués (`INTEGRATIONS.md` §3.3). `httplib2` fixe le délai d'une
    connexion à son ouverture : un délai par requête ne se règle pas sur un `Http` existant, d'où
    un service par délai.

    Un seul compte de service, un seul jeu de scopes (`SCOPES`, qu'une sous-classe redéclare pour
    exposer le sien — la génération le fait, à l'identique et en le justifiant), un seul nom de
    service dans les erreurs : les API Docs et Slides parlent du même Drive partagé, et un
    utilisateur à qui l'on annoncerait « Google Docs indisponible » plutôt que « Google Drive »
    n'y gagnerait rien.

    Les sous-classes gardent la main sur leurs services : `DriveClient` n'en a qu'un,
    `DocsSlidesClient` en a deux. C'est à elles de porter leur `_service`.
    """

    #: Scopes OAuth demandés à la construction du service. Voir l'avertissement de moindre
    #: privilège en tête de module : `auth/drive` et rien d'autre.
    SCOPES: tuple[str, ...] = SCOPES_DRIVE

    def __init__(
        self,
        *,
        service_account_json: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        settings = get_settings()
        self._identifiants_bruts = service_account_json or settings.GOOGLE_SERVICE_ACCOUNT_JSON
        #: Délai d'une lecture ; `timeout` ne règle que lui.
        self._timeout = timeout_externe() if timeout is None else float(timeout)
        self._delai_copie = settings.GOOGLE_TIMEOUT_COPIE_SECONDS
        self._delai_lot = settings.GOOGLE_TIMEOUT_LOT_SECONDS
        self._delai_export = settings.GOOGLE_TIMEOUT_EXPORT_SECONDS
        self._max_retries = max_retries_externe() if max_retries is None else int(max_retries)
        self._local = _EtatThreadGoogle()

    def _service_du_thread(self, api: str, version: str, delai: float) -> Any:
        """Service `api`/`version` au délai `delai`, **propre au thread courant**, construit au
        premier usage. À n'appeler que depuis une fonction exécutée par `_appeler`."""
        etat = self._local
        maintenant = _horloge()
        if maintenant - etat.dernier_usage > INACTIVITE_MAX_CONNEXION_SECONDES:
            # Propres au thread : aucune requête concurrente sur ces transports.
            for transport in etat.transports:
                transport.close()
        etat.dernier_usage = maintenant
        cle = (api, version, delai)
        service = etat.services.get(cle)
        if service is None:
            service = self._construire_service(api, version, delai=delai)
            etat.services[cle] = service
        return service

    def _identifiants_du_thread(self) -> Any:
        """Identifiants du compte de service, **un jeu par thread** : les services d'un même
        thread partagent leur jeton, que deux threads ne rafraîchissent jamais ensemble."""
        identifiants = self._local.identifiants
        if identifiants is not None:
            return identifiants
        from google.oauth2 import service_account

        try:
            identifiants = service_account.Credentials.from_service_account_info(
                self._identifiants_service_account(), scopes=list(self.SCOPES)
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
        self._local.identifiants = identifiants
        return identifiants

    def _construire_service(self, api: str, version: str, *, delai: float) -> Any:
        import google_auth_httplib2
        import httplib2
        from googleapiclient.discovery import build

        # Le timeout est posé sur le transport : `googleapiclient` n'en propose pas d'autre point
        # d'entrée, et un appel Google sans timeout violerait NFR-07 au même titre qu'un appel
        # HTTP.
        connexions = httplib2.Http(timeout=delai)
        # Drive répond `308 Resume Incomplete`, sans `Location`, à chaque bloc d'un téléversement
        # `resumable` : suivi comme une redirection, il lève `RedirectMissingLocation` dès le
        # deuxième bloc. `googleapiclient.http.build_http` retire 308 ; ce transport fait de même.
        connexions.redirect_codes = connexions.redirect_codes - {308}
        # Fermées par `_service_du_thread` après une inactivité : la suivante se reconnecte.
        self._local.transports.append(connexions)
        transport = google_auth_httplib2.AuthorizedHttp(
            self._identifiants_du_thread(), http=connexions
        )
        return build(api, version, http=transport, cache_discovery=False)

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

    async def _appeler(self, fonction: Callable[[], Any], http_error: Any, libelle: str) -> Any:
        """Exécute un appel Google bloquant hors de la boucle et traduit toute panne (NFR-06).

        `fonction` construit son service **et** sa requête, puis l'exécute : tout se passe dans
        le thread de l'exécuteur réservé (`_executeur_google`), avec le contexte de l'appelant
        (identifiant de corrélation des journaux), comme le ferait `asyncio.to_thread`.

        `googleapiclient` rejoue lui-même `429` et `5xx` avec backoff + jitter via `num_retries` :
        la politique de NFR-07 est donc respectée sans réimplémenter un second étage de retries.
        Ses attentes (au plus 2 s puis 4 s) n'absorbent pas un quota compté à la minute : c'est
        une dette connue (`INTEGRATIONS.md` §3.3), sans effet au volume actuel.
        """
        boucle = asyncio.get_running_loop()
        contexte = contextvars.copy_context()
        try:
            return await boucle.run_in_executor(_executeur_courant.get(), contexte.run, fonction)
        except http_error as exc:  # googleapiclient.errors.HttpError
            status = getattr(getattr(exc, "resp", None), "status", None)
            erreur = IntegrationError(
                SERVICE_DRIVE,
                f"http_{status}" if status else "http_error",
                f"Échec Drive ({libelle}).",
                status,
                motif=_motif_google(exc),
            )
            # Google rend aussi un quota dépassé en `403` : ce n'est pas un droit à corriger.
            if status in STATUTS_ACCES_REFUSE and not _quota_depasse(exc):
                signaler_acces_refuse(erreur)
            raise erreur from exc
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


class DriveClient(ClientGoogle):
    """Accès au Drive partagé « ETIC Docs » (INT-03, INT-04, INT-05).

    Le client est réutilisable et sûr vis-à-vis des threads : `googleapiclient` s'appuie sur
    `httplib2`, dont les objets `Http` ne sont **pas** thread-safe ; un service est donc construit
    **par thread** de l'exécuteur réservé (`_executeur_google`), et par délai.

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
        super().__init__(
            service_account_json=service_account_json, timeout=timeout, max_retries=max_retries
        )
        settings = get_settings()
        self._drive_id = shared_drive_id or settings.GOOGLE_SHARED_DRIVE_ID
        # Précédence : argument explicite, puis `GOOGLE_DRIVE_ROOT_FOLDER_ID`, puis — à défaut —
        # le Drive partagé lui-même (voir ci-dessus).
        self._racine_id = (
            racine_id or settings.GOOGLE_DRIVE_ROOT_FOLDER_ID.strip() or self._drive_id
        )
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
            trouve = await self._chercher_dossier_etude(ancien_nom)
            if trouve is None:
                return None
            parent, dossier_id = trouve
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

    async def chercher_dossier_etude(self, numero: str, type_contrat: str) -> str | None:
        """Identifiant du dossier d'une étude, ou `None` s'il n'existe pas — **ne crée rien** :
        une lecture (le lien de la carte) n'a pas à faire naître un dossier vide.

        Lecture interactive (lien de la carte et de l'admin) : bornée, rejeux compris, par
        `BUDGET_APPEL_INTERACTIF_SECONDES`. Sans ce budget, deux recherches rejouées par
        `googleapiclient` dépassaient les 15 s après lesquelles la carte abandonne. Au-delà, une
        `IntegrationError` `timeout` — jamais un faux « dossier absent » ; le thread Google, qu'on
        ne peut interrompre, finit sa recherche sans que rien n'en soit retenu, dans l'exécuteur
        des lectures bornées (`_executeur_lectures_bornees`).
        """
        nom = nom_dossier_etude(numero, type_contrat)
        jeton = _executeur_courant.set(_executeur_lectures_bornees)
        try:
            async with asyncio.timeout(BUDGET_APPEL_INTERACTIF_SECONDES):
                trouve = await self._chercher_dossier_etude(nom)
        except TimeoutError as exc:
            raise IntegrationError(
                SERVICE_DRIVE, "timeout", f"Délai dépassé sur Drive (chercher dossier {nom})."
            ) from exc
        finally:
            _executeur_courant.reset(jeton)
        if trouve is None:
            return None
        _, dossier_id = trouve
        return dossier_id

    async def corbeille_dossier_etude(self, numero: str, type_contrat: str) -> str | None:
        """Met à la corbeille le dossier d'une étude supprimée, à la demande de l'administrateur.

        Le dossier emporte tout ce qu'il contient : documents, PDF exportés, sous-dossiers
        `Intervenants/…`. Rend son identifiant, ou `None` s'il n'existait pas (aucun dépôt) — ce
        n'est pas une erreur. Le dossier est cherché **sur le Drive, pas dans le cache** (une
        entrée périmée ferait jeter un autre dossier), **jamais créé**, et quitte le cache : une
        étude recréée sous le même identifiant aura un dossier neuf, du moins dans ce processus
        (voir `_dossier` pour les autres workers).
        """
        nom = nom_dossier_etude(numero, type_contrat)
        async with self._verrou:
            trouve = await self._chercher_dossier_etude(nom, relire=True)
            if trouve is None:
                return None
            parent, dossier_id = trouve
            await self.supprimer(dossier_id)
            self._cache_dossiers.pop((parent, nom), None)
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

    async def copier(self, *, file_id: str, dossier_id: str, nom: str) -> FichierDrive:
        """Copie un fichier du Drive partagé dans un dossier, sous un nom donné (GEN-03).

        **Premier geste de la génération** : le template de `Templates/` est copié dans le dossier
        de l'étude ou de l'intervenant (INT-03), puis ses balises sont remplacées sur la *copie* —
        jamais sur le template, qui reste la propriété des membres.

        Le type de la copie est celui de la source : un template Google Docs donne un Google Docs,
        un Google Slides donne un Google Slides. C'est ce `mime_type`, rendu ici, qui désigne
        ensuite l'API de remplissage (`integrations/docs_slides.py`) — l'appelant n'a pas à le
        redemander à Drive.

        Copie **côté serveur** : le contenu ne transite ni par le backend ni par PostgreSQL
        (INT-04). Un échec après cette copie laisserait un fichier orphelin dans le dossier de
        l'étude : c'est à l'appelant de le mettre à la corbeille (`supprimer`) — NFR-06 l'exige,
        et cette compensation est précisément ce pour quoi `supprimer` existe.

        **Aucun rejeu** (`num_retries=0`), contrairement aux autres appels : `files.copy` n'est
        pas idempotent. Un `503` rendu après une copie réussie côté Google ferait produire une
        seconde copie au rejeu, et la première resterait orpheline dans le dossier de l'étude,
        hors de portée de la compensation, qui ne connaît que la dernière. Une copie en échec
        fait échouer la génération (`502`), que l'utilisateur relance.

        **Une copie incertaine est retrouvée et mise à la corbeille.** Un délai dépassé
        (`GOOGLE_TIMEOUT_COPIE_SECONDS`), une erreur réseau ou un `5xx` ne disent pas si Google a
        fait la copie : l'appelant n'en a pas l'identifiant, et sa compensation ne peut rien.
        Chaque copie porte donc une marque tirée au hasard (`CLE_MARQUE_COPIE`), que
        `_jeter_copie_incertaine` cherche dans `dossier_id` avant de relever l'erreur d'origine.
        Un refus `4xx` (template introuvable, droits, quota) n'a rien créé : rien n'est cherché.
        """
        _, http_error = _charger_google()
        marque = uuid.uuid4().hex
        corps: dict[str, Any] = {
            "name": nom,
            "parents": [dossier_id],
            "appProperties": {CLE_MARQUE_COPIE: marque},
        }

        def _copier() -> dict[str, Any]:
            return (
                self._service(self._delai_copie)
                .files()
                .copy(
                    fileId=file_id,
                    body=corps,
                    fields=_CHAMPS_FICHIER,
                    supportsAllDrives=True,
                )
                .execute(num_retries=0)
            )

        try:
            brut = await self._appeler(_copier, http_error, "copier un fichier")
        except IntegrationError as exc:
            # Délai, réseau ou `5xx` seulement : une erreur de configuration (statut `None`
            # elle aussi) n'a rien tenté, et ne doit pas lancer la recherche d'une copie.
            if exc.code in {"timeout", "network_error"} or (exc.status or 0) >= 500:
                await self._jeter_copie_incertaine(dossier_id=dossier_id, marque=marque)
            raise
        return FichierDrive.depuis_api(brut)

    async def _jeter_copie_incertaine(self, *, dossier_id: str, marque: str) -> None:
        """Met à la corbeille la copie de marque `marque`, si Google l'a faite malgré l'échec.

        Jamais d'erreur : cette recherche accompagne une panne qu'elle ne doit pas masquer.
        Introuvable après les trois recherches (`ATTENTES_RECHERCHE_COPIE_SECONDES`) — la copie
        n'a pas eu lieu, ou la recherche ne la voit pas encore —, ou recherche impossible : un
        avertissement donne le dossier et la marque, qui la retrouvent à la main (recherche
        Drive `appProperties has { key='eticdocs_copie' and value='<marque>' }`). Ni le nom du
        fichier, qui peut porter celui d'un intervenant (NFR-05), ni rien d'autre.
        """
        _, http_error = _charger_google()
        requete = (
            f"'{_echapper_q(dossier_id)}' in parents and appProperties has "
            f"{{ key='{CLE_MARQUE_COPIE}' and value='{_echapper_q(marque)}' }} "
            "and trashed = false"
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
                    pageSize=10,
                    fields="files(id)",
                )
                .execute(num_retries=self._max_retries)
            )

        journal = {"dossier_id": dossier_id, "marque_copie": marque}
        for attente in ATTENTES_RECHERCHE_COPIE_SECONDES:
            if attente:
                await asyncio.sleep(attente)
            try:
                page = await self._appeler(_chercher, http_error, "retrouver une copie")
                trouvees = [str(f["id"]) for f in page.get("files") or [] if f.get("id")]
                for identifiant in trouvees:
                    await self.supprimer(identifiant)
            except IntegrationError as exc:
                logger.warning(
                    "copie incertaine non traitée : recherche ou corbeille en échec",
                    extra={**journal, **exc.contexte_journal},
                )
                return
            if trouvees:
                logger.info(
                    "copie faite malgré l'échec de files.copy, mise à la corbeille",
                    extra={**journal, "drive_file_ids": trouvees},
                )
                return
        logger.warning("copie peut-être orpheline : introuvable après un échec", extra=journal)

    async def renommer(self, file_id: str, nom: str) -> FichierDrive | None:
        """Renomme un fichier du Drive partagé, sans le déplacer ; rend ses métadonnées, ou
        `None` s'il n'y est plus (`404`).

        Un fichier à la corbeille se renomme aussi : c'est à l'appelant, qui lit `corbeille`,
        de dire si le renommage a encore un sens."""
        _, http_error = _charger_google()

        def _renommer() -> dict[str, Any]:
            return (
                self._service()
                .files()
                .update(
                    fileId=file_id,
                    body={"name": nom},
                    fields=f"{_CHAMPS_FICHIER}, trashed",
                    supportsAllDrives=True,
                )
                .execute(num_retries=self._max_retries)
            )

        try:
            brut = await self._appeler(_renommer, http_error, "renommer un fichier")
        except IntegrationError as exc:
            if exc.status == 404:
                return None
            raise
        return FichierDrive.depuis_api(brut)

    async def exporter_pdf(self, *, file_id: str, nom: str) -> tuple[FichierDrive, bytes]:
        """Exporte un document en PDF **à côté de lui**, dans le même dossier (GEN-05) ; rend le
        fichier déposé et ses octets — l'envoi en signature les relit sans retélécharger.

        Drive n'écrit pas un export dans le Drive : `files.export` rend des octets, qu'on
        reverse aussitôt en fichier. D'où deux appels, et un contenu **en mémoire** — contrairement
        au téléversement d'un import, qui est en flux : l'API plafonne elle-même l'export à 10 Mo
        (« The exported content is limited to 10 MB. »), la borne existe donc déjà et n'est pas
        re-contrôlée ici.

        Le dossier de dépôt est celui du document, **toujours** lu dans ses `parents` : l'appelant
        ne l'a pas. L'export est « à la demande », donc souvent bien après la génération, et le
        dossier d'un document intervenant **n'est pas reconstructible** depuis la base — son nom
        vient du prénom et du nom du contact, qu'ETIC Docs ne persiste pas (MET-18, NFR-05). Le
        seul endroit qui s'en souvienne est le Drive lui-même.

        `nom` est rendu tel quel : c'est l'appelant qui décide du nom du PDF, extension comprise
        (§5.3). `ValueError` si le document n'est plus dans le Drive partagé **ou s'il est à la
        corbeille** — un membre l'a jeté à la main, et y déposer un PDF à côté le ferait vivre
        dans un dossier que personne ne regarde. L'appelant traduit ce refus en erreur métier.

        **`files.export` n'est pas rejoué**, bien qu'il ne modifie rien : son délai
        (`GOOGLE_TIMEOUT_EXPORT_SECONDS`, 40 s) est le plus long de tous, et trois tentatives
        dépasseraient les 90 s après lesquels la carte abandonne. Un export en échec se relance.
        """
        source = await self.fichier(file_id)
        if source is None or source.corbeille or not source.parents:
            raise ValueError(f"Document introuvable dans le Drive partagé : {file_id!r}")
        contenu = await self.exporter_pdf_en_memoire(file_id)
        fichier = await self.televerser(
            dossier_id=source.parents[0], nom=nom, flux=io.BytesIO(contenu), mime_type=MIME_PDF
        )
        return fichier, contenu

    async def exporter_pdf_en_memoire(self, file_id: str) -> bytes:
        """Le PDF d'un document natif Google (Docs, Slides), **sans rien déposer** : les octets
        de `files.export`, que l'analyse d'un document de l'étude envoie au fournisseur d'IA
        (PHA-08) et que `exporter_pdf` dépose à côté du document (GEN-05).

        L'API plafonne l'export à 10 Mo et refuse au-delà (`403 exportSizeLimitExceeded`) : ce
        refus sort en `IntegrationError(code="export_trop_volumineux")`, que l'appelant traduit
        en consigne — exporter le document en PDF et le déposer. Tout autre refus sort comme
        d'ordinaire (`http_<status>`).

        **Pas de rejeu** : son délai (`GOOGLE_TIMEOUT_EXPORT_SECONDS`, 40 s) est le plus long de
        tous, et trois tentatives dépasseraient les 90 s après lesquels la carte abandonne.
        """
        _, http_error = _charger_google()

        def _exporter() -> bytes:
            # `files.export` n'a pas de `supportsAllDrives` : le paramètre n'existe pas sur cette
            # méthode, et l'export fonctionne sur un Drive partagé sans lui.
            try:
                return (
                    self._service(self._delai_export)
                    .files()
                    .export_media(fileId=file_id, mimeType=MIME_PDF)
                    .execute(num_retries=0)
                )
            except http_error as exc:
                if _export_trop_volumineux(exc):
                    raise _ExportTropVolumineuxError from exc
                raise

        try:
            contenu = await self._appeler(_exporter, http_error, "exporter un document en PDF")
        except _ExportTropVolumineuxError as exc:
            raise IntegrationError(
                SERVICE_DRIVE,
                CODE_EXPORT_TROP_VOLUMINEUX,
                "Le Drive refuse d'exporter ce document en PDF : plus de 10 Mo.",
                403,
            ) from exc
        return bytes(contenu or b"")

    async def supprimer(self, file_id: str) -> bool:
        """Met un fichier à la corbeille du Drive partagé. Rend `False` s'il n'y était plus.

        **Corbeille, pas suppression définitive.** `files.delete` exige le rôle *organizer* sur le
        Drive partagé, que le compte de service n'a pas (INT-05, rôle « Gestionnaire de contenu ») ;
        `files.update trashed=true` demande le droit d'édition, qu'il a. Un fichier à la corbeille
        disparaît des listages (`lister` filtre `trashed = false`) et de l'explorateur : c'est bien
        « supprimé du Drive » du point de vue de l'utilisateur, en restant récupérable 30 jours.

        Trois appelants : GEN-06, qui remplace un brouillon régénéré et supprime l'ancien
        fichier ; `corbeille_dossier_etude`, à la suppression d'une étude ; et la
        **compensation** de NFR-06 — un échec après la copie d'un template ne doit pas laisser
        de fichier orphelin. Ce dernier usage explique l'idempotence : un
        `404` signifie que le fichier n'est plus là, donc que le but est atteint. Le faire échouer
        masquerait l'erreur d'origine, celle qu'on est en train de compenser.
        """
        _, http_error = _charger_google()

        def _corbeille() -> dict[str, Any]:
            return (
                self._service()
                .files()
                .update(
                    fileId=file_id,
                    body={"trashed": True},
                    fields="id, trashed",
                    supportsAllDrives=True,
                )
                .execute(num_retries=self._max_retries)
            )

        try:
            await self._appeler(_corbeille, http_error, "mettre un fichier à la corbeille")
        except IntegrationError as exc:
            if exc.status == 404:
                logger.info("fichier déjà absent du Drive", extra={"drive_file_id": file_id})
                return False
            raise
        return True

    async def lister(
        self, *, dossier_id: str, mime_types: Sequence[str] | None = None, limite: int = 200
    ) -> list[FichierDrive]:
        """Liste les fichiers d'un dossier du Drive partagé.

        Réservé aux cas où **Drive fait autorité** sur la liste : le choix du template d'un type
        de document parmi les fichiers de `ETIC Docs/Templates` (ADM-03), que les membres y
        déposent sans qu'ETIC Docs en sache rien. L'explorateur de documents (ADM-01) lit
        PostgreSQL, pas Drive : les métadonnées y vivent (INT-04, §14.3).

        `mime_types` filtre **côté Drive** (`mimeType = 'a' or mimeType = 'b'`) et non après
        coup : la pagination ne compte alors que les fichiers demandés, et un dossier encombré
        d'autres formats ne fait pas déborder `limite` avant d'avoir tout vu.
        """
        clauses = [f"'{_echapper_q(dossier_id)}' in parents", "trashed = false"]
        if mime_types:
            alternatives = " or ".join(f"mimeType = '{_echapper_q(m)}'" for m in mime_types)
            clauses.append(f"({alternatives})")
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
                    fields=_CHAMPS_FICHIER_LU,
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

        - le cache n'est **pas revérifié** : un dossier mis à la corbeille hors de ce processus
          (à la main, ou par la suppression d'une étude traitée par un autre worker) reste
          mémorisé jusqu'au redémarrage, et les téléversements suivants atterriraient dans un
          dossier supprimé. `corbeille_dossier_etude` retire l'entrée du cache de son propre
          processus ; revérifier l'existence à chaque import coûterait un appel Drive par
          document (§14.3) pour un acte d'administration exceptionnel ;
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

    async def _chercher_dossier_etude(
        self, nom: str, *, relire: bool = False
    ) -> tuple[str, str] | None:
        """`(dossier Etudes, dossier de l'étude)` existants, ou `None` — **ne crée rien**, pas
        même `Etudes` : renommer ou jeter le dossier d'une étude sans dépôt n'a rien à faire.
        `relire` ignore le cache pour le dossier de l'étude (voir `_chercher_dossier`)."""
        parent = await self._chercher_dossier(self._racine_id, SOUS_DOSSIER_ETUDES)
        if parent is None:
            return None
        dossier_id = await self._chercher_dossier(parent, nom, relire=relire)
        return None if dossier_id is None else (parent, dossier_id)

    async def _chercher_dossier(
        self, parent_id: str, nom: str, *, relire: bool = False
    ) -> str | None:
        """Sous-dossier existant par son nom, ou `None` — **ne crée rien**. Mémorisé s'il existe.

        `relire` interroge le Drive même si le nom est en cache : avant un geste destructeur,
        une entrée périmée (dossier renommé par un autre worker) désignerait un autre dossier.
        """
        cle = (parent_id, nom)
        if not relire and cle in self._cache_dossiers:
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

    def _service(self, delai: float | None = None) -> Any:
        """Service Drive **propre au thread courant** (`httplib2` n'est pas thread-safe), au
        délai d'une lecture par défaut. À n'appeler que dans une fonction passée à `_appeler`."""
        return self._service_du_thread("drive", "v3", self._timeout if delai is None else delai)


class _ExportTropVolumineuxError(Exception):
    """Marque, levée dans le thread de l'appel, d'un export refusé au-delà de 10 Mo : elle
    traverse `_appeler`, qui ne traduit que les erreurs Google génériques."""


def _export_trop_volumineux(erreur: Any) -> bool:
    """Vrai si l'`HttpError` d'un export dit son dépassement de 10 Mo — la raison structurée
    `exportSizeLimitExceeded` (`error_details[].reason`), jamais un mot cherché dans le corps."""
    return _RAISON_EXPORT_TROP_VOLUMINEUX in _raisons_google(erreur)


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


#: Raisons structurées d'un `403` de Google qui disent un quota, pas un droit manquant.
_RAISONS_QUOTA: Final[frozenset[str]] = frozenset(
    {
        "rateLimitExceeded",
        "userRateLimitExceeded",
        "dailyLimitExceeded",
        "quotaExceeded",
        "storageQuotaExceeded",
        "sharingRateLimitExceeded",
    }
)


def _motif_google(exc: Any) -> str | None:
    """Le motif d'un refus de Google : son message, et ses raisons structurées
    (`error_details[].reason`, ex. `insufficientFilePermissions`), nettoyés."""
    texte = str(getattr(exc, "reason", "") or "").strip()
    if raisons := _raisons_google(exc):
        texte = f"{texte} [{', '.join(raisons)}]" if texte else ", ".join(raisons)
    return nettoyer_motif(texte)


def _raisons_google(exc: Any) -> list[str]:
    """Les raisons structurées d'un refus de Google, dans son ordre et sans doublon :
    `error_details` de `HttpError`, soit les `errors[].reason` de Drive (« Resolve errors »)."""
    details = getattr(exc, "error_details", None)
    if not isinstance(details, list):
        # `HttpError` ne remplit `error_details` que si l'enveloppe porte aussi `message` :
        # les raisons se relisent alors dans le corps.
        try:
            erreur = json.loads(getattr(exc, "content", b"") or b"{}").get("error") or {}
            details = erreur.get("errors") or erreur.get("details") or []
        except (ValueError, AttributeError):
            details = []
        if not isinstance(details, list):
            return []
    raisons = (d.get("reason") for d in details if isinstance(d, dict))
    return list(dict.fromkeys(r for r in raisons if isinstance(r, str) and r))


def _quota_depasse(exc: Any) -> bool:
    """Le refus de Google dit-il un quota ? Par ses seules raisons structurées, jamais par un
    mot cherché dans son message (cahier NFR-06)."""
    return not _RAISONS_QUOTA.isdisjoint(_raisons_google(exc))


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
