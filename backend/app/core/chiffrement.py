"""Chiffrement au repos des valeurs sensibles persistées — NFR-02.

Les **secrets d'intégration réglés par un administrateur** — la clé API du fournisseur d'IA
(ADM-04, INT-09) — sont chiffrés en AES-256-GCM avec une clé dérivée par HKDF-SHA256 de
`ENCRYPTION_KEY`. Les jetons ETIC Members de la session serveur (AUTH-01) le sont par
`etic_auth`, avec la même clé maîtresse et son propre contexte HKDF.

**Une clé dédiée, jamais `SESSION_SECRET`** : comme ETIC Members, qui chiffre ses sauvegardes
avec une clé de 32 octets fournie en hexadécimal (`BACKUP_S3_ENCRYPTION_KEY`) et distincte de
ses secrets de signature. Faire tourner le secret qui signe le cookie ne rend donc rien
illisible ; changer `ENCRYPTION_KEY`, en revanche, rend illisibles les sessions ouvertes et la
clé Claude enregistrée — sans lecture de l'ancienne clé : on se reconnecte, et un
administrateur ressaisit la clé dans les paramètres.

**Un contexte HKDF par usage** : la même clé maîtresse donne deux clés distinctes, et un
chiffré déplacé d'une table à l'autre ne se déchiffre pas.

Chaque chiffré est aussi **lié** à ce qu'il accompagne (`lie_a`, authentifié en AAD) :
l'empreinte de la clé de session pour un jeton, la clé du paramètre pour un secret. Recopié
ailleurs, il ne se déchiffre pas davantage.

L'**enveloppe de secret** (`enveloppe`) est la forme sous laquelle un secret vit dans une
colonne JSON : le chiffré, et un aperçu des premiers caractères — le seul fragment que
l'API et l'écran ont le droit de restituer (NFR-02). Rien d'autre ne sort d'ici en clair.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Final

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings, lire_cle_chiffrement

#: Caractères de la partie aléatoire montrés au début et à la fin de l'aperçu (NFR-02,
#: ADM-04) : ceux que la Console du fournisseur d'IA affiche, pour reconnaître la clé d'un
#: coup d'œil dans sa liste de clés.
_DEBUT_APERCU: Final[int] = 3
_FIN_APERCU: Final[int] = 4

#: Partie aléatoire en deçà de laquelle un secret n'exhibe **aucun** caractère : l'aperçu
#: n'en montre jamais plus du quart (une clé du fournisseur en compte près de cent).
_LONGUEUR_MIN_APERCU: Final[int] = 4 * (_DEBUT_APERCU + _FIN_APERCU)

#: Points de suspension de l'aperçu, ceux de la Console. Ils ne figurent dans aucune clé :
#: une valeur qui les porte est un aperçu renvoyé, jamais une clé saisie.
SUITE_APERCU: Final[str] = "..."

#: Champs de l'enveloppe d'un secret rangée dans une colonne JSON.
CHAMP_CHIFFRE: Final[str] = "chiffre"
CHAMP_APERCU: Final[str] = "apercu"
#: Identifiant de la clé maîtresse qui a chiffré l'enveloppe (`identifiant_cle`).
CHAMP_CLE: Final[str] = "cle"
#: Drapeau de la vue publique : « ce champ porte un secret, en écriture seule ».
CHAMP_SECRET: Final[str] = "secret"
#: Drapeau de la vue publique : faux quand le secret est à ressaisir (`vue_publique`).
CHAMP_LISIBLE: Final[str] = "lisible"

#: Domaine de l'identifiant de clé : une empreinte de `ENCRYPTION_KEY` qui ne sert qu'à
#: reconnaître la clé.
_DOMAINE_IDENTIFIANT: Final[bytes] = b"eticdocs/identifiant-cle/v1\0"

#: Taille du nonce AES-GCM (96 bits, la taille recommandée).
_OCTETS_NONCE: Final[int] = 12


def cle_chiffrement() -> bytes:
    """Clé maîtresse dont dérivent toutes les clés de chiffrement au repos (NFR-02).

    `ENCRYPTION_KEY` décodée. Absente ou mal formée, elle lève `ValueError` : la garde de
    démarrage l'a déjà refusée, et rien ne se chiffre avec une clé devinée.
    """
    return lire_cle_chiffrement(get_settings().ENCRYPTION_KEY)


def identifiant_cle() -> str:
    """Identifiant **non secret** de la clé maîtresse courante : 64 bits d'une empreinte.

    Rangé dans chaque enveloppe, il dit sans rien déchiffrer si le secret a été chiffré avec
    la clé d'aujourd'hui. Une clé aléatoire de 256 bits ne se retrouve pas depuis son empreinte.
    """
    return hashlib.sha256(_DOMAINE_IDENTIFIANT + cle_chiffrement()).hexdigest()[:16]


@lru_cache(maxsize=8)
def _aead(cle: bytes, contexte: bytes) -> AESGCM:
    """Clé AES-256 dérivée de `cle` pour `contexte`, mémorisée par couple.

    Le couple entier est la clé du cache : deux contextes partagent la même clé maîtresse et
    doivent donner deux clés — un cache indexé sur la seule clé maîtresse les confondrait.
    """
    derivee = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=contexte)
    return AESGCM(derivee.derive(cle))


@dataclass(frozen=True)
class Chiffreur:
    """Chiffrement authentifié d'une valeur destinée à une colonne (AES-256-GCM).

    `contexte` (HKDF) et `prefixe` (marqueur de version du format) sont **le contrat** d'un
    usage : une valeur déjà en base ne se relit que si les deux restent identiques.
    """

    contexte: bytes
    prefixe: str

    def chiffrer(self, clair: str, *, lie_a: str) -> str:
        """Nonce aléatoire ; `lie_a` est authentifié sans être stocké."""
        nonce = os.urandom(_OCTETS_NONCE)
        chiffre = self._aead().encrypt(nonce, clair.encode("utf-8"), lie_a.encode("utf-8"))
        return self.prefixe + base64.urlsafe_b64encode(nonce + chiffre).decode("ascii")

    def dechiffrer(self, valeur: str, *, lie_a: str) -> str | None:
        """Valeur en clair, ou `None` si elle est illisible — clé changée, ligne altérée,
        chiffré recopié d'un autre enregistrement. L'appelant décide de ce qu'il en fait."""
        if not isinstance(valeur, str) or not valeur.startswith(self.prefixe):
            return None
        try:
            brut = base64.urlsafe_b64decode(valeur[len(self.prefixe) :])
            clair = self._aead().decrypt(
                brut[:_OCTETS_NONCE], brut[_OCTETS_NONCE:], lie_a.encode("utf-8")
            )
        except (InvalidTag, ValueError):
            return None
        return clair.decode("utf-8")

    def _aead(self) -> AESGCM:
        return _aead(cle_chiffrement(), self.contexte)


# --------------------------------------------------------------------------------------
# Enveloppe d'un secret rangé dans une colonne JSON (NFR-02)
# --------------------------------------------------------------------------------------


def apercu(clair: str, *, prefixe_type: re.Pattern[str] | None = None) -> str:
    """Tout ce qui peut être montré d'un secret : `sk-ant-api03-1FL...ZwAA`.

    Le préfixe de type que reconnaît `prefixe_type` — commun à toutes les clés d'un
    fournisseur, il ne distingue rien —, puis les trois premiers et les quatre derniers
    caractères de la partie aléatoire.
    """
    prefixe = prefixe_type.match(clair) if prefixe_type else None
    type_ = prefixe.group() if prefixe else ""
    aleatoire = clair[len(type_) :]
    if len(aleatoire) < _LONGUEUR_MIN_APERCU:
        return SUITE_APERCU
    return type_ + aleatoire[:_DEBUT_APERCU] + SUITE_APERCU + aleatoire[-_FIN_APERCU:]


def enveloppe(
    clair: str,
    *,
    chiffreur: Chiffreur,
    lie_a: str,
    prefixe_type: re.Pattern[str] | None = None,
) -> dict[str, str]:
    """Secret prêt à être stocké : son chiffré, et l'aperçu qui sera le seul à s'afficher."""
    return {
        CHAMP_CHIFFRE: chiffreur.chiffrer(clair, lie_a=lie_a),
        CHAMP_APERCU: apercu(clair, prefixe_type=prefixe_type),
        CHAMP_CLE: identifiant_cle(),
    }


def est_enveloppe(valeur: Any) -> bool:
    """Vrai si `valeur` porte un chiffré : elle ne sort alors jamais telle quelle d'une API."""
    return isinstance(valeur, dict) and isinstance(valeur.get(CHAMP_CHIFFRE), str)


def vue_publique(valeur: Any) -> Any:
    """Ce qu'une réponse d'API a le droit de porter à la place d'une enveloppe.

    Invariant, énoncé sur la **forme** et non sur la clé de paramètre : une valeur qui porte
    un chiffré n'est jamais sérialisée telle quelle. Une valeur libre qui porterait par
    hasard un champ `chiffre` y perd ce champ — ce qui est exactement ce qu'on veut.

    `lisible` est faux quand l'enveloppe n'a pas été chiffrée avec la clé courante
    (`ENCRYPTION_KEY` changée, ou enveloppe sans identifiant de clé) : l'écran la présente
    alors comme à ressaisir, au lieu d'attendre qu'une action échoue.
    """
    if not est_enveloppe(valeur):
        return valeur
    return {
        CHAMP_SECRET: True,
        CHAMP_APERCU: valeur.get(CHAMP_APERCU, SUITE_APERCU),
        CHAMP_LISIBLE: valeur.get(CHAMP_CLE) == identifiant_cle(),
    }


def dechiffrer_enveloppe(valeur: Any, *, chiffreur: Chiffreur, lie_a: str) -> str | None:
    """Clair d'une enveloppe, ou `None` si elle est absente, malformée ou illisible."""
    if not est_enveloppe(valeur):
        return None
    return chiffreur.dechiffrer(valeur[CHAMP_CHIFFRE], lie_a=lie_a)
