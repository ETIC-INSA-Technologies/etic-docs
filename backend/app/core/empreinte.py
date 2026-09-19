"""Empreinte SHA-256 des valeurs secrètes qui servent de clé.

Clé de session du cookie (`sessions_admin.cle_hash`), nonce du jeton de liage
(`jetons_liage.nonce_hash`), clé du cache d'introspection : la valeur en clair n'est ni stockée
ni gardée en mémoire. Un dump de la base ou de la mémoire, un `repr` accidentel ou un débogueur
n'exposent ainsi rien de réutilisable (`AUTHENTICATION.md` §3.4).
"""

from __future__ import annotations

import hashlib


def empreinte_sha256(valeur: str) -> str:
    """Empreinte SHA-256 hexadécimale de `valeur` — seule forme sous laquelle elle sert de clé."""
    return hashlib.sha256(valeur.encode("utf-8")).hexdigest()
