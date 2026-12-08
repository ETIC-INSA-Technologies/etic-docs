"""Client HubSpot — app privée (INT-01, INT-02).

Ce module lit ce dont le socle a besoin : la transaction (dont `dealname`, d'où est dérivé le
numéro d'étude — MET-13), ses **contacts avec les libellés d'association** (§5.2), son
entreprise et ses **lignes** (§15.41). Il n'écrit que trois choses : les **montants** de la
transaction, dont HubSpot est le seul stockage (§15.39, `modifier_transaction`), l'identifiant
du **canal Slack des intervenants** (`slack_intervenant_id`, HUB-14, même méthode), et ses
**lignes**, stockage des phases vendues (§15.41, `creer_ligne`, `modifier_lignes`,
`supprimer_lignes`). Rien d'autre n'est modifié dans le CRM.

⚠️ **Les noms internes d'association HubSpot sont trompeurs** (§5.2) :

| Rôle métier | Libellé affiché | Nom interne HubSpot |
|---|---|---|
| Client | « Client.e » | `signataire` ⚠️ |
| Intervenant | « Intervenant.e » | `intervenant` |
| Signataire des documents légaux | « Signataire » | `signataire_decideur` ⚠️ |
| Payeur | « payeur » | `payeur` |

Confondre les deux enverrait une convention d'étude au mauvais contact. C'est précisément
pourquoi **ce client n'interprète pas les libellés** : il les restitue sous leur forme
**canonique** — celle du portail d'ETIC —, et le mapping rôle métier ↔ libellé vit en un
**unique** endroit du code, `app/services/roles_hubspot.py` (MET-03). L'API sert le libellé
**affiché** (« Intervenant.e »), jamais le nom interne : c'est lui qui est comparé. Ne dupliquez
pas ce mapping ici : ce client ne connaît aucun libellé, seulement la table « canonique →
portail » qu'on lui donne.

**Scopes de l'app privée à cocher — moindre privilège (INT-02, NFR-03) :**

- `crm.objects.deals.read` — lecture de la transaction et de ses associations sortantes ;
- `crm.objects.deals.write` — écriture des seuls montants de la transaction (§15.39) et de
  l'identifiant du canal Slack des intervenants (HUB-14) ;
- `crm.objects.contacts.read` — lecture des contacts associés (batch read) ;
- `crm.objects.companies.read` — lecture de l'entreprise associée ;
- `crm.objects.owners.read` — contacts ETIC (GEN-19) : le propriétaire désigné sur la
  transaction est traduit en utilisateur HubSpot (`proprietaire`) ; son e-mail invite le chef
  de projet au canal Slack des intervenants (HUB-14) ;
- `crm.objects.line_items.read` et `crm.objects.line_items.write` — lignes de la transaction,
  stockage des phases vendues (§15.41) : lues à chaque resynchronisation, créées, modifiées et
  supprimées avec les montants.

Aucun autre scope d'écriture, aucun scope de schéma (`crm.schemas.*.read` : inutile, les
libellés d'association sont servis en ligne avec les associations, et la lecture des définitions
de propriétés et des libellés d'association accepte les scopes de lecture des objets), aucun scope
`tickets` ou `quotes` — seul le Lot 3 pourra demander le second, s'il l'utilise (§7.4).

**Noms propres au portail** (`CorrespondanceHubSpot`) : les propriétés personnalisées, les
valeurs du type de contrat et les libellés d'association d'ETIC peuvent porter d'autres noms
dans le portail d'une autre Junior-Entreprise. Le client **demande** les propriétés sous leur nom
configuré et rend **tout sous sa forme canonique** (celle d'ETIC, utilisée partout ailleurs dans
le code) : propriétés sous leur nom, type de contrat en code (`CE`, `CC`, `BC`), libellés
d'association sous leur libellé d'ETIC. La traduction se fait à cette frontière, et nulle part
ailleurs. Un type de contrat qui ne se traduit pas laisse sa valeur brute à côté
(`TypeContratPortail`), pour que le refus la cite telle qu'elle est sur le portail.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, NoReturn

import httpx

from app.core import libelles
from app.core.config import get_settings

# Contacts ETIC (GEN-19) et civilité d'un contact : déclarées dans `core/constants.py`, que la
# résolution des balises lit sans charger ce client ; réexportées ici.
from app.core.constants import (
    OBJET_HUBSPOT_LIGNE,
    OBJET_HUBSPOT_TRANSACTION,
    PROPRIETE_CHEF_PROJET,
    PROPRIETE_CIVILITE_CONTACT,
    PROPRIETE_RESPONSABLE_SUIVI,
    PROPRIETE_SLACK_CANAL_ETUDE,
    PROPRIETE_SLACK_INTERVENANT,
    PROPRIETE_TYPE_CONTACT,
    TYPES_CONTRAT,
)
from app.core.errors import conflict
from app.integrations.base import (
    BUDGET_APPEL_INTERACTIF_SECONDES,
    SERVICE_HUBSPOT,
    CacheCourt,
    IntegrationError,
    appeler_json,
    client_http_partage,
    reponse_hors_contrat,
)

#: Nom canonique de la propriété de transaction qui porte le type de contrat (§5.1.1).
PROPRIETE_TYPE_CONTRAT: Final[str] = "type_de_contrat"

#: Propriétés minimales de la transaction. `dealname` est obligatoire : MET-13 en dérive le
#: numéro d'étude. Toute propriété ajoutée ici est une donnée de plus copiée hors du CRM (NFR-05).
PROPRIETES_TRANSACTION: Final[tuple[str, ...]] = (
    "hs_object_id",
    "dealname",
    # Type de contrat (CE, CC, BC) : avec `dealname`, il dérive l'identifiant d'étude (§5.1.1).
    PROPRIETE_TYPE_CONTRAT,
    "dealstage",
    "pipeline",
    "amount",
    # Montants et dates du JSON d'étude (blocs `transaction` et `dates`, §5.4.1). Frais de
    # gestion et éco-participation sont des **montants** en euros (§15.8, amendée le
    # 2026-10-04) ; `montant_total_sans_frais` porte le prix des phases, auquel le contrôle de
    # cohérence du phasage compare `totaux.prix_total` (§5.6), et sur lequel se calculent les
    # frais par défaut.
    "montant_total_sans_frais",
    "frais_de_gestion",
    "eco_participation",
    # Nombre de JEH vendus : hors du JSON d'étude (le total y est calculé depuis les phases),
    # lu pour le contrôle de cohérence du phasage avec la transaction (§5.6).
    "nombre_de_jeh",
    "date_signature",
    "date_de_fin",
    # Durée de la garantie, en mois : reflétée dans le bloc `transaction` (§5.4.1), écrite par
    # l'analyse d'un document qui la donne (PHA-09).
    "garantie",
    # Contacts ETIC (GEN-19) : identifiants de propriétaire, traduits à la génération seulement.
    PROPRIETE_CHEF_PROJET,
    PROPRIETE_RESPONSABLE_SUIVI,
    # Canal Slack des intervenants (HUB-14) : un identifiant de canal, pas une donnée de
    # personne ; lu avec la transaction que l'action resynchronise, sans appel de plus.
    PROPRIETE_SLACK_INTERVENANT,
    "closedate",
    "createdate",
    "hs_lastmodifieddate",
)

#: Propriétés de contact du contexte d'étude (GEN-01) : strictement ce qu'exigent l'acheminement
#: des documents (§5.3), leurs destinataires — civilité comprise — et l'affichage de la carte
#: (HUB-03). Pas d'adresse, pas de champ marketing (NFR-05).
PROPRIETES_CONTACT: Final[tuple[str, ...]] = (
    "hs_object_id",
    "firstname",
    "lastname",
    "email",
    "phone",
    "jobtitle",
    PROPRIETE_CIVILITE_CONTACT,
)

#: Propriétés de contact lues **uniquement à la génération d'un document intervenant**
#: (GEN-07). Ce sont les données personnelles que le récapitulatif de mission imprime en plus
#: du nom et de la civilité : adresse, date de naissance, nationalité, numéro de sécurité
#: sociale. Elles sont
#: lues au moment de la génération, portées en mémoire jusqu'au document, et **jamais
#: persistées** (MET-18, NFR-05) — c'est pourquoi elles forment un tuple **distinct** de
#: `PROPRIETES_CONTACT` : la resynchronisation du JSON d'étude, la carte et l'agrégation du
#: contexte ne doivent pas les lire, et un tuple commun les leur aurait servies à chaque appel.
#:
#: ⚠️ `code_postal` et `n__de_securite_social` sont des propriétés **numériques non formatées**
#: du portail : HubSpot les sert en chaînes, zéros de tête compris (`01190`). Elles se recopient
#: telles quelles — les convertir en nombre perdrait le zéro de tête. `date_of_birth` est, sur
#: ce portail, une propriété **texte** : ce n'est pas une date HubSpot, et rien ne garantit son
#: format.
PROPRIETES_CONTACT_GENERATION: Final[tuple[str, ...]] = (
    *PROPRIETES_CONTACT,
    "adresse",
    "code_postal",
    "date_of_birth",
    "nationalite",
    "n__de_securite_social",
)

#: Propriétés de l'intervenant lues à l'envoi en signature d'un document de mission (SIG-02) :
#: celles du signataire, plus son type de contact, qui doit le dire intervenant valide.
PROPRIETES_CONTACT_INTERVENANT_SIGNATAIRE: Final[tuple[str, ...]] = (
    *PROPRIETES_CONTACT,
    PROPRIETE_TYPE_CONTACT,
)

#: Propriétés d'entreprise : identité et adresse de facturation, utiles à la génération (Lot 2).
PROPRIETES_ENTREPRISE: Final[tuple[str, ...]] = (
    "hs_object_id",
    "name",
    "domain",
    "address",
    "zip",
    "city",
    "country",
)

#: Propriétés **personnalisées** de la transaction : leur nom interne dépend du portail, et se
#: règle dans la correspondance HubSpot. Les autres propriétés lues sont des propriétés standard
#: de HubSpot (`dealname`, `amount`…), dont le nom est le même dans tout portail.
PROPRIETES_TRANSACTION_PARAMETRABLES: Final[tuple[str, ...]] = (
    PROPRIETE_TYPE_CONTRAT,
    "montant_total_sans_frais",
    "frais_de_gestion",
    "eco_participation",
    "nombre_de_jeh",
    "date_signature",
    "date_de_fin",
    "garantie",
    PROPRIETE_CHEF_PROJET,
    PROPRIETE_RESPONSABLE_SUIVI,
    PROPRIETE_SLACK_INTERVENANT,
    # Lue seule, à chaque notification de signature (INT-12), jamais resynchronisée.
    PROPRIETE_SLACK_CANAL_ETUDE,
)

#: Propriétés d'une **ligne** de transaction (§15.41), lues à chaque resynchronisation : ce que
#: le bloc `lignes` du JSON reflète (`services/lignes_hubspot.PROPRIETES_REFLET`).
PROPRIETES_LIGNE: Final[tuple[str, ...]] = (
    "name",
    "description",
    "quantity",
    "price",
    "hs_discount_percentage",
    "hs_cost_of_goods_sold",
    "amount",
    "numero_de_phase",
    "semaine_de_debut",
    "semaines",
    "hs_position_on_quote",
    "createdate",
)

#: Propriétés **personnalisées** d'une ligne (même règle que celles de la transaction).
PROPRIETES_LIGNE_PARAMETRABLES: Final[tuple[str, ...]] = (
    "numero_de_phase",
    "semaine_de_debut",
    "semaines",
)

#: Type d'association défini par HubSpot d'une ligne vers sa transaction : une ligne créée
#: naît associée à la transaction de l'étude.
ASSOCIATION_LIGNE_VERS_TRANSACTION: Final[int] = 20

#: Propriétés **personnalisées** de contact, lues à la génération et, pour le type de contact, à
#: l'envoi en signature (même règle).
PROPRIETES_CONTACT_PARAMETRABLES: Final[tuple[str, ...]] = (
    PROPRIETE_CIVILITE_CONTACT,
    PROPRIETE_TYPE_CONTACT,
    "adresse",
    "code_postal",
    "date_of_birth",
    "nationalite",
    "n__de_securite_social",
)


@dataclass(frozen=True, slots=True)
class CorrespondanceHubSpot:
    """Noms propres au portail HubSpot — **surcharges seules** des noms canoniques.

    Chaque table va du nom **canonique** — celui du portail d'ETIC — au nom sur le portail. Une
    entrée absente vaut le nom canonique : une correspondance vide ne change donc rien. Les
    libellés d'association y sont désignés par leur libellé d'ETIC, que seul
    `services/roles_hubspot.py` épelle (MET-03) : ce module n'en connaît aucun.

    Réglée dans les paramètres (clés `hubspot.*`), validée et vérifiée à l'écriture par
    `services/correspondance_hubspot.py`, qui garantit que les noms effectifs d'une catégorie
    sont deux à deux distincts : c'est ce qui rend la traduction inverse sans ambiguïté.
    """

    #: Nom canonique d'une propriété de transaction → nom interne sur le portail.
    proprietes_transaction: Mapping[str, str] = field(default_factory=dict)
    #: Nom canonique d'une propriété de contact → nom interne sur le portail.
    proprietes_contact: Mapping[str, str] = field(default_factory=dict)
    #: Nom canonique d'une propriété de ligne de transaction → nom interne sur le portail.
    proprietes_ligne: Mapping[str, str] = field(default_factory=dict)
    #: Code interne du type de contrat (`CE`, `CC`, `BC`) → valeur de la propriété sur le portail.
    valeurs_type_contrat: Mapping[str, str] = field(default_factory=dict)
    #: Valeur canonique du type de contact (`intervenant valide`) → valeur sur le portail.
    valeurs_type_contact: Mapping[str, str] = field(default_factory=dict)
    #: Valeur canonique de la civilité d'un contact (`M.`, `Mme.`) → valeur sur le portail.
    valeurs_civilite_contact: Mapping[str, str] = field(default_factory=dict)
    #: Libellé d'association d'ETIC → libellé d'association sur le portail.
    libelles_association: Mapping[str, str] = field(default_factory=dict)

    def valeur_type_contrat(self, code: str) -> str:
        """Valeur que prend, sur le portail, la propriété type de contrat pour `code`."""
        return self.valeurs_type_contrat.get(code, code)

    def valeur_type_contact(self, canonique: str) -> str:
        """Valeur que prend, sur le portail, la propriété type de contact pour `canonique`."""
        return self.valeurs_type_contact.get(canonique, canonique)

    def type_contrat_portail(self, brut: Any) -> TypeContratPortail:
        """Le type de contrat d'une transaction tel que sur le portail : nom de la propriété,
        valeur brute, et valeur attendue pour chaque code."""
        return TypeContratPortail(
            propriete=self.proprietes_transaction.get(
                PROPRIETE_TYPE_CONTRAT, PROPRIETE_TYPE_CONTRAT
            ),
            valeur=brut.strip() if isinstance(brut, str) and brut.strip() else None,
            valeurs={code: self.valeur_type_contrat(code) for code in TYPES_CONTRAT},
        )


@dataclass(frozen=True, slots=True)
class TypeContratPortail:
    """Type de contrat d'une transaction **tel que sur le portail**, quand il ne se traduit pas
    en code : de quoi citer le refus dans les termes que l'utilisateur voit dans HubSpot.

    Porté par l'objet transaction sous `CLE_TYPE_CONTRAT_PORTAIL` ; la propriété canonique vaut
    alors `None`. Lu par `services/numero_etude.py`, qui refuse (`invalid_contract_type`).
    """

    #: Nom interne de la propriété sur le portail.
    propriete: str
    #: Valeur brute, sans espace de tête ni de fin ; `None` si vide ou absente.
    valeur: str | None
    #: Code → valeur attendue sur le portail.
    valeurs: Mapping[str, str]


#: Clé de l'objet transaction (à côté de `properties`) qui porte le `TypeContratPortail` d'un
#: type de contrat non traduit.
CLE_TYPE_CONTRAT_PORTAIL: Final[str] = "type_contrat_portail"


#: Correspondance en vigueur dans le processus — **un seul worker uvicorn** (`ARCHITECTURE.md`
#: §12). Installée au démarrage et après chaque écriture validée par la base
#: (`services/correspondance_hubspot.py`), jamais lue en base depuis ce module : le client est
#: construit sans session, souvent sur la boucle d'événements, où aucun accès base n'a lieu.
_correspondance_active: CorrespondanceHubSpot = CorrespondanceHubSpot()


def correspondance_active() -> CorrespondanceHubSpot:
    """Correspondance en vigueur — vide (noms d'ETIC) tant que rien n'est réglé."""
    return _correspondance_active


def installer_correspondance(correspondance: CorrespondanceHubSpot) -> None:
    """Remplace la correspondance en vigueur (démarrage, écriture validée, tests)."""
    global _correspondance_active
    _correspondance_active = correspondance


def _traduire_noms(
    demandees: tuple[str, ...], table: Mapping[str, str]
) -> tuple[list[str], dict[str, str]]:
    """Noms à demander à HubSpot, et table inverse (nom du portail → nom canonique)."""
    noms = [table.get(nom, nom) for nom in demandees]
    inverse = {table[nom]: nom for nom in demandees if table.get(nom, nom) != nom}
    return noms, inverse


def options_propriete(definitions: Mapping[str, Mapping[str, Any]], nom: str) -> dict[str, str]:
    """Options de la propriété `nom` parmi `definitions` (`HubSpotClient.definitions_proprietes`)
    : valeur interne → libellé, dans l'ordre du portail ; sans libellé, la valeur. Vide pour une
    propriété inconnue ou sans options."""
    brutes = (definitions.get(nom) or {}).get("options") or []
    return {
        str(option["value"]): str(option.get("label") or option["value"])
        for option in brutes
        if isinstance(option, dict) and option.get("value") is not None
    }


def _canoniques(proprietes: Mapping[str, Any] | None, inverse: dict[str, str]) -> dict[str, Any]:
    """Propriétés rendues sous leur nom canonique."""
    return {inverse.get(nom, nom): valeur for nom, valeur in (proprietes or {}).items()}


def _noms_portail(proprietes: Mapping[str, str], table: Mapping[str, str]) -> dict[str, str]:
    """Propriétés à écrire, sous leur nom sur le portail (`table` : canonique → portail)."""
    return {table.get(nom, nom): valeur for nom, valeur in proprietes.items()}


class ProprieteInconnueError(IntegrationError):
    """HubSpot refuse une écriture qui nomme une propriété absente du portail : une
    correspondance HubSpot qui ne désigne plus rien (propriété renommée ou supprimée).

    `proprietes` va du nom canonique au nom sur le portail des propriétés envoyées que le refus
    cite ; vide s'il n'en cite aucune. Son `refus` est un `409` qui les nomme et renvoie à la
    page Correspondance HubSpot : réessayer n'y changerait rien.
    """

    def __init__(self, erreur: IntegrationError, objet: str, proprietes: dict[str, str]) -> None:
        super().__init__(
            erreur.service,
            "property_doesnt_exist",
            erreur.message,
            erreur.status,
            erreur.details,
            erreur.message_amont,
            erreur.corps,
            erreur.motif,
        )
        self.objet = objet
        self.proprietes = proprietes
        citees = [
            f"« {portail} » ({libelles.PROPRIETES_HUBSPOT[nom]})"
            if nom in libelles.PROPRIETES_HUBSPOT
            else f"« {portail} »"
            for nom, portail in proprietes.items()
        ]
        if not citees:
            cause = "une propriété écrite n'existe pas sur le portail"
        elif len(citees) == 1:
            cause = f"la propriété {citees[0]} n'existe pas sur le portail"
        else:
            cause = f"les propriétés {', '.join(citees)} n'existent pas sur le portail"
        # Renvoyer à la page n'a de sens que si elle règle la propriété en cause.
        reglables = {*PROPRIETES_TRANSACTION_PARAMETRABLES, *PROPRIETES_LIGNE_PARAMETRABLES}
        suite = (
            "Un administrateur corrige le nom dans la page Correspondance HubSpot d'ETIC Docs "
            "(Paramètres), qui vérifie toute la correspondance."
            if proprietes and set(proprietes) <= reglables
            else "Signalez-le à un administrateur d'ETIC Docs."
        )
        self.refus = conflict(
            f"HubSpot a refusé l'écriture : {cause}. {suite}",
            service=SERVICE_HUBSPOT,
            proprietes=sorted(proprietes.values()),
        )


#: Code et texte de HubSpot d'une propriété inconnue, dans le refus `400` d'une écriture.
_CODE_PROPRIETE_INCONNUE: Final[str] = "PROPERTY_DOESNT_EXIST"
_MOTIF_PROPRIETE_INCONNUE: Final[re.Pattern[str]] = re.compile(
    r'Property \\?"([^"\\]+)\\?" does not exist'
    # Le détail structuré (`"name"`, `"propertyName"`), si la phrase change.
    r'|\\?"(?:name|propertyName)\\?"\s*:\s*\\?"([^"\\]+)\\?"'
)


def _textes(valeur: Any) -> list[str]:
    """Toutes les chaînes d'un corps JSON décodé, à toute profondeur."""
    if isinstance(valeur, str):
        return [valeur]
    if isinstance(valeur, Mapping):
        return [texte for element in valeur.values() for texte in _textes(element)]
    if isinstance(valeur, list):
        return [texte for element in valeur for texte in _textes(element)]
    return []


def _relever_ecriture(
    erreur: IntegrationError, objet: str, envoyees: Mapping[str, str]
) -> NoReturn:
    """Relève l'erreur d'une écriture : `ProprieteInconnueError` si HubSpot refuse une
    propriété absente du portail, `erreur` telle quelle sinon.

    HubSpot rend ce refus en `400` `VALIDATION_ERROR`, le détail par propriété sérialisé dans un
    `message` (`"error":"PROPERTY_DOESNT_EXIST"`, `Property "<nom>" does not exist`), à la racine
    ou sous `errors[]` selon l'API : le code et les noms se cherchent dans toutes les chaînes du
    corps. `envoyees` va du nom canonique au nom sur le portail des propriétés écrites.
    """
    texte = "\n".join(_textes(erreur.corps)) if erreur.status == 400 else ""
    if _CODE_PROPRIETE_INCONNUE not in texte:
        raise erreur
    citees = {nom for paire in _MOTIF_PROPRIETE_INCONNUE.findall(texte) for nom in paire if nom}
    raise ProprieteInconnueError(
        erreur, objet, {nom: portail for nom, portail in envoyees.items() if portail in citees}
    ) from erreur


def _valeur_canonique(brut: str, table: Mapping[str, str]) -> str | None:
    """Valeur du portail → valeur canonique (`table` : canonique → portail), ou `None`.

    Une valeur canonique **remplacée** sur ce portail ne désigne plus rien : si le portail
    l'emploie encore, c'est pour autre chose, et la laisser passer la ferait prendre pour ce
    qu'elle désigne chez ETIC. Toute autre valeur passe telle quelle.
    """
    for canonique, portail in table.items():
        if brut == portail:
            return canonique
    return None if brut in table else brut


#: Cache court des **définitions de propriétés** du portail (`definitions_proprietes`), lues à
#: chaque génération qui imprime le libellé d'une option (§15.15). Elles ne changent que lorsqu'un
#: administrateur HubSpot crée une propriété ou une option : 5 minutes bornent le délai avant
#: qu'une nouvelle option s'imprime sous son libellé, et épargnent un appel par objet aux
#: générations qui se suivent. Même modèle que le cache des dirigeants (`integrations/annuaire`).
TTL_CACHE_DEFINITIONS_SECONDES: Final[float] = 300.0

#: Cache module (et non instance) : le client est recréé à chaque action. Clé : base d'URL et
#: objet HubSpot.
_cache_definitions: CacheCourt[dict[str, dict[str, Any]]] = CacheCourt()


def vider_cache_definitions() -> None:
    """Purge le cache des définitions de propriétés — à appeler entre deux tests."""
    _cache_definitions.vider()


#: Cache court propriétaire → utilisateur HubSpot (`proprietaire`, GEN-19). La correspondance ne
#: change qu'à la création ou à la désactivation d'un utilisateur du portail : 5 minutes bornent
#: le délai avant qu'une désactivation se voie, et épargnent un appel par contact ETIC aux
#: générations qui se suivent. Seul un utilisateur trouvé est gardé — un refus se relit.
TTL_CACHE_PROPRIETAIRES_SECONDES: Final[float] = 300.0

#: Clé : base d'URL et identifiant de propriétaire. Valeur : identifiant d'utilisateur, seul
#: champ retenu de la réponse (ni nom ni e-mail, NFR-05).
_cache_proprietaires: CacheCourt[str] = CacheCourt()


def vider_cache_proprietaires() -> None:
    """Purge le cache des propriétaires — à appeler entre deux tests."""
    _cache_proprietaires.vider()


#: Version datée de l'API HubSpot, dans tous les chemins (`/crm/objects/{VERSION_API_HUBSPOT}/…`).
#: Les anciennes versions `v4` et `v3` ne sont plus prises en charge après mars et septembre
#: 2027. Changer de version datée se fait ici, après lecture du journal des changements de
#: HubSpot ; les tests citent les chemins en toutes lettres et suivent le changement.
VERSION_API_HUBSPOT: Final[str] = "2026-09"

_LIMITE_ASSOCIATIONS: Final[int] = 500  # maximum accepté par la lecture des associations
_LIMITE_RECHERCHE: Final[int] = 100  # une page de recherche, sans pagination
_TAILLE_LOT_OBJETS: Final[int] = 100  # maximum accepté par le batch read, tout objet
_TAILLE_LOT_TRANSACTIONS: Final[int] = 100  # idem


@dataclass(frozen=True, slots=True)
class ContactAssocie:
    """Un contact associé à la transaction, avec ses **libellés d'association** (§5.2).

    `libelles` sont les libellés **canoniques** (ceux du portail d'ETIC), traduits par la
    correspondance mais pas interprétés ici : `app/services/roles_hubspot.py` en déduit le rôle
    métier (MET-03). Un contact peut porter plusieurs libellés (un client également payeur).
    """

    contact_id: str
    libelles: tuple[str, ...]
    proprietes: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Proprietaire:
    """Un propriétaire HubSpot (`GET /crm/owners/2026-09/{id}`), réduit à son utilisateur (GEN-19).

    `user_id` : l'identifiant d'**utilisateur** du portail, celui que l'annuaire ETIC Members
    connaît sous `hubspot_id` ; `None` si l'utilisateur est désactivé.
    """

    owner_id: str
    user_id: str | None


@dataclass(frozen=True, slots=True)
class CoordonneesProprietaire:
    """L'e-mail et le « Prénom Nom » d'un propriétaire HubSpot, chacun `None` s'il manque."""

    email: str | None
    nom: str | None


@dataclass(frozen=True, slots=True)
class EntrepriseAssociee:
    """L'entreprise associée à la transaction (INT-01)."""

    entreprise_id: str
    proprietes: dict[str, Any] = field(default_factory=dict)


class HubSpotClient:
    """Accès au CRM HubSpot (INT-01, INT-02) : lectures, et les montants de la transaction.

    Le jeton d'app privée est lu depuis la configuration (`HUBSPOT_PRIVATE_APP_TOKEN`) et n'est
    **jamais** journalisé (NFR-02, NFR-08).

    Les connexions sont **partagées** entre instances (`client_http_partage`) : HubSpot est
    interrogé à chaque ouverture de la carte, et un pool neuf par instance faisait repayer une
    poignée de main TCP + TLS à chaque fois. Le pool ne porte aucun en-tête d'authentification :
    le jeton voyage avec chaque appel (`_entetes`), jamais dans le client partagé. Une instance
    ne détient donc rien à libérer : le pool est fermé au `lifespan` (`fermer_clients_partages`).

    Chaque appel est borné par un **budget** (`BUDGET_APPEL_INTERACTIF_SECONDES`, comme ETIC
    Members) : ces lectures bloquent une requête de la carte, qui abandonne au bout de 15 s.
    Chaque tentative a pour délai le budget restant (`appeler_json`) : sans budget, délais et
    rejeux dépasseraient 30 s, et le backend écrirait après que l'utilisateur a vu une erreur.

    **Une instance par action, qui garde ses lectures** : une transaction (`transaction`) et les
    associations d'une transaction (`_associations`) ne sont lues qu'une fois par instance. Une
    action enchaîne la resynchronisation (MET-10), puis son contrôle ou son contexte, sur la même
    donnée : chacun redemande ce dont il a besoin sans relire HubSpot. La mémoire vit et meurt
    avec l'instance — jamais de cache global, qui servirait une donnée périmée à l'action
    suivante. Sa seule écriture (`modifier_transaction`) oublie les lectures gardées de la
    transaction écrite : aucune lecture mémorisée ne peut être rendue fausse par l'instance
    elle-même. Les propriétés de contact, elles, sont relues à chaque appel : chaque
    lecteur en demande un jeu différent (`PROPRIETES_CONTACT`, `_GENERATION`, ou aucune).

    La correspondance des noms du portail est figée à la construction (`correspondance_active`
    à défaut d'une correspondance explicite) : une action lit tout sous les mêmes noms, même si
    un administrateur la modifie pendant ce temps.
    """

    def __init__(
        self,
        *,
        token: str | None = None,
        base_url: str | None = None,
        correspondance: CorrespondanceHubSpot | None = None,
    ) -> None:
        settings = get_settings()
        self._token = token or settings.HUBSPOT_PRIVATE_APP_TOKEN
        self._base_url = base_url or settings.HUBSPOT_API_BASE
        self._correspondance = correspondance or correspondance_active()
        self._transactions: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
        self._associations_lues: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self._lignes: dict[str, list[dict[str, Any]]] = {}

    @property
    def _client(self) -> httpx.AsyncClient:
        return client_http_partage(self._base_url)

    def _entetes(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }

    async def _appeler(
        self,
        methode: str,
        chemin: str,
        *,
        budget_secondes: float | None = BUDGET_APPEL_INTERACTIF_SECONDES,
        **kw: Any,
    ) -> Any:
        """Appel HubSpot authentifié, borné par le budget.

        Le budget se surcharge par appel ; `None` ne borne plus l'appel que par
        `EXTERNAL_TIMEOUT_SECONDS` à chaque tentative et `EXTERNAL_MAX_RETRIES`, pour un
        traitement de fond qu'aucun utilisateur n'attend.
        """
        return await appeler_json(
            self._client,
            methode,
            chemin,
            service=SERVICE_HUBSPOT,
            budget_secondes=budget_secondes,
            headers=self._entetes(),
            **kw,
        )

    # ------------------------------------------------------------------ transaction

    async def transaction(
        self, deal_id: str, *, proprietes: tuple[str, ...] = PROPRIETES_TRANSACTION
    ) -> dict[str, Any]:
        """Lit une transaction et ses propriétés (dont `dealname` — MET-13).

        Renvoie l'objet HubSpot brut (`{"id": …, "properties": {…}}`). La dérivation du numéro
        d'étude à partir de `dealname` appartient à `app/services/numero_etude.py` (MET-13/14) :
        ce client ne valide ni ne réécrit le nom de la transaction.

        Les propriétés sont demandées sous leur nom sur le portail et rendues sous leur nom
        canonique (`CorrespondanceHubSpot`).

        Lue une fois par instance et par jeu de propriétés ; une erreur n'est pas mémorisée.

        La même lecture rapporte les **entreprises associées** (`associations=companies`) : leurs
        identifiants, sans libellé — `entreprise_associee` n'en lit pas. Gardées comme les
        associations de l'instance, elles épargnent à `entreprise_associee` la lecture des
        associations qui précédait celle de l'entreprise, quand la transaction a été lue avant
        (une action après sa resynchronisation).
        """
        cle = (deal_id, proprietes)
        if cle not in self._transactions:
            noms, inverse = _traduire_noms(proprietes, self._correspondance.proprietes_transaction)
            objet = await self._appeler(
                "GET",
                f"/crm/objects/{VERSION_API_HUBSPOT}/deals/{deal_id}",
                params={
                    "properties": ",".join(noms),
                    "associations": "companies",
                    "archived": "false",
                },
            )
            self._garder_entreprises(deal_id, objet)
            self._transactions[cle] = self._transaction_canonique(objet, inverse)
        return self._transactions[cle]

    async def modifier_transaction(self, deal_id: str, proprietes: Mapping[str, str]) -> None:
        """Écrit des propriétés de la transaction (`PATCH`), sous leur nom canonique.

        Écrit les montants de l'étude, dont HubSpot est le seul stockage
        (`services/montants_hubspot.py`, §15.39), avec eux les dates de signature et de fin et
        la durée de la garantie qu'un document analysé écrit (PHA-09), et l'identifiant du canal
        Slack des intervenants (`services/canal_intervenants.py`, HUB-14), et le type de contrat
        de l'étude quand c'est HubSpot qui se trompe (`services/alignement_hubspot.py`). Les noms
        sont traduits vers le portail comme à la lecture, le type de contrat aussi : un code
        (`CE`, `CC`, `BC`) part sous la valeur du portail. Les lectures gardées de cette
        transaction sont oubliées : la suivante relit ce qui vient d'être écrit. Une propriété
        inconnue du portail fait lever `ProprieteInconnueError`.
        """
        table = self._correspondance.proprietes_transaction
        if PROPRIETE_TYPE_CONTRAT in proprietes:
            code = proprietes[PROPRIETE_TYPE_CONTRAT]
            proprietes = {
                **proprietes,
                PROPRIETE_TYPE_CONTRAT: self._correspondance.valeur_type_contrat(code),
            }
        try:
            await self._appeler(
                "PATCH",
                f"/crm/objects/{VERSION_API_HUBSPOT}/deals/{deal_id}",
                json={"properties": _noms_portail(proprietes, table)},
            )
        except IntegrationError as erreur:
            _relever_ecriture(
                erreur, OBJET_HUBSPOT_TRANSACTION, {nom: table.get(nom, nom) for nom in proprietes}
            )
        for cle in [cle for cle in self._transactions if cle[0] == deal_id]:
            del self._transactions[cle]

    def _garder_entreprises(self, deal_id: str, objet: Any) -> None:
        """Garde les entreprises associées que la lecture de la transaction rapporte, sous la
        forme des associations lues (`toObjectId`), dans l'ordre servi et sans doublon.

        HubSpot omet `associations` quand la transaction n'a aucune entreprise : c'est alors une
        liste vide, pas une lecture manquante. Il peut citer deux fois la même entreprise — une
        par type d'association (principale, sans libellé). Une transaction rendue sous un **autre**
        identifiant (fusionnée) n'est pas gardée : ses associations sont celles de la survivante.
        """
        if not isinstance(objet, dict) or str(objet.get("id")) != deal_id:
            return
        entreprises = (objet.get("associations") or {}).get("companies") or {}
        identifiants = dict.fromkeys(
            str(entree["id"])
            for entree in entreprises.get("results") or []
            if isinstance(entree, dict) and entree.get("id")
        )
        self._associations_lues.setdefault(
            (deal_id, "companies"), [{"toObjectId": identifiant} for identifiant in identifiants]
        )

    def _transaction_canonique(self, objet: Any, inverse: dict[str, str]) -> Any:
        """La transaction HubSpot sous sa forme canonique : propriétés sous leur nom, type de
        contrat en code (`CE`, `CC`, `BC`).

        Un type de contrat qui ne se traduit pas — vide, inconnu, ou code remplacé sur ce
        portail — vaut `None`, et l'objet porte sous `CLE_TYPE_CONTRAT_PORTAIL` ce que le
        portail en dit (`TypeContratPortail`) : le refus le cite tel quel.
        """
        if not isinstance(objet, dict):
            return objet
        proprietes = _canoniques(objet.get("properties"), inverse)
        canonique = {**objet, "properties": proprietes}
        if PROPRIETE_TYPE_CONTRAT in proprietes:
            brut = proprietes[PROPRIETE_TYPE_CONTRAT]
            valeurs = self._correspondance.valeurs_type_contrat
            code = _valeur_canonique(brut.strip(), valeurs) if isinstance(brut, str) else None
            if code not in TYPES_CONTRAT:
                code = None
                canonique[CLE_TYPE_CONTRAT_PORTAIL] = self._correspondance.type_contrat_portail(
                    brut
                )
            proprietes[PROPRIETE_TYPE_CONTRAT] = code
        return canonique

    async def transactions_presentes(self, deal_ids: list[str]) -> set[str]:
        """Identifiants, parmi `deal_ids`, que HubSpot rend **sous ce même identifiant**.

        Lecture groupée (un appel par lot de 100), sans autre propriété que l'identifiant. Une
        transaction absente du résultat peut être supprimée, fusionnée (HubSpot rend alors la
        survivante, sous un autre identifiant) — ou simplement omise d'une réponse partielle
        (`207`) : ce client ne conclut rien, l'appelant confirme chaque absente à l'unité.
        Un lot refusé en `404` est rendu vide pour la même raison ; toute autre erreur est levée.
        """
        presentes: set[str] = set()
        for debut in range(0, len(deal_ids), _TAILLE_LOT_TRANSACTIONS):
            lot = deal_ids[debut : debut + _TAILLE_LOT_TRANSACTIONS]
            try:
                reponse = await self._appeler(
                    "POST",
                    f"/crm/objects/{VERSION_API_HUBSPOT}/deals/batch/read",
                    json={
                        "properties": ["hs_object_id"],
                        "inputs": [{"id": identifiant} for identifiant in lot],
                    },
                )
            except IntegrationError as erreur:
                if erreur.status == 404:
                    continue
                raise
            presentes.update(str(objet.get("id")) for objet in (reponse or {}).get("results") or [])
        return presentes & set(deal_ids)

    async def chercher_transactions(
        self,
        *,
        jeton_nom: str,
        type_contrat: str,
        proprietes: tuple[str, ...] = PROPRIETES_TRANSACTION,
    ) -> list[dict[str, Any]]:
        """Transactions dont le nom **contient le jeton** `jeton_nom` et du type donné (§5.1.1).

        Sert à retrouver la convention cadre d'un bon de commande : « 3938 - BC 2 » cherche les
        transactions de type `CC` dont le nom contient le jeton `3938`. L'API de recherche ne
        propose pas d'opérateur « commence par » : `CONTAINS_TOKEN` ratisse large, et
        **l'appelant filtre** sur la forme exacte du nom. Ce client ne décide rien.

        `POST /crm/objects/2026-09/deals/search` est une **lecture** malgré le verbe (le corps porte
        les filtres) : couverte par `crm.objects.deals.read`, sans scope supplémentaire (INT-02).
        Rejouée comme un `GET` par `appeler_json` (timeout, `429`, `5xx`) : c'est une lecture,
        donc idempotente, et le rejeu est sans risque. Seul un appel qui consomme quelque chose
        côté serveur doit passer `rejouable=False` — ce client n'en émet aucun.

        `type_contrat` est un code interne (`CC`) : le filtre porte sur la propriété et la valeur
        du portail (`CorrespondanceHubSpot`), et les résultats reviennent sous les noms canoniques.
        """
        correspondance = self._correspondance
        noms, inverse = _traduire_noms(proprietes, correspondance.proprietes_transaction)
        propriete_type = correspondance.proprietes_transaction.get(
            PROPRIETE_TYPE_CONTRAT, PROPRIETE_TYPE_CONTRAT
        )
        reponse = await self._appeler(
            "POST",
            f"/crm/objects/{VERSION_API_HUBSPOT}/deals/search",
            json={
                "filterGroups": [
                    {
                        "filters": [
                            {
                                "propertyName": "dealname",
                                "operator": "CONTAINS_TOKEN",
                                "value": jeton_nom,
                            },
                            {
                                "propertyName": propriete_type,
                                "operator": "EQ",
                                "value": correspondance.valeur_type_contrat(type_contrat),
                            },
                        ]
                    }
                ],
                "properties": noms,
                "limit": _LIMITE_RECHERCHE,
            },
        )
        return [
            self._transaction_canonique(objet, inverse)
            for objet in (reponse or {}).get("results") or []
        ]

    # ------------------------------------------------------------------ associations

    async def contacts_associes(
        self, deal_id: str, *, proprietes: tuple[str, ...] = PROPRIETES_CONTACT
    ) -> list[ContactAssocie]:
        """Contacts associés à la transaction **avec leurs libellés d'association** (§5.2).

        C'est le cœur de §5.2 : les rôles métier ne sont pas des propriétés de contact, ce sont
        des **libellés portés par l'association** contact ↔ transaction. L'API les sert en
        ligne (`associationTypes[].label`), ce qui évite tout appel au schéma d'associations —
        donc tout scope supplémentaire.

        Les libellés sont renvoyés sous leur forme **canonique** (`CorrespondanceHubSpot`), sans
        autre normalisation ni interprétation (MET-03) ; un libellé d'ETIC remplacé sur ce
        portail, qui n'y désigne plus le même rôle, est écarté.
        Avec `proprietes=()`, un seul appel : les contacts rendus n'ont alors aucune propriété.
        """
        table_libelles = self._correspondance.libelles_association
        associations = await self._associations(deal_id, "contacts")
        if not associations:
            return []

        ids = [str(assoc["toObjectId"]) for assoc in associations]
        # `proprietes=()` : l'appelant ne veut que les identifiants et les libellés. La lecture
        # groupée serait un appel de plus, et des données personnelles lues pour rien (NFR-05).
        proprietes_par_id = await self._lire_contacts(ids, proprietes) if proprietes else {}

        contacts: list[ContactAssocie] = []
        for assoc in associations:
            contact_id = str(assoc["toObjectId"])
            types = tuple(assoc.get("associationTypes") or ())
            bruts = (str(t["label"]) for t in types if isinstance(t, dict) and t.get("label"))
            libelles = tuple(
                libelle
                for libelle in (_valeur_canonique(brut, table_libelles) for brut in bruts)
                if libelle is not None
            )
            contacts.append(
                ContactAssocie(
                    contact_id=contact_id,
                    libelles=libelles,
                    proprietes=proprietes_par_id.get(contact_id, {}),
                )
            )
        return contacts

    async def a_une_entreprise(self, deal_id: str) -> bool:
        """Vrai si une entreprise est associée à la transaction (INT-01), sans lire ses
        propriétés. Aucun appel si la transaction a déjà été lue par cette instance ; sinon
        celui des associations."""
        return bool(await self._associations(deal_id, "companies"))

    async def entreprise_associee(
        self, deal_id: str, *, proprietes: tuple[str, ...] = PROPRIETES_ENTREPRISE
    ) -> EntrepriseAssociee | None:
        """Entreprise associée à la transaction, ou `None` s'il n'y en a aucune (INT-01).

        Une transaction sans entreprise est un cas **normal** (HUB-06) : on renvoie `None`, pas
        une erreur. Si plusieurs entreprises sont associées, la première est retenue — HubSpot
        n'en désigne qu'une comme entreprise principale de la transaction.

        Un appel si la transaction a déjà été lue par cette instance, qui en a gardé les
        entreprises associées (`transaction`) ; sinon deux, en série — l'association, puis
        l'entreprise.
        """
        associations = await self._associations(deal_id, "companies")
        if not associations:
            return None
        entreprise_id = str(associations[0]["toObjectId"])
        objet = await self._appeler(
            "GET",
            f"/crm/objects/{VERSION_API_HUBSPOT}/companies/{entreprise_id}",
            params={"properties": ",".join(proprietes), "archived": "false"},
        )
        return EntrepriseAssociee(
            entreprise_id=str(objet.get("id", entreprise_id)),
            proprietes=dict(objet.get("properties") or {}),
        )

    async def contacts(
        self, ids: list[str], *, proprietes: tuple[str, ...] = PROPRIETES_CONTACT
    ) -> dict[str, dict[str, Any]]:
        """Propriétés de contacts désignés par leur identifiant, indexées par identifiant.

        Un contact inconnu de HubSpot (supprimé, fusionné) est simplement absent du résultat.
        """
        return await self._lire_contacts(ids, proprietes) if ids else {}

    async def contacts_et_portail(
        self, ids: list[str], *, proprietes: tuple[str, ...], noms_portail: tuple[str, ...]
    ) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        """Deux jeux de propriétés des **mêmes** contacts, en une seule lecture groupée.

        `proprietes` sont rendues sous leur nom canonique, comme par `contacts` ; `noms_portail`
        sous leur nom du portail, comme par `proprietes_portail` (§15.15). La lecture demande
        l'union des deux, et chaque moitié ne rend que les siennes : un nom du portail homonyme
        d'un nom canonique traduit ne se mélange pas à lui. Rien n'est demandé de plus que ce que
        deux lectures séparées demanderaient (NFR-05).
        """
        if not ids:
            return {}, {}
        noms, inverse = _traduire_noms(proprietes, self._correspondance.proprietes_contact)
        bruts = await self.proprietes_portail(
            "contacts", ids, tuple(dict.fromkeys((*noms, *noms_portail)))
        )
        demandes, du_portail = set(noms), set(noms_portail)
        return (
            {
                identifiant: self._contact_canonique(
                    {nom: valeur for nom, valeur in valeurs.items() if nom in demandes}, inverse
                )
                for identifiant, valeurs in bruts.items()
            },
            {
                identifiant: {nom: valeur for nom, valeur in valeurs.items() if nom in du_portail}
                for identifiant, valeurs in bruts.items()
            },
        )

    # ------------------------------------------------------------------ définitions du portail

    async def definitions_proprietes(
        self, objet: str, *, depuis_cache: bool = False
    ) -> dict[str, dict[str, Any]]:
        """Définitions des propriétés du portail pour `objet` (`deals`, `companies` ou
        `contacts`), par nom interne : `name`, `label`, `type`, `options`…

        Sert à vérifier la correspondance HubSpot avant de l'enregistrer, à proposer les
        propriétés d'une balise et à imprimer le libellé d'une option (§15.15) : **un** appel par
        objet, options comprises, quel que soit le nombre de noms. Une propriété inconnue est
        simplement absente ; un scope manquant lève `IntegrationError` de statut `403`. Couverte
        par les scopes de lecture des objets (`crm.objects.deals.read`,
        `crm.objects.companies.read`, `crm.objects.contacts.read`), que l'API properties accepte
        (INT-02).

        `depuis_cache` : servi par le cache court du processus (`TTL_CACHE_DEFINITIONS_SECONDES`)
        — la génération, qui n'y lit que des libellés d'option. La vérification d'une
        correspondance ou d'une balise, qui suit une modification du portail, lit toujours le
        portail. Seule une lecture réussie est mise en cache ; le résultat est partagé, et ne se
        modifie pas.
        """
        cle = f"{self._base_url}|{objet}"
        if depuis_cache and (en_cache := _cache_definitions.lire(cle)) is not None:
            return en_cache
        reponse = await self._appeler(
            "GET", f"/crm/properties/{VERSION_API_HUBSPOT}/{objet}", params={"archived": "false"}
        )
        definitions = {
            str(definition["name"]): dict(definition)
            for definition in (reponse or {}).get("results") or []
            if isinstance(definition, dict) and definition.get("name")
        }
        _cache_definitions.ecrire(cle, definitions, TTL_CACHE_DEFINITIONS_SECONDES)
        return definitions

    async def proprietes_portail(
        self, objet: str, ids: list[str], noms: tuple[str, ...]
    ) -> dict[str, dict[str, Any]]:
        """Propriétés `noms` des objets `ids` (`deals`, `companies` ou `contacts`), **sous leur
        nom du portail**, par identifiant — lecture groupée, un appel par lot de 100.

        Sert les balises qui désignent une propriété du portail (§15.15) : l'admin l'a choisie
        dans la liste du portail, sous son nom du portail. La correspondance HubSpot ne s'y
        applique donc **pas** — traduire `date_de_signature` vers un nom canonique la rendrait
        sous une autre clé que celle que la balise attend. Lecture seule malgré le `POST`
        (corps porteur des identifiants), couverte par les scopes de lecture des objets (INT-02).
        Rien n'est mémorisé : la génération lit ces valeurs une fois, et ne les persiste pas.
        """
        if not ids or not noms:
            return {}
        par_id: dict[str, dict[str, Any]] = {}
        for debut in range(0, len(ids), _TAILLE_LOT_OBJETS):
            lot = ids[debut : debut + _TAILLE_LOT_OBJETS]
            reponse = await self._appeler(
                "POST",
                f"/crm/objects/{VERSION_API_HUBSPOT}/{objet}/batch/read",
                json={
                    "properties": list(noms),
                    "inputs": [{"id": identifiant} for identifiant in lot],
                },
            )
            for element in (reponse or {}).get("results") or []:
                par_id[str(element.get("id"))] = dict(element.get("properties") or {})
        return par_id

    # ------------------------------------------------------------------ lignes (§15.41)

    async def lignes_transaction(self, deal_id: str) -> list[dict[str, Any]]:
        """Lignes de la transaction (`{"id", "properties"}`), propriétés `PROPRIETES_LIGNE` sous
        leur nom canonique — les associations, puis une lecture groupée.

        Lues une fois par instance, comme la transaction ; une écriture de lignes les oublie.
        Lecture seule malgré le `POST` de la lecture groupée, couverte par
        `crm.objects.line_items.read`.
        """
        if deal_id in self._lignes:
            return self._lignes[deal_id]
        associations = await self._associations(deal_id, OBJET_HUBSPOT_LIGNE)
        identifiants = list(
            dict.fromkeys(
                str(entree["toObjectId"])
                for entree in associations
                if isinstance(entree, dict) and entree.get("toObjectId")
            )
        )
        noms, inverse = _traduire_noms(PROPRIETES_LIGNE, self._correspondance.proprietes_ligne)
        bruts = await self.proprietes_portail(OBJET_HUBSPOT_LIGNE, identifiants, tuple(noms))
        lignes = [
            {"id": identifiant, "properties": _canoniques(bruts[identifiant], inverse)}
            for identifiant in identifiants
            if identifiant in bruts
        ]
        self._lignes[deal_id] = lignes
        return lignes

    async def modifier_lignes(
        self, deal_id: str, modifier: Mapping[str, Mapping[str, str]]
    ) -> None:
        """Modifie des lignes de la transaction (§15.41), par identifiant, propriétés sous leur
        nom canonique — par lots (`batch/update`). Une panne au-delà du premier lot laisse les
        lots précédents écrits ; une propriété inconnue du portail fait lever
        `ProprieteInconnueError`. Les lignes gardées par l'instance sont oubliées."""
        table = self._correspondance.proprietes_ligne
        entrees = [
            {"id": identifiant, "properties": _noms_portail(proprietes, table)}
            for identifiant, proprietes in modifier.items()
        ]
        try:
            for debut in range(0, len(entrees), _TAILLE_LOT_OBJETS):
                await self._appeler(
                    "POST",
                    f"{self._chemin_lignes}/batch/update",
                    json={"inputs": entrees[debut : debut + _TAILLE_LOT_OBJETS]},
                )
        except IntegrationError as erreur:
            envoyees = {
                nom: table.get(nom, nom) for proprietes in modifier.values() for nom in proprietes
            }
            _relever_ecriture(erreur, OBJET_HUBSPOT_LIGNE, envoyees)
        finally:
            self._oublier_lignes(deal_id)

    async def supprimer_lignes(self, deal_id: str, identifiants: Sequence[str]) -> None:
        """Supprime (archive) des lignes de la transaction (§15.41), par lots (`batch/archive`).
        Une suppression ne se défait pas : l'appelant la place en dernier. Les lignes gardées
        par l'instance sont oubliées."""
        try:
            for debut in range(0, len(identifiants), _TAILLE_LOT_OBJETS):
                lot = identifiants[debut : debut + _TAILLE_LOT_OBJETS]
                await self._appeler(
                    "POST",
                    f"{self._chemin_lignes}/batch/archive",
                    json={"inputs": [{"id": identifiant} for identifiant in lot]},
                )
        finally:
            self._oublier_lignes(deal_id)

    @staticmethod
    def lots_de_lignes(identifiants: Sequence[str]) -> list[list[str]]:
        """Les lots d'un appel groupé sur des lignes (`modifier_lignes`, `supprimer_lignes`) :
        qui doit savoir lesquels HubSpot a acceptés les envoie un à un."""
        return [
            list(identifiants[debut : debut + _TAILLE_LOT_OBJETS])
            for debut in range(0, len(identifiants), _TAILLE_LOT_OBJETS)
        ]

    @property
    def _chemin_lignes(self) -> str:
        return f"/crm/objects/{VERSION_API_HUBSPOT}/{OBJET_HUBSPOT_LIGNE}"

    async def creer_ligne(self, deal_id: str, proprietes: Mapping[str, str]) -> str:
        """Crée une ligne associée à la transaction (§15.41), propriétés sous leur nom canonique ;
        rend son identifiant. Une création rendue sans identifiant est une réponse hors contrat
        (`IntegrationError` `invalid_response`), une propriété inconnue du portail un
        `ProprieteInconnueError`. Les lignes gardées par l'instance sont oubliées.

        Appelée une à une par qui doit savoir, en cas de panne, quelles lignes sont déjà créées
        — pour les défaire (`montants_hubspot.ecrire`). **Jamais rejouée** : une création dont
        la réponse s'est perdue a pu aboutir, et la rejouer créerait la ligne deux fois ; c'est
        l'appelant qui relit les lignes pour savoir."""
        chemin = self._chemin_lignes
        table = self._correspondance.proprietes_ligne
        try:
            reponse = await self._appeler(
                "POST",
                chemin,
                rejouable=False,
                json={
                    "properties": _noms_portail(proprietes, table),
                    "associations": [
                        {
                            "to": {"id": deal_id},
                            "types": [
                                {
                                    "associationCategory": "HUBSPOT_DEFINED",
                                    "associationTypeId": ASSOCIATION_LIGNE_VERS_TRANSACTION,
                                }
                            ],
                        }
                    ],
                },
            )
        except IntegrationError as erreur:
            _relever_ecriture(
                erreur, OBJET_HUBSPOT_LIGNE, {nom: table.get(nom, nom) for nom in proprietes}
            )
        finally:
            self._oublier_lignes(deal_id)
        identifiant = reponse.get("id") if isinstance(reponse, Mapping) else None
        if identifiant is None or not str(identifiant).strip():
            raise reponse_hors_contrat(SERVICE_HUBSPOT, f"POST {chemin}", "ligne sans identifiant")
        return str(identifiant)

    def _oublier_lignes(self, deal_id: str) -> None:
        """Oublie les lignes et les associations de lignes gardées pour cette transaction."""
        self._lignes.pop(deal_id, None)
        self._associations_lues.pop((deal_id, OBJET_HUBSPOT_LIGNE), None)

    # ------------------------------------------------------------------ propriétaires (GEN-19)

    async def _lire_proprietaire(self, owner_id: str) -> dict[str, Any] | None:
        """`GET /crm/owners/2026-09/{ownerId}` (scope `crm.objects.owners.read`), ou `None` si
        le propriétaire est inconnu — supprimé, archivé (`404`), ou désigné par un identifiant
        qui n'est pas numérique, auquel cas rien n'est appelé. Un appel par propriétaire, plutôt
        que la liste paginée de tous, qui servirait le nom et l'e-mail de chacun (NFR-05). Toute
        erreur autre que `404` est levée (`IntegrationError`)."""
        if not owner_id.isdigit():
            return None
        try:
            objet = await self._appeler(
                "GET",
                f"/crm/owners/{VERSION_API_HUBSPOT}/{owner_id}",
                params={"idProperty": "id", "archived": "false"},
            )
        except IntegrationError as erreur:
            if erreur.status == 404:
                return None
            raise
        return objet if isinstance(objet, dict) else {}

    async def proprietaire(self, owner_id: str) -> Proprietaire | None:
        """Le propriétaire HubSpot `owner_id` et son utilisateur, ou `None` s'il est inconnu
        (`_lire_proprietaire`).

        Le `userId` est le seul champ lu de la réponse ; HubSpot l'omet pour un utilisateur
        **désactivé** (`user_id` à `None`). Un utilisateur trouvé est gardé 5 minutes
        (`TTL_CACHE_PROPRIETAIRES_SECONDES`).
        """
        cle = f"{self._base_url}|{owner_id}"
        if owner_id.isdigit() and (en_cache := _cache_proprietaires.lire(cle)) is not None:
            return Proprietaire(owner_id=owner_id, user_id=en_cache)
        objet = await self._lire_proprietaire(owner_id)
        if objet is None:
            return None
        brut = objet.get("userId")
        if isinstance(brut, bool) or brut is None or not str(brut).strip():
            return Proprietaire(owner_id=owner_id, user_id=None)
        utilisateur = str(brut).strip()
        _cache_proprietaires.ecrire(cle, utilisateur, TTL_CACHE_PROPRIETAIRES_SECONDES)
        return Proprietaire(owner_id=owner_id, user_id=utilisateur)

    async def coordonnees_proprietaire(self, owner_id: str) -> CoordonneesProprietaire | None:
        """L'e-mail et le nom du propriétaire `owner_id`, ou `None` s'il est inconnu
        (`_lire_proprietaire`) — pour l'inviter au canal Slack des intervenants (HUB-14).
        Jamais en cache : ce sont des coordonnées (NFR-05)."""
        objet = await self._lire_proprietaire(owner_id)
        if objet is None:
            return None

        def texte(cle: str) -> str:
            valeur = objet.get(cle)
            return valeur.strip() if isinstance(valeur, str) else ""

        nom = " ".join(morceau for morceau in (texte("firstName"), texte("lastName")) if morceau)
        return CoordonneesProprietaire(email=texte("email") or None, nom=nom or None)

    async def libelles_association_contacts(self) -> list[str]:
        """Libellés d'association transaction → contact définis sur le portail.

        Le champ `label` est celui que sert la lecture des associations (`contacts_associes`) :
        c'est lui que la correspondance des rôles compare. Couvert par les scopes de lecture
        des objets, comme la lecture des associations (INT-02).
        """
        reponse = await self._appeler(
            "GET", f"/crm/associations/{VERSION_API_HUBSPOT}/deals/contacts/labels"
        )
        return [
            str(entree["label"])
            for entree in (reponse or {}).get("results") or []
            if isinstance(entree, dict) and entree.get("label")
        ]

    # ------------------------------------------------------------------ interne

    async def _associations(self, deal_id: str, vers: str) -> list[dict[str, Any]]:
        """Associations sortantes d'une transaction (libellés inclus), paginées.

        Lues une fois par instance (docstring de la classe) : la resynchronisation lit les
        associations de contacts sans propriétés, le contrôle ou le contexte qui la suit ne
        relit que les propriétés des contacts.
        """
        cle = (deal_id, vers)
        if cle in self._associations_lues:
            return self._associations_lues[cle]
        resultats: list[dict[str, Any]] = []
        params: dict[str, Any] = {"limit": _LIMITE_ASSOCIATIONS}
        while True:
            page = await self._appeler(
                "GET",
                f"/crm/objects/{VERSION_API_HUBSPOT}/deals/{deal_id}/associations/{vers}",
                params=params,
            )
            resultats.extend(page.get("results") or [])
            apres = ((page.get("paging") or {}).get("next") or {}).get("after")
            if not apres:
                self._associations_lues[cle] = resultats
                return resultats
            params = {"limit": _LIMITE_ASSOCIATIONS, "after": apres}

    async def _lire_contacts(
        self, ids: list[str], proprietes: tuple[str, ...]
    ) -> dict[str, dict[str, Any]]:
        """Lecture groupée des contacts (un appel par lot de 100, quotas HubSpot obligent).

        `POST /crm/objects/2026-09/contacts/batch/read` est une **lecture** malgré le verbe POST (le
        corps porte la liste d'identifiants) : elle est couverte par `crm.objects.contacts.read`
        et ne modifie rien.

        Propriétés demandées sous leur nom sur le portail (`proprietes_portail`), rendues sous
        leur nom canonique.
        """
        noms, inverse = _traduire_noms(proprietes, self._correspondance.proprietes_contact)
        bruts = await self.proprietes_portail("contacts", ids, tuple(noms))
        return {
            identifiant: self._contact_canonique(valeurs, inverse)
            for identifiant, valeurs in bruts.items()
        }

    def _contact_canonique(
        self, valeurs: Mapping[str, Any], inverse: dict[str, str]
    ) -> dict[str, Any]:
        """Un contact sous sa forme canonique : propriétés sous leur nom, type de contact et
        civilité en valeur canonique (`_valeur_canonique` : une valeur canonique remplacée sur ce
        portail ne désigne plus rien et vaut `None`)."""
        proprietes = _canoniques(valeurs, inverse)
        for propriete, table in (
            (PROPRIETE_TYPE_CONTACT, self._correspondance.valeurs_type_contact),
            (PROPRIETE_CIVILITE_CONTACT, self._correspondance.valeurs_civilite_contact),
        ):
            brut = proprietes.get(propriete)
            if isinstance(brut, str):
                proprietes[propriete] = _valeur_canonique(brut.strip(), table)
        return proprietes
