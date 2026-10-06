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

**Invariant vérifiable (critère d'acceptation MET-03)** : aucune des chaînes
`"signataire_decideur"` ni aucun nom interne HubSpot n'apparaît ailleurs dans le code.
La base elle-même ne stocke que des clés de rôle **métier** (`DATABASE.md` §2) ; toute
résolution de contact par rôle passe par les fonctions de ce module.

**Portail d'une autre Junior-Entreprise** : la table ci-dessus est celle du portail d'ETIC, et
c'est la seule que ce module connaît. Un autre libellé réglé dans la correspondance HubSpot
(`services/correspondance_hubspot.py`, clés `hubspot.association.*`) est traduit **à la
frontière**, par le client HubSpot, vers le libellé d'ETIC qu'il remplace : les libellés
arrivent ici toujours sous leur forme canonique.
"""

from __future__ import annotations

from typing import Final

from app.core.constants import ROLES_METIER
from app.core.errors import invalid_request

# --- Clés de rôle métier (valeurs stockées en base, `DATABASE.md` §2) -------------------

ROLE_CLIENT: Final[str] = "client"
ROLE_INTERVENANT: Final[str] = "intervenant"
ROLE_SIGNATAIRE: Final[str] = "signataire"
ROLE_PAYEUR: Final[str] = "payeur"


# --- LE mapping (MET-03) ---------------------------------------------------------------
# Sens de lecture : « rôle métier ETIC Docs » -> « nom interne du libellé d'association
# HubSpot ». Relire l'avertissement en tête de module avant toute modification de ce dict.

_ROLE_VERS_NOM_INTERNE: Final[dict[str, str]] = {
    # Le contact client de l'étude. Nom interne HubSpot : `signataire` (TROMPEUR).
    ROLE_CLIENT: "signataire",
    # L'étudiant réalisant l'étude.
    ROLE_INTERVENANT: "intervenant",
    # Le signataire des documents légaux : destinataire des CE, CC et BC (§5.3).
    # Nom interne HubSpot : `signataire_decideur` (TROMPEUR).
    ROLE_SIGNATAIRE: "signataire_decideur",
    # Destinataire des factures FA / FI / FS, générées par Pennylane (§3.3, §5.3).
    ROLE_PAYEUR: "payeur",
}

#: Sens inverse, dérivé du mapping direct : une seule table à maintenir, donc pas de
#: divergence possible entre les deux sens.
_NOM_INTERNE_VERS_ROLE: Final[dict[str, str]] = {
    nom: role for role, nom in _ROLE_VERS_NOM_INTERNE.items()
}


def _verifier_coherence_du_module() -> None:
    """Garde-fou exécuté à l'import : le mapping couvre exactement `ROLES_METIER`.

    Le `CHECK (role_destinataire IN (...))` de `types_document` est bâti sur `ROLES_METIER`
    (`core/constants.py`). Un rôle présent en base mais absent d'ici serait intraduisible
    au moment d'envoyer un document — mieux vaut un échec au démarrage qu'un document
    contractuel adressé au mauvais contact.
    """
    roles_mappes = set(_ROLE_VERS_NOM_INTERNE)
    if roles_mappes != set(ROLES_METIER):
        raise RuntimeError(
            "MET-03 : le mapping des rôles HubSpot ne couvre pas exactement "
            f"ROLES_METIER — attendu {sorted(ROLES_METIER)}, obtenu {sorted(roles_mappes)}."
        )
    if len(_NOM_INTERNE_VERS_ROLE) != len(_ROLE_VERS_NOM_INTERNE):
        raise RuntimeError(
            "MET-03 : deux rôles métier partagent le même nom interne HubSpot — le "
            "mapping doit rester bijectif."
        )


_verifier_coherence_du_module()


# --- API publique ----------------------------------------------------------------------


def roles_metier() -> tuple[str, ...]:
    """Clés de rôle métier connues, dans l'ordre du cahier §5.2."""
    return tuple(_ROLE_VERS_NOM_INTERNE)


def nom_interne_par_defaut(role_metier: str) -> str:
    """Libellé d'association du portail d'ETIC pour `role_metier` — la valeur par défaut que
    la correspondance HubSpot affiche, et le libellé canonique qu'un réglage remplace."""
    return _ROLE_VERS_NOM_INTERNE[role_metier]


def nom_interne_hubspot(role_metier: str) -> str:
    """Rôle métier → nom interne du libellé d'association HubSpot (MET-03).

    Exemple : `nom_interne_hubspot("signataire")` → `"signataire_decideur"`.

    TODO(Lot 3 — INT-06, §7.4) : sans appelant dans l'application, **génération comprise**.
    On l'attendait pour GEN-07 : la génération devait traduire le rôle destinataire d'un type
    (MET-05) en nom interne pour désigner son contact. Elle n'en a pas eu besoin — les contacts
    lui arrivent par leur **rôle métier**, déjà résolu dans le contexte d'étude
    (`contexte_etude`, `resolution_balises`), c'est-à-dire par la traduction **entrante**
    (`role_metier_depuis_nom_interne`). La traduction sortante ne servira qu'à l'envoi en
    signature, quand il faudra demander à HubSpot les contacts d'un libellé donné.
    """
    try:
        return _ROLE_VERS_NOM_INTERNE[role_metier]
    except KeyError:
        raise invalid_request(
            f"Rôle métier inconnu : « {role_metier} ».",
            role_metier=role_metier,
            roles_attendus=list(_ROLE_VERS_NOM_INTERNE),
        ) from None


def role_metier_depuis_nom_interne(nom_interne: str) -> str:
    """Nom interne du libellé d'association HubSpot → rôle métier (MET-03).

    Exemple : `role_metier_depuis_nom_interne("signataire")` → `"client"`.
    """
    try:
        return _NOM_INTERNE_VERS_ROLE[nom_interne]
    except KeyError:
        raise invalid_request(
            f"Libellé d'association HubSpot inconnu : « {nom_interne} ».",
            nom_interne=nom_interne,
            noms_internes_attendus=list(_NOM_INTERNE_VERS_ROLE),
        ) from None


def role_metier_connu(nom_interne: str) -> str | None:
    """Comme `role_metier_depuis_nom_interne`, mais retourne `None` au lieu de lever.

    Utile au parcours des associations d'une transaction : HubSpot peut porter des libellés
    hors périmètre ETIC Docs, qu'on ignore silencieusement au lieu de faire échouer la
    synchronisation entière (NFR-06).
    """
    return _NOM_INTERNE_VERS_ROLE.get(nom_interne)
