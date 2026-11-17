"""Configuration applicative — contrat `ARCHITECTURE.md` §3.2.

Toutes les variables viennent de l'environnement (NFR-02) ; aucune n'est commitee. Les valeurs
par defaut ne couvrent que ce qui n'est pas un secret : une URL publique, un code d'application,
un timeout. **Tout secret vaut la chaine vide par defaut**, c'est-a-dire « absent » — jamais une
valeur utilisable, pour qu'un oubli de configuration echoue bruyamment plutot que de produire une
application fonctionnelle mais forgeable.

La garde `check_startup_configuration()` est appelee dans le `lifespan`, AVANT que l'application
serve la moindre requete : une API qui repond « healthy » avec des sessions forgeables est le
pire mode de panne.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Final, Literal

from etic_auth.config import LONGUEUR_MIN_SECRET_SESSION, OCTETS_CLE_CHIFFREMENT
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environnement = Literal["dev", "staging", "prod"]
ModeAuth = Literal["etic_members", "mock"]
NiveauLog = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
FournisseurSignatureConfigure = Literal["aucun", "factice", "liveconsent"]

# URL de base de donnees de developpement : volontairement **sans identifiants** (authentification
# locale peer/trust). Elle sert de commodite en dev et figure dans la liste des marqueurs de
# depot ci-dessous, donc un deploiement staging/prod qui l'oublierait refuse de demarrer.
DATABASE_URL_DEV: Final[str] = "postgresql+psycopg://localhost:5432/eticdocs"

# Valeurs « placeholder » que `.env.example` est autorise a contenir. Un secret laisse a l'une de
# ces valeurs est traite comme absent (NFR-02). Celles que reconnaissent deja
# `_PREFIXES_PLACEHOLDER` ou `_MOTIF_PLACEHOLDER_INTERNE` (`change-me`, `a-changer`,
# `votre-secret`...) n'y sont pas repetees.
#
# /!\ CONTRAT AVEC `.env.example` : toute valeur d'exemple ecrite dans ce fichier DOIT etre
# reconnue ici — soit litteralement dans cet ensemble, soit par `_PREFIXES_PLACEHOLDER`, soit par
# `_MOTIF_PLACEHOLDER_INTERNE`. Sans quoi la garde de demarrage ne la detectera pas et un
# deploiement partira avec un secret d'exemple. `.env.example` applique la convention `CHANGEME_`,
# couverte par le motif interne ci-dessous.
PLACEHOLDERS_SECRETS: Final[frozenset[str]] = frozenset(
    {
        "",
        "to-change",
        "todo",
        "placeholder",
        "secret",
        "xxx",
        "xxxxx",
        "dummy",
        "test",
        DATABASE_URL_DEV,
    }
)

_PREFIXES_PLACEHOLDER: Final[tuple[str, ...]] = ("change", "remplacer", "replace-", "<", "...")

# Marqueurs cherches **n'importe ou** dans la valeur, et pas seulement en tete. Indispensable
# pour les valeurs composites : `.env.example` fournit
# `DATABASE_URL=postgresql+psycopg://eticdocs_app:CHANGEME_APP_DB_PASSWORD@etic-data-cb7s2d:5432/eticdocs`,
# ou le placeholder est enfoui au milieu d'une URL parfaitement bien formee. Les motifs sont
# suffisamment specifiques (`changeme`, `a-changer`...) pour qu'un secret aleatoire reel ne les
# declenche pas.
_MOTIF_PLACEHOLDER_INTERNE: Final[re.Pattern[str]] = re.compile(
    r"changeme|change[-_]me|a[-_]changer|remplacer|votre[-_]|your[-_](secret|key|token)|<[^>]+>",
    re.IGNORECASE,
)


def _est_placeholder(valeur: str) -> bool:
    """Vrai si la valeur est vide, un marqueur connu, ou contient un marqueur du depot."""
    normalisee = valeur.strip().lower()
    if normalisee in PLACEHOLDERS_SECRETS:
        return True
    if _MOTIF_PLACEHOLDER_INTERNE.search(valeur):
        return True
    return normalisee.startswith(_PREFIXES_PLACEHOLDER)


class Settings(BaseSettings):
    """Variables d'environnement d'ETIC Docs (`ARCHITECTURE.md` §3.2, `.env.example`)."""

    model_config = SettingsConfigDict(
        # `.env.example` documente un `.env` **a la racine du depot**, alors que le backend
        # s'execute depuis `backend/`. Les deux emplacements sont donc lus, le plus proche
        # l'emportant ; un fichier absent est ignore sans erreur. En conteneur, la configuration
        # vient de l'environnement injecte par docker-compose et aucun de ces fichiers n'existe.
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        # Les variables inconnues sont ignorees : le conteneur partage l'environnement du VPS,
        # et une variable d'un autre service ne doit pas empecher ETIC Docs de demarrer.
        extra="ignore",
    )

    # --- Application ---------------------------------------------------------------------
    APP_ENV: Environnement = "dev"
    LOG_LEVEL: NiveauLog = "INFO"

    # --- Base de donnees -----------------------------------------------------------------
    # Les tests surchargent cette valeur par une URL SQLite en memoire (ARCHITECTURE.md §11).
    DATABASE_URL: str = DATABASE_URL_DEV

    # --- Session admin (AUTH-01) ----------------------------------------------------------
    # Signe le cookie de session, et rien d'autre : il ne chiffre rien (`ENCRYPTION_KEY`).
    SESSION_SECRET: str = ""

    # --- Chiffrement au repos (NFR-02) ----------------------------------------------------
    # 32 octets en hexadecimal (`openssl rand -hex 32`), dont derivent les cles AES-256-GCM des
    # jetons de session (`etic_auth`) et des secrets d'integration (`core/chiffrement.py`).
    # Distincte de `SESSION_SECRET`, comme `BACKUP_S3_ENCRYPTION_KEY` chez ETIC Members : faire
    # tourner le secret de signature ne rend rien illisible, et l'inverse.
    ENCRYPTION_KEY: str = ""

    # --- URLs publiques ------------------------------------------------------------------
    ADMIN_BASE_URL: str = "https://docs.etic-insa.com"
    # CSV et non `list[str]` : pydantic-settings tente un `json.loads` sur tout champ complexe
    # lu depuis l'environnement et leverait avant meme d'atteindre un validateur. Le parsing est
    # expose par la propriete `origines_cors`.
    CORS_ORIGINS: str = "http://localhost:5173"

    # --- ETIC Members (SSO + annuaire) ----------------------------------------------------
    ETIC_MEMBERS_API: str = "https://auth.etic-insa.com"
    # Seule URL d'autorisation depuis le contrat 2.0 : l'ancienne page de l'admin est supprimée.
    ETIC_MEMBERS_AUTHORIZE_URL: str = "https://auth.etic-insa.com/api/v1/auth/sso/authorize"
    ETIC_APP_CODE: str = "eticdocs"
    # Secret d'application serveur-a-serveur : ne quitte jamais le backend (AUTH-01).
    ETIC_APP_SECRET: str = ""

    # --- HubSpot -------------------------------------------------------------------------
    # Secret client de l'app privee : verification de la signature v3 (AUTH-03, NFR-01).
    HUBSPOT_APP_SECRET: str = ""
    HUBSPOT_PRIVATE_APP_TOKEN: str = ""
    HUBSPOT_API_BASE: str = "https://api.hubapi.com"
    # Identifiant du portail HubSpot d'ETIC (Hub ID) : seul portail dont la carte est acceptee.
    # `hubspot_user_id` n'est unique qu'au sein d'un portail (`auth/hubspot_signature.py`).
    # Pas un secret, mais exige hors dev comme eux (`check_startup_configuration`).
    HUBSPOT_PORTAL_ID: str = ""

    # --- Google Drive --------------------------------------------------------------------
    # JSON complet du compte de service (INT-05), passe en une seule variable.
    GOOGLE_SERVICE_ACCOUNT_JSON: str = ""
    GOOGLE_SHARED_DRIVE_ID: str = ""
    # Dossier du Drive partage sous lequel toute l'arborescence est creee (INT-03). Vide = racine
    # du Drive partage. Sert aujourd'hui a confiner les ecritures dans « ETIC Docs TEMPORARY ».
    GOOGLE_DRIVE_ROOT_FOLDER_ID: str = ""

    # --- Signature electronique (Lot 3, INTEGRATIONS.md §4) -------------------------------
    # `aucun` : envoi en signature desactive (defaut hors dev : un deploiement sans identifiants
    # demarre, sans proposer l'action) ; `factice` : double en memoire, sans reseau, admis en dev
    # seulement (defaut en dev) ; `liveconsent` exige ses trois identifiants
    # (`check_startup_configuration`). Valeur retenue : `fournisseur_signature`.
    SIGNATURE_FOURNISSEUR: FournisseurSignatureConfigure | None = None
    LIVECONSENT_API_BASE: str = "https://api.liveconsent.com/LCSWS"
    # Adresse e-mail du compte LiveConsent qui porte l'abonnement (pas un secret).
    LIVECONSENT_USERNAME: str = ""
    # Cle developpeur fournie par le support LiveConsent, et cle secrete du compte.
    LIVECONSENT_DEVELOPER_KEY: str = ""
    LIVECONSENT_SECRET_KEY: str = ""
    # Periode du balayage de secours des dossiers ouverts (SIG-05), en minutes ; 0 le desactive
    # (la suite de tests). Sans objet quand la signature est desactivee.
    SIGNATURE_BALAYAGE_MINUTES: int = Field(default=60, ge=0, le=1440)

    # --- Slack (INTEGRATIONS.md §8) --------------------------------------------------------
    # Jeton de bot (`xoxb-…`) de l'app Slack « ETIC Docs », installee dans l'espace de travail.
    # Vide : le canal Slack des intervenants n'est pas propose sur la carte, et l'API le refuse.
    SLACK_BOT_TOKEN: str = ""
    # Jeton d'utilisateur (`xoxp-…`) d'un compte administrateur de l'espace, qui a installe la
    # meme app : il ne sert qu'aux invitations au canal des intervenants,
    # le bot ne pouvant pas inviter un compte invite. Vide : le bot invite.
    SLACK_USER_TOKEN: str = ""

    # --- Appels externes (NFR-07) ---------------------------------------------------------
    EXTERNAL_TIMEOUT_SECONDS: float = Field(default=10.0, gt=0)
    EXTERNAL_MAX_RETRIES: int = Field(default=2, ge=0, le=10)
    # Delais Google des trois appels lourds, jamais rejoues (`INTEGRATIONS.md` §3.3). Les
    # lectures Google gardent `EXTERNAL_TIMEOUT_SECONDS`. Bornes sous les 90 s de la carte.
    GOOGLE_TIMEOUT_COPIE_SECONDS: float = Field(default=20.0, gt=0, lt=90)
    GOOGLE_TIMEOUT_LOT_SECONDS: float = Field(default=20.0, gt=0, lt=90)
    GOOGLE_TIMEOUT_EXPORT_SECONDS: float = Field(default=40.0, gt=0, lt=90)

    # --- Diagnostic de latence de la carte (`core/chronometrage.py`) ----------------------
    # Durée, vue par la carte, à partir de laquelle elle journalise un appel avec le relevé du
    # serveur. 0 : tout appel est journalisé (environnement de test, `scripts/carte-locale.sh`).
    CARTE_SEUIL_LENT_MS: int = Field(default=1500, ge=0)

    # --- Mode d'authentification -----------------------------------------------------------
    # `mock` est reserve aux tests et au poste de developpement : refuse hors `APP_ENV=dev` par
    # la garde de demarrage (NFR-01), `staging` compris. Il ne fixe que les droits d'une requete
    # de carte (en-tetes `X-Mock-*`, `auth/deps.py`) : l'admin passe toujours par la session.
    AUTH_MODE: ModeAuth = "etic_members"

    @field_validator("LOG_LEVEL", mode="before")
    @classmethod
    def _normaliser_niveau_log(cls, valeur: Any) -> Any:
        """Accepte `info`, `Info`, `INFO` : une casse inattendue ne bloque pas un deploiement."""
        return valeur.upper() if isinstance(valeur, str) else valeur

    @field_validator("HUBSPOT_PORTAL_ID", mode="before")
    @classmethod
    def _sans_espaces(cls, valeur: Any) -> Any:
        return valeur.strip() if isinstance(valeur, str) else valeur

    @field_validator("APP_ENV", "AUTH_MODE", "SIGNATURE_FOURNISSEUR", mode="before")
    @classmethod
    def _normaliser_minuscules(cls, valeur: Any) -> Any:
        return valeur.strip().lower() if isinstance(valeur, str) else valeur

    @field_validator(
        "ADMIN_BASE_URL",
        "ETIC_MEMBERS_API",
        "HUBSPOT_API_BASE",
        "LIVECONSENT_API_BASE",
        mode="before",
    )
    @classmethod
    def _sans_slash_final(cls, valeur: Any) -> Any:
        """Normalise les bases d'URL : `f"{base}/chemin"` ne doit jamais produire `//chemin`."""
        return valeur.rstrip("/") if isinstance(valeur, str) else valeur

    # --- Proprietes derivees ----------------------------------------------------------------

    @property
    def origines_cors(self) -> list[str]:
        """Origines autorisees du front admin, parsees depuis le CSV `CORS_ORIGINS`."""
        return [
            origine.strip().rstrip("/")
            for origine in self.CORS_ORIGINS.split(",")
            if origine.strip()
        ]

    @property
    def est_production(self) -> bool:
        return self.APP_ENV == "prod"

    @property
    def est_dev(self) -> bool:
        return self.APP_ENV == "dev"

    @property
    def fournisseur_signature(self) -> FournisseurSignatureConfigure:
        """`SIGNATURE_FOURNISSEUR`, ou son defaut : `factice` en dev, `aucun` ailleurs."""
        if self.SIGNATURE_FOURNISSEUR is not None:
            return self.SIGNATURE_FOURNISSEUR
        return "factice" if self.est_dev else "aucun"

    @property
    def signature_disponible(self) -> bool:
        """Vrai si l'envoi en signature est propose (un fournisseur est configure)."""
        return self.fournisseur_signature != "aucun"

    @property
    def slack_disponible(self) -> bool:
        """Vrai si le canal Slack des intervenants est propose (un jeton de bot est configure)."""
        return bool(self.SLACK_BOT_TOKEN.strip())

    @property
    def mode_mock_interdit(self) -> bool:
        """Vrai si `AUTH_MODE=mock` est demande hors `dev` — **seule** regle, lue par les deux
        verrous (`check_startup_configuration`, `auth.deps.mode_mock_actif`).

        Seul `dev` l'admet (la suite de tests tourne en `dev`) : une recette `staging` exposee
        en mode `mock` donnerait `manage` a quiconque envoie les en-tetes de simulation.
        """
        return self.AUTH_MODE == "mock" and not self.est_dev

    @property
    def cookie_https_uniquement(self) -> bool:
        """`https_only` du cookie de session : actif partout sauf en dev (pas de TLS en local)."""
        return not self.est_dev


#: Prefixe d'un jeton de bot Slack, le seul admis dans `SLACK_BOT_TOKEN`.
PREFIXE_JETON_BOT_SLACK: Final[str] = "xoxb-"
#: Prefixe d'un jeton d'utilisateur Slack, le seul admis dans `SLACK_USER_TOKEN`.
PREFIXE_JETON_UTILISATEUR_SLACK: Final[str] = "xoxp-"


def lire_cle_chiffrement(valeur: str) -> bytes:
    """32 octets depuis l'hexadecimal de `ENCRYPTION_KEY` ; `ValueError` sinon.

    Meme regle que `parse_key` d'ETIC Members (`core/backup_crypto.py`) et que
    `etic_auth.lire_cle_chiffrement` : de l'hexadecimal, `OCTETS_CLE_CHIFFREMENT` octets
    exactement, jamais derive d'un mot de passe. Celle-ci nomme la variable dans son message,
    qui ne cite pas la valeur : seule lecture de la cle dans ETIC Docs (`auth/sso.py` compris).
    """
    try:
        cle = bytes.fromhex(valeur.strip())
    except ValueError:
        raise ValueError("ENCRYPTION_KEY n'est pas de l'hexadecimal") from None
    if len(cle) != OCTETS_CLE_CHIFFREMENT:
        raise ValueError(
            f"ENCRYPTION_KEY fait {len(cle)} octets, {OCTETS_CLE_CHIFFREMENT} attendus "
            "(openssl rand -hex 32)"
        )
    return cle


@lru_cache
def get_settings() -> Settings:
    """Instance unique de configuration.

    Mise en cache : le cout n'est pas la lecture de l'environnement mais la garantie qu'un meme
    processus voit une configuration stable. Les tests appellent `get_settings.cache_clear()`
    apres avoir modifie l'environnement (`ARCHITECTURE.md` §11).
    """
    return Settings()


# --------------------------------------------------------------------------------------------
# Garde de demarrage (NFR-01, NFR-02)
# --------------------------------------------------------------------------------------------

# Secrets exiges des le demarrage, quel que soit l'environnement : la session de l'admin
# (`auth/sso.py`, `etic_auth`) ne se construit pas sans eux — cookie signe, jetons chiffres,
# identifiants d'application aupres d'ETIC Members. Le poste de developpement et la demo les
# fournissent aussi (`.env.example`).
_SECRETS_TOUJOURS_REQUIS: Final[tuple[str, ...]] = (
    "SESSION_SECRET",
    "ENCRYPTION_KEY",
    "ETIC_APP_SECRET",
)

# Secrets exiges hors `dev` uniquement. Compromis assume : exiger un vrai jeton HubSpot ou un
# compte de service Google pour lancer l'application en local rendrait le developpement
# impossible sans identifiants de production. En dev, ces integrations echouent explicitement au
# premier appel (NFR-06) plutot qu'au demarrage.
_SECRETS_REQUIS_HORS_DEV: Final[tuple[str, ...]] = (
    "DATABASE_URL",
    "HUBSPOT_APP_SECRET",
    "HUBSPOT_PRIVATE_APP_TOKEN",
    "GOOGLE_SERVICE_ACCOUNT_JSON",
    "GOOGLE_SHARED_DRIVE_ID",
)

# Identifiants du prestataire de signature, exiges hors dev quand `SIGNATURE_FOURNISSEUR` le
# designe (c'est le seul choix admis hors dev). Le nom d'utilisateur n'est pas un secret, mais
# sans lui l'authentification echoue a chaque envoi : il est exige comme eux.
_IDENTIFIANTS_LIVECONSENT: Final[tuple[str, ...]] = (
    "LIVECONSENT_USERNAME",
    "LIVECONSENT_DEVELOPER_KEY",
    "LIVECONSENT_SECRET_KEY",
)

# Comment obtenir une valeur, quand `.env.example` ne suffit pas a le dire.
_INDICATIONS_SECRETS: Final[dict[str, str]] = {
    "ENCRYPTION_KEY": (
        "(32 octets en hexadecimal : `openssl rand -hex 32`, distincte de SESSION_SECRET ; "
        "une cle neuve rend illisibles les sessions ouvertes et la cle API du fournisseur "
        "d'IA, a ressaisir dans les parametres)"
    ),
}

# Longueur minimale du secret de session, partout : celle qu'exige `etic_auth` (32 caracteres,
# soit `python -c "import secrets; print(secrets.token_urlsafe(32))"`, la commande documentee).
_LONGUEUR_MIN_SESSION_SECRET: Final[int] = LONGUEUR_MIN_SECRET_SESSION

_MOTIF_PORTAL_ID: Final[re.Pattern[str]] = re.compile(r"[0-9]+")

_MOTIF_ORIGINE_LOCALE: Final[re.Pattern[str]] = re.compile(
    r"^https?://(localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0)(:\d+)?$", re.IGNORECASE
)


def check_startup_configuration(settings: Settings) -> None:
    """Leve `RuntimeError` si un secret requis est absent ou reste au placeholder du depot.

    Appelee dans le lifespan AVANT que l'app serve la moindre requete (NFR-02).
    Une API qui repond « healthy » avec des sessions forgeables est le pire mode de panne.

    Verifie aussi (NFR-01) qu'aucun mode de contournement d'authentification n'est actif hors
    developpement : `AUTH_MODE=mock` avec `APP_ENV=staging` ou `prod` est refuse
    categoriquement.

    Tous les problemes sont collectes puis signales **en une seule fois** : corriger un
    deploiement variable par variable, redemarrage apres redemarrage, est une perte de temps
    evitable.
    """
    problemes: list[str] = []

    # 1. Aucun mode de contournement hors developpement (NFR-01) — `staging` compris.
    if settings.mode_mock_interdit:
        problemes.append(
            f"AUTH_MODE={settings.AUTH_MODE!r} est interdit avec APP_ENV={settings.APP_ENV} : le "
            "mode 'mock' contourne l'authentification ETIC Members et est reserve aux tests et "
            "au developpement local (APP_ENV=dev, NFR-01). Definir AUTH_MODE=etic_members."
        )

    # 2. Secrets requis.
    requis: list[str] = list(_SECRETS_TOUJOURS_REQUIS)
    if not settings.est_dev:
        requis.extend(_SECRETS_REQUIS_HORS_DEV)
        if settings.fournisseur_signature == "liveconsent":
            requis.extend(_IDENTIFIANTS_LIVECONSENT)

    for nom in requis:
        valeur = str(getattr(settings, nom, "") or "")
        if _est_placeholder(valeur):
            detail = "absente" if not valeur.strip() else "laissee a une valeur d'exemple"
            problemes.append(
                f"{nom} : variable {detail}. Renseigner une valeur reelle "
                f"{_INDICATIONS_SECRETS.get(nom, '(voir .env.example)')} - l'application ne "
                "demarre pas sans elle (NFR-02)."
            )

    # 3. Base de donnees : SQLite est le moteur de la suite de tests (ARCHITECTURE.md §11), pas
    # un moteur de deploiement. Servir du trafic reel sur un fichier — ou pire, sur `:memory:` —
    # produirait une application parfaitement fonctionnelle qui perd tout au redemarrage.
    if not settings.est_dev and settings.DATABASE_URL.startswith("sqlite"):
        problemes.append(
            f"DATABASE_URL : moteur SQLite ({settings.DATABASE_URL!r}) interdit hors dev. "
            "ETIC Docs s'appuie sur PostgreSQL (JSONB, index GIN) - voir DATABASE.md."
        )

    # 4. Robustesse du secret de session : un secret court est signable par force brute.
    if (
        settings.SESSION_SECRET
        and not _est_placeholder(settings.SESSION_SECRET)
        and len(settings.SESSION_SECRET) < _LONGUEUR_MIN_SESSION_SECRET
    ):
        problemes.append(
            f"SESSION_SECRET : {len(settings.SESSION_SECRET)} caracteres, minimum "
            f"{_LONGUEUR_MIN_SESSION_SECRET}. Generer avec "
            '`python -c "import secrets; print(secrets.token_urlsafe(32))"`.'
        )

    # 5. Cle de chiffrement au repos (NFR-02) : bien formee, et distincte du secret de
    # signature — l'une et l'autre doivent pouvoir tourner seules.
    cle = settings.ENCRYPTION_KEY
    # Une valeur absente ou d'exemple est deja signalee (point 2).
    if not _est_placeholder(cle):
        try:
            lire_cle_chiffrement(cle)
        except ValueError as erreur:
            problemes.append(f"{erreur} : la cle de chiffrement au repos est inutilisable.")
    if cle.strip() and cle.strip().lower() == settings.SESSION_SECRET.strip().lower():
        problemes.append(
            "ENCRYPTION_KEY et SESSION_SECRET sont identiques : le secret qui signe le cookie ne "
            "doit pas etre celui qui chiffre les jetons et la cle API du fournisseur d'IA."
        )

    # 6. Surface CORS en production : une origine locale ou en clair signee avec
    # `allow_credentials=True` ouvrirait la session admin a n'importe quelle page locale.
    if settings.est_production:
        origines = settings.origines_cors
        if not origines:
            problemes.append(
                "CORS_ORIGINS : aucune origine declaree en production ; le front admin ne "
                "pourra pas appeler l'API. Declarer au minimum l'origine de ADMIN_BASE_URL."
            )
        for origine in origines:
            if _MOTIF_ORIGINE_LOCALE.match(origine) or origine.startswith("http://"):
                problemes.append(
                    f"CORS_ORIGINS : origine {origine!r} interdite en production "
                    "(origine locale ou non chiffree) - les cookies de session sont envoyes "
                    "avec les requetes cross-origin autorisees."
                )
        if not settings.ADMIN_BASE_URL.startswith("https://"):
            problemes.append(
                f"ADMIN_BASE_URL : {settings.ADMIN_BASE_URL!r} doit etre en HTTPS en production "
                "(liens profonds de la carte HubSpot, HUB-05)."
            )

    # 7. Transport vers ETIC Members : le secret d'application et les jetons voyagent a chaque
    # appel. En clair, n'importe quel saut reseau les lirait (AUTHENTICATION.md §6).
    if not settings.est_dev:
        for nom in ("ETIC_MEMBERS_API", "ETIC_MEMBERS_AUTHORIZE_URL"):
            valeur = str(getattr(settings, nom))
            if not valeur.startswith("https://"):
                problemes.append(
                    f"{nom} : {valeur!r} doit etre en HTTPS hors dev - le secret d'application "
                    "et les jetons ETIC Members ne transitent jamais en clair."
                )

    # 8. Portail HubSpot (AUTH-03) : `hubspot_user_id` n'est unique qu'au sein d'un portail, et
    # `liaisons_compte` le tient pour unique globalement. Sans portail attendu, une installation
    # de l'app sur un second portail (sandbox, reprise) ferait partager une liaison a deux
    # utilisateurs distincts. Un Hub ID est un entier : toute autre valeur est une erreur.
    if not settings.est_dev and not _MOTIF_PORTAL_ID.fullmatch(settings.HUBSPOT_PORTAL_ID):
        detail = "absente" if not settings.HUBSPOT_PORTAL_ID else "non numerique"
        problemes.append(
            f"HUBSPOT_PORTAL_ID : variable {detail}. Renseigner le Hub ID du portail HubSpot "
            "d'ETIC (voir .env.example) - les requetes de la carte venant d'un autre portail "
            "sont refusees (AUTH-03)."
        )

    # 9. Signature electronique (Lot 3) : le double `factice` ne signe rien — hors dev, il
    # ferait passer pour envoye un document que personne n'a recu. `aucun` (defaut hors dev)
    # demarre sans proposer l'envoi. Les identifiants du prestataire voyagent a chaque
    # authentification : jamais en clair.
    if not settings.est_dev:
        if settings.fournisseur_signature == "factice":
            problemes.append(
                f"SIGNATURE_FOURNISSEUR=factice est interdit avec APP_ENV={settings.APP_ENV} : "
                "le fournisseur factice n'envoie rien et est reserve au developpement. "
                "Definir SIGNATURE_FOURNISSEUR=liveconsent, ou aucun pour desactiver l'envoi "
                "en signature (EXPLOITATION.md §1)."
            )
        elif (
            settings.fournisseur_signature == "liveconsent"
            and not settings.LIVECONSENT_API_BASE.startswith("https://")
        ):
            problemes.append(
                f"LIVECONSENT_API_BASE : {settings.LIVECONSENT_API_BASE!r} doit etre en HTTPS "
                "hors dev - la cle secrete du prestataire ne transite jamais en clair."
            )

    # 10. Slack : facultatif, vide le desactive. Renseigne, ce doit etre un jeton de bot — un
    # jeton d'utilisateur (`xoxp-`) n'a sa place que dans `SLACK_USER_TOKEN`, et une valeur
    # d'exemple echouerait a chaque clic plutot qu'au demarrage. Le jeton d'utilisateur, lui
    # aussi facultatif, ne sert qu'aux invitations et seulement avec le jeton de bot : un jeton
    # de bot a sa place n'inviterait toujours pas les comptes invites.
    jeton_slack = settings.SLACK_BOT_TOKEN.strip()
    jeton_utilisateur = settings.SLACK_USER_TOKEN.strip()
    for variable, jeton, prefixe, libelle in (
        ("SLACK_BOT_TOKEN", jeton_slack, PREFIXE_JETON_BOT_SLACK, "Bot User OAuth Token"),
        (
            "SLACK_USER_TOKEN",
            jeton_utilisateur,
            PREFIXE_JETON_UTILISATEUR_SLACK,
            "User OAuth Token",
        ),
    ):
        if not jeton:
            continue
        if not settings.est_dev and _est_placeholder(jeton):
            problemes.append(
                f"{variable} : variable laissee a une valeur d'exemple. Renseigner le « {libelle} »"
                " de l'app Slack, ou la laisser vide (EXPLOITATION.md §1)."
            )
        elif not jeton.startswith(prefixe):
            problemes.append(
                f"{variable} : ce n'est pas un jeton « {prefixe}… ». Renseigner le « {libelle} » "
                "de l'app Slack (EXPLOITATION.md §1)."
            )
    if jeton_utilisateur and not jeton_slack:
        problemes.append(
            "SLACK_USER_TOKEN : renseigne sans SLACK_BOT_TOKEN. Renseigner aussi le jeton de bot "
            "de l'app Slack, ou vider les deux (EXPLOITATION.md §1)."
        )

    if problemes:
        details = "\n".join(f"  - {probleme}" for probleme in problemes)
        raise RuntimeError(
            "Configuration de demarrage invalide - ETIC Docs refuse de demarrer "
            f"(APP_ENV={settings.APP_ENV}) :\n{details}"
        )
