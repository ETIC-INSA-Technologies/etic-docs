"""Valeurs partagees du domaine — contrat `ARCHITECTURE.md` §3.6.

Les valeurs **stockees** sont en ASCII sans accent (`envoye`, `signe`) : `DATABASE.md` §2 impose
cette forme dans les colonnes `text` + `CHECK`. Les libelles accentues affiches a l'utilisateur
(« envoye » -> « envoyé ») relevent de la couche presentation, jamais de la base.

Ce module ne depend de rien : il est importable depuis les modeles, les services, les schemas et
les migrations sans risque de cycle.
"""

from typing import Final

# --- Permissions applicatives (AUTH-02) -------------------------------------------------
# Declarees et attribuees dans ETIC Members, jamais stockees dans la base d'ETIC Docs.
# Le prefixe `eticdocs.` est impose par le referentiel central des permissions.
PERMISSION_MANAGE: Final[str] = "eticdocs.manage"
PERMISSION_READ: Final[str] = "eticdocs.read"

# --- Listes controlees (miroir exact des CHECK de DATABASE.md §4) -----------------------
# Statuts de document (DATA-03, INT-06). L'ordre du tuple est celui de la machine a etats
# `brouillon -> envoye -> signe` (DATABASE.md §6) ; il ne definit pas les transitions, qui
# restent la responsabilite de `services/statuts_document.py`.
STATUTS_DOCUMENT: Final[tuple[str, ...]] = ("brouillon", "envoye", "signe")

FAMILLES_DOCUMENT: Final[tuple[str, ...]] = ("contractuel", "tresorerie", "autre")

# Cles de role **metier** (MET-03). La base ne stocke jamais les noms internes des libelles
# d'association HubSpot (`signataire_decideur`, ...) : la traduction passe exclusivement par le
# module de mapping unique `services/roles_hubspot.py` (DATABASE.md §2).
ROLES_METIER: Final[tuple[str, ...]] = ("client", "intervenant", "signataire", "payeur")

# Provenance de la derniere ecriture du JSON d'etude (MET-08).
SYNC_SOURCES: Final[tuple[str, ...]] = ("hubspot", "admin")

# Nature de l'acteur d'un evenement d'audit (NFR-04).
ACTEUR_TYPES: Final[tuple[str, ...]] = ("membre", "systeme")
