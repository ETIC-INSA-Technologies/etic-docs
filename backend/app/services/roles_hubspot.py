"""Mapping rôle métier ↔ libellé d'association HubSpot — MET-03 (cahier §5.2).

==============================================================================
⚠️  DANGER — LES NOMS INTERNES HUBSPOT SONT TROMPEURS  ⚠️
==============================================================================

Le tableau §5.2 du cahier des charges, reproduit ci-dessous, est la **seule** vérité :

| Rôle métier ETIC Docs | Libellé affiché | Nom interne HubSpot     |
|-----------------------|-----------------|-------------------------|
| `client`              | « Client.e »    | `signataire`         ⚠️ |
| `intervenant`         | « Intervenant.e»| `intervenant`           |
| `signataire`          | « Signataire »  | `signataire_decideur` ⚠️ |
| `payeur`              | « payeur »      | `payeur`                |

Lisez-le deux fois :

- le rôle métier **« client »** (le contact client de l'étude) porte le nom interne
  HubSpot **`signataire`** ;
- le rôle métier **« signataire »** (le signataire des documents légaux, destinataire des
  CE / CC / BC) porte le nom interne HubSpot **`signataire_decideur`**.

Autrement dit, `signataire` côté HubSpot **n'est PAS** le signataire des documents. Toute
confusion enverrait les conventions d'étude, conventions cadres et bons de commande au
mauvais contact — un incident contractuel, pas un bug d'affichage. Ce piège est la raison
d'être de ce module : la traduction se fait **ici et nulle part ailleurs**.

**On compare le libellé affiché, jamais le nom interne** (corrigé le 2026-10-14). L'API des
associations ne sert que le libellé affiché (`associationTypes[].label`, « Intervenant.e »),
tout comme la liste des libellés du portail
(`GET /crm/associations/2026-09/deals/contacts/labels`) ;
le nom interne n'est visible que dans les paramètres de HubSpot. Il reste cité ici parce que
c'est lui que montrent ces paramètres, et qu'il y piège le lecteur. Le libellé est comparé tel
quel, casse et ponctuation comprises : « Intervenant.e » n'est pas « Intervenant·e ».

**Invariant vérifiable (critère d'acceptation MET-03)** : aucun libellé d'association n'est
comparé ailleurs dans le code. La base elle-même ne stocke que des clés de rôle **métier**
(`DATABASE.md` §2) ; toute résolution de contact par rôle passe par les fonctions de ce module.

**Portail d'une autre Junior-Entreprise** : la table ci-dessus est celle du portail d'ETIC, et
c'est la seule que ce module connaît. Un autre libellé réglé dans la correspondance HubSpot
(`services/correspondance_hubspot.py`, clés `hubspot.association.*`) est traduit **à la
frontière**, par le client HubSpot, vers le libellé d'ETIC qu'il remplace : les libellés
arrivent ici toujours sous leur forme canonique.
"""

from __future__ import annotations

from typing import Final

from app.core import natures
from app.core.constants import ROLES_METIER
from app.core.errors import invalid_request

# --- Clés de rôle métier (valeurs stockées en base, `DATABASE.md` §2) -------------------

ROLE_CLIENT: Final[str] = "client"
ROLE_INTERVENANT: Final[str] = "intervenant"
ROLE_SIGNATAIRE: Final[str] = "signataire"
ROLE_PAYEUR: Final[str] = "payeur"


# --- LE mapping (MET-03) ---------------------------------------------------------------
# Sens de lecture : « rôle métier ETIC Docs » -> « libellé d'association affiché par HubSpot ».
# Relire l'avertissement en tête de module avant toute modification de ce dict.

_ROLE_VERS_LIBELLE: Final[dict[str, str]] = {
    # Le contact client de l'étude. Nom interne HubSpot : `signataire` (TROMPEUR).
    ROLE_CLIENT: "Client.e",
    # L'étudiant réalisant l'étude. Nom interne HubSpot : `intervenant`.
    ROLE_INTERVENANT: "Intervenant.e",
    # Le signataire des documents légaux : destinataire des CE, CC et BC (§5.3).
    # Nom interne HubSpot : `signataire_decideur` (TROMPEUR).
    ROLE_SIGNATAIRE: "Signataire",
    # Destinataire des factures FA / FI / FS, générées par Pennylane (§3.3, §5.3).
    ROLE_PAYEUR: "payeur",
}

#: Sens inverse, dérivé du mapping direct : une seule table à maintenir, donc pas de
#: divergence possible entre les deux sens.
_LIBELLE_VERS_ROLE: Final[dict[str, str]] = {
    libelle: role for role, libelle in _ROLE_VERS_LIBELLE.items()
}


def _verifier_coherence_du_module() -> None:
    """Garde-fou exécuté à l'import : le mapping couvre exactement `ROLES_METIER`.

    Le `CHECK (role_destinataire IN (...))` de `types_document` est bâti sur `ROLES_METIER`
    (`core/constants.py`). Un rôle présent en base mais absent d'ici serait intraduisible
    au moment d'envoyer un document — mieux vaut un échec au démarrage qu'un document
    contractuel adressé au mauvais contact.
    """
    roles_mappes = set(_ROLE_VERS_LIBELLE)
    if roles_mappes != set(ROLES_METIER):
        raise RuntimeError(
            "MET-03 : le mapping des rôles HubSpot ne couvre pas exactement "
            f"ROLES_METIER - attendu {sorted(ROLES_METIER)}, obtenu {sorted(roles_mappes)}."
        )
    if len(_LIBELLE_VERS_ROLE) != len(_ROLE_VERS_LIBELLE):
        raise RuntimeError(
            "MET-03 : deux rôles métier partagent le même libellé HubSpot - le mapping doit "
            "rester bijectif."
        )


_verifier_coherence_du_module()


# --- API publique ----------------------------------------------------------------------


def roles_metier() -> tuple[str, ...]:
    """Clés de rôle métier connues, dans l'ordre du cahier §5.2."""
    return tuple(_ROLE_VERS_LIBELLE)


def libelle_par_defaut(role_metier: str) -> str:
    """Libellé d'association du portail d'ETIC pour `role_metier` — la valeur par défaut que
    la correspondance HubSpot affiche, et le libellé canonique qu'un réglage remplace."""
    return _ROLE_VERS_LIBELLE[role_metier]


def libelle_hubspot(role_metier: str) -> str:
    """Rôle métier → libellé d'association HubSpot (MET-03).

    Exemple : `libelle_hubspot("signataire")` → `"Signataire"`.

    Ne désigne aucun contact : la génération et l'envoi en signature reçoivent les leurs par
    leur **rôle métier**, résolu par la traduction **entrante** (`role_metier_connu`). Elle ne
    sert qu'à citer le libellé à associer quand un contact manque ou manque d'e-mail
    (`resolution_balises.contact_unique`, `services/signature/envoi.py`).
    """
    try:
        return _ROLE_VERS_LIBELLE[role_metier]
    except KeyError:
        raise invalid_request(
            f"Rôle métier inconnu : « {role_metier} ».",
            role_metier=role_metier,
            roles_attendus=list(_ROLE_VERS_LIBELLE),
        ) from None


def role_metier_depuis_libelle(libelle: str) -> str:
    """Libellé d'association HubSpot → rôle métier (MET-03).

    Exemple : `role_metier_depuis_libelle("Client.e")` → `"client"`.
    """
    try:
        return _LIBELLE_VERS_ROLE[libelle]
    except KeyError:
        raise invalid_request(
            f"Libellé d'association HubSpot inconnu : « {libelle} ».",
            libelle=libelle,
            libelles_attendus=list(_LIBELLE_VERS_ROLE),
        ) from None


def role_metier_connu(libelle: str) -> str | None:
    """Comme `role_metier_depuis_libelle`, mais retourne `None` au lieu de lever.

    Utile au parcours des associations d'une transaction : HubSpot peut porter des libellés
    hors périmètre ETIC Docs, qu'on ignore silencieusement au lieu de faire échouer la
    synchronisation entière (NFR-06).
    """
    return _LIBELLE_VERS_ROLE.get(libelle)


def role_contrepartie(nature: str | None) -> str:
    """Rôle métier du second signataire d'un document de cette nature (SIG-02) : celui que la
    nature destine, le contact « Signataire » pour un type libre. Partagé par l'envoi en
    signature et la génération, qui fait choisir ce contact quand plusieurs le portent."""
    definition = natures.definition(nature)
    return ROLE_SIGNATAIRE if definition is None else definition.role_destinataire
