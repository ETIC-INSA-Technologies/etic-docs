"""Contrat consommé par la carte HubSpot — garde-fou d'alignement (HUB-01 à HUB-10).

**Pourquoi ce fichier existe.** La carte est compilée séparément du backend et ne peut pas
dériver ses types de l'OpenAPI comme le fait l'admin web (`ARCHITECTURE.md` §8) : elle en tient
un miroir écrit à la main, `hubspot-card/src/app/cards/api/types.ts`. Un miroir dérive — c'est
arrivé deux fois sans qu'aucune suite ne bronche : la carte a lu des champs que l'API n'a jamais
servis, puis a ignoré `lien_admin`, servi et déclaré, pour reconstruire le lien de l'admin depuis
un domaine en dur.

**Ce que ce test lit.** Rien n'est recopié ici : tout est tiré des sources de la carte.

- `api/client.ts` : chaque appel `appeler<T>(chemin, { methode, parametres, corps })` donne la
  route, la méthode, les paramètres de requête, les clés du corps et le type de réponse attendu.
- `api/types.ts` : les interfaces, confrontées **champ par champ** au schéma OpenAPI de la
  réponse, récursivement et dans les deux sens — présence, nullabilité, type de base, valeurs
  d'un enum.
- `components/erreurs.tsx` : les codes d'erreur traités (`case CODE_…`) et ceux qui retombent
  **explicitement** sur un rendu générique (`CODES_…_SANS_ECRAN`).
- `config.ts` et `app-hsmeta.json` : la base des appels et `permittedUrls.fetch` ; les scopes
  de l'app, confrontés à ceux que justifie `INTEGRATIONS.md` §1.2.

**Ce qu'il garantit.** Il échoue si la carte :

- appelle une route, une méthode, un paramètre ou une clé de corps que l'API ne connaît pas, ou
  omet un paramètre obligatoire — et, en sens inverse, laisse sans appel une route de carte
  servie (c'était le cas de `GET /carte/documents`, repli d'une compatibilité morte) ;
- déclare un champ que l'API ne sert pas, le croit non nul quand l'API peut l'omettre, lui
  prête un autre type de base ou d'autres valeurs d'enum ;
- ne déclare pas un champ que l'API lui sert : les schémas de la carte ne portent que ce qu'elle
  lit (`app/schemas/carte.py`), un champ servi pour rien alourdit chaque ouverture ;
- déclare un champ qu'elle ne lit nulle part (c'était le cas de `lien_admin`) ;
- branche un code d'erreur inconnu du backend, ou laisse un code du backend sans traitement ni
  repli déclaré.

**Limite assumée.** « Lu nulle part » se vérifie par nom (`.champ` hors de `types.ts`) : un
champ homonyme lu sur un autre objet suffit à le satisfaire. C'est le prix d'une vérification
sans compilateur TypeScript ; elle attrape le cas réel, un champ que plus aucun code ne touche.
Les champs de schémas partagés avec l'admin que la carte ne lit pas sont nommés dans
`CHAMPS_SERVIS_NON_LUS`, plutôt que couverts par un homonyme.

Règle d'entretien : toute modification de `types.ts`, `client.ts` ou `erreurs.tsx` se vérifie ici,
dans le même commit.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, get_args
from urllib.parse import urlparse

import pytest
from fastapi import FastAPI

from app.core import constants, errors, natures
from app.integrations import base as integrations_base
from app.integrations.ia.base import TAILLE_MAX_CONTEXTE
from app.schemas.incoherence import ActionMet10
from app.services import generation, nommage, synchronisation_action
from tests.aides import source, sources_front

pytestmark = pytest.mark.croise

#: Racine de la carte. Variable de module, pour pouvoir rejouer ce test sur une autre version de
#: la carte (extraite par `git archive`) et vérifier qu'il en aurait vu les défauts.
RACINE_CARTE = Path(__file__).resolve().parents[2] / "hubspot-card" / "src" / "app"

#: Codes produits par la carte elle-même, jamais par le backend.
CODES_LOCAUX_CARTE = frozenset({"reponse_illisible"})

#: Champs **servis à la carte et qu'elle ne lit pas**, dits ici plutôt que masqués par un
#: homonyme lu ailleurs. Tous viennent de schémas partagés avec l'admin (`schemas/generation.py`),
#: qui les affiche : « servi ⇒ déclaré » oblige la carte à les déclarer.
CHAMPS_SERVIS_NON_LUS = frozenset(
    {
        # Chemin de configuration d'une balise : un détail que la carte n'affiche pas.
        ("DonneeManquante", "source"),
        # Provenance d'une donnée manquante, en clair : la carte ne l'affiche pas, le `message`
        # dit déjà où corriger. Son code (`origine`), lui, est lu : il attache « Régler les taux ».
        ("DonneeManquante", "origine_libelle"),
        # Doublons de ce que la carte lit ailleurs : `type.famille`, `document.id`.
        ("ApercuGeneration", "famille"),
        # Libellé de la famille (« Commercial ») : la fenêtre de génération ne l'affiche plus,
        # il chargeait l'en-tête sans rien apprendre de plus que le type choisi.
        ("ApercuGeneration", "famille_libelle"),
        ("DocumentConcerne", "id"),
        # Avenants (`schemas/document.py::AvenantsOut`, commun à l'admin) : la carte n'importe
        # pas de document, et ne lit donc pas ce qu'un document accepte par import.
        ("DocumentCarte", "types_avenant_acceptes"),
    }
)


# --------------------------------------------------------------------------------------------
# Lecture des sources TypeScript — volontairement minimale : la carte suit un style régulier
# (`prettier`), et ce test échoue bruyamment plutôt que de deviner s'il ne reconnaît pas une forme.
# --------------------------------------------------------------------------------------------


def _source(chemin: str) -> str:
    return (RACINE_CARTE / chemin).read_text(encoding="utf-8")


def _sans_commentaires(source: str) -> str:
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    return re.sub(r"^\s*//.*$", "", source, flags=re.M)


def _bloc(source: str, ouvrant: int) -> str:
    """Contenu entre l'accolade (ou le crochet) en `ouvrant` et sa fermante."""
    paires = {"{": "}", "[": "]", "(": ")", "<": ">"}
    pile = [paires[source[ouvrant]]]
    for i in range(ouvrant + 1, len(source)):
        car = source[i]
        if car in "{[(":
            pile.append(paires[car])
        elif car in "}])" and car == pile[-1]:
            pile.pop()
            if not pile:
                return source[ouvrant + 1 : i]
    raise AssertionError(f"bloc non fermé à la position {ouvrant}")


def _decouper(texte: str, separateur: str) -> list[str]:
    """Découpe au premier niveau (hors accolades, crochets, chevrons, parenthèses)."""
    morceaux, profondeur, courant = [], 0, []
    for car in texte:
        if car in "{[(<":
            profondeur += 1
        elif car in "}])>":
            profondeur -= 1
        if car == separateur and profondeur == 0:
            morceaux.append("".join(courant))
            courant = []
        else:
            courant.append(car)
    morceaux.append("".join(courant))
    return [m.strip() for m in morceaux if m.strip()]


@dataclass(frozen=True)
class ChampTs:
    nom: str
    optionnel: bool
    type_ts: str


@dataclass
class TypesCarte:
    interfaces: dict[str, list[ChampTs]] = field(default_factory=dict)
    alias: dict[str, str] = field(default_factory=dict)
    constantes: dict[str, str] = field(default_factory=dict)
    #: Cibles d'un type de document, recopiées par la carte (`CIBLE_*`).
    cibles: dict[str, str] = field(default_factory=dict)
    #: Raisons de refus (`details.raison`) sur lesquelles la carte branche (`RAISON_*`).
    raisons: dict[str, str] = field(default_factory=dict)
    #: Codes de `core/constants.py` recopiés par la carte : états, écarts et erreurs de l'analyse
    #: du phasage (`ETAT_ANALYSE_*`, `ECART_*`, `ERREUR_ANALYSE_*`), provenance d'une donnée
    #: manquante (`ORIGINE_DONNEE_*`).
    analyse: dict[str, str] = field(default_factory=dict)
    #: Liste `ETATS_ANALYSE_OUVERTS`, résolue en codes.
    etats_ouverts: list[str] = field(default_factory=list)
    #: `TAILLE_MAX_CONTEXTE`, ou `None` si la carte ne la déclare pas.
    taille_max_contexte: int | None = None


def _champs(corps: str) -> list[ChampTs]:
    champs = []
    for declaration in _decouper(corps, ";"):
        trouve = re.fullmatch(r"(\w+)(\??)\s*:\s*(.+)", declaration, flags=re.S)
        assert trouve, f"déclaration de champ illisible : {declaration!r}"
        champs.append(ChampTs(trouve[1], bool(trouve[2]), " ".join(trouve[3].split())))
    return champs


def lire_types() -> TypesCarte:
    source = _sans_commentaires(_source("cards/api/types.ts"))
    types = TypesCarte()
    for trouve in re.finditer(r"export interface (\w+)\s*\{", source):
        types.interfaces[trouve[1]] = _champs(_bloc(source, trouve.end() - 1))
    for trouve in re.finditer(r"export type (\w+)\s*=\s*([^;]+);", source):
        types.alias[trouve[1]] = " ".join(trouve[2].split())
    for trouve in re.finditer(r"export const (CODE_\w+)\s*=\s*'([^']+)'", source):
        types.constantes[trouve[1]] = trouve[2]
    # Relevées à part des codes d'erreur : `constantes` est confrontée aux `CODE_*` du backend,
    # où une cible n'a rien à faire.
    for trouve in re.finditer(r"export const (CIBLE_\w+)\s*=\s*'([^']+)'", source):
        types.cibles[trouve[1]] = trouve[2]
    for trouve in re.finditer(r"export const ((?:RAISON|ACTION|TYPE)_\w+)\s*=\s*'([^']+)'", source):
        types.raisons[trouve[1]] = trouve[2]
    motif_analyse = (
        r"export const ((?:ETAT_ANALYSE|ECART|ERREUR_ANALYSE|ORIGINE_DONNEE)_\w+)\s*=\s*'([^']+)'"
    )
    for trouve in re.finditer(motif_analyse, source):
        types.analyse[trouve[1]] = trouve[2]
    ouverts = re.search(r"export const ETATS_ANALYSE_OUVERTS\b[^=]*=\s*\[", source)
    if ouverts:
        noms = _decouper(_bloc(source, ouverts.end() - 1), ",")
        types.etats_ouverts = [types.analyse.get(nom, nom) for nom in noms]
    taille = re.search(r"export const TAILLE_MAX_CONTEXTE\s*=\s*(\d+)", source)
    types.taille_max_contexte = int(taille[1]) if taille else None
    return types


@dataclass(frozen=True)
class AppelCarte:
    fonction: str
    chemin: str
    methode: str
    type_reponse: str
    parametres: frozenset[str]
    corps: frozenset[str] | None


def _cles(objet: str) -> frozenset[str]:
    return frozenset(re.findall(r"(\w+)\s*:", objet))


def _cles_du_corps(corps: str, cles_corps_cible: frozenset[str]) -> frozenset[str]:
    """Clés d'un corps, `...corpsCible(…)` déroulé en celles de `corpsCible`."""
    deroule = re.sub(r"\.\.\.corpsCible\([^)]*\)", "", corps)
    cles = _cles(deroule)
    return cles | cles_corps_cible if "...corpsCible(" in corps else cles


def lire_appels() -> list[AppelCarte]:
    """Appels réseau de `client.ts` : un par `appeler<T>(…)`.

    Un corps qui déroule `...corpsCible(…)` reçoit les clés de cette fonction."""
    source = _sans_commentaires(_source("cards/api/client.ts"))
    cles_corps_cible = frozenset()
    if definition := re.search(r"function corpsCible\([^)]*\)[^{]*\{", source):
        corps_definition = _bloc(source, definition.end() - 1)
        retour = re.search(r"return\s*\{", corps_definition)
        assert retour, "corpsCible : objet retourné introuvable"
        cles_corps_cible = _cles(_bloc(corps_definition, retour.end() - 1))
    appels = []
    for trouve in re.finditer(r"export function (\w+)\([^)]*\)[^{]*\{", source):
        corps_fonction = _bloc(source, trouve.end() - 1)
        appel = re.search(r"appeler<(\w+)>\(", corps_fonction)
        if appel is None:
            continue
        arguments = _decouper(_bloc(corps_fonction, appel.end() - 1), ",")
        chemin, options = arguments[0], (arguments[1] if len(arguments) > 1 else "{}")
        methode = re.search(r"methode\s*:\s*'(\w+)'", options)
        parametres = re.search(r"parametres\s*:\s*\{", options)
        corps = re.search(r"corps\s*:\s*\{", options)
        # Chemin littéral seulement : une route choisie à l'exécution échapperait à ce test.
        assert chemin.startswith("'"), f"{trouve[1]} : chemin non littéral ({chemin})"
        appels.append(
            AppelCarte(
                fonction=trouve[1],
                chemin=chemin.strip("'"),
                methode=(methode[1] if methode else "GET").lower(),
                type_reponse=appel[1],
                parametres=_cles(_bloc(options, parametres.end() - 1))
                if parametres
                else frozenset(),
                corps=_cles_du_corps(_bloc(options, corps.end() - 1), cles_corps_cible)
                if corps
                else None,
            )
        )
    assert appels, "aucun appel `appeler<T>(…)` trouvé dans client.ts"
    return appels


def _base_api_carte() -> str:
    trouve = re.search(r"BASE_API_CARTE\s*=\s*'([^']+)'", _source("cards/config.ts"))
    assert trouve, "BASE_API_CARTE introuvable dans config.ts"
    return trouve[1]


# --------------------------------------------------------------------------------------------
# Confrontation d'un type TypeScript à un schéma OpenAPI
# --------------------------------------------------------------------------------------------


class Confrontation:
    """Compare un type de la carte au schéma servi et accumule les écarts, lisibles."""

    def __init__(self, openapi: dict[str, Any], types: TypesCarte) -> None:
        self.schemas = openapi["components"]["schemas"]
        self.types = types
        self.ecarts: list[str] = []
        self.interfaces_vues: set[str] = set()

    def _resoudre(self, schema: dict[str, Any]) -> dict[str, Any]:
        while "$ref" in schema:
            schema = self.schemas[schema["$ref"].rsplit("/", 1)[-1]]
        return schema

    def _alternatives_oa(self, schema: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]:
        schema = self._resoudre(schema)
        variantes = schema.get("anyOf") or schema.get("oneOf") or [schema]
        resolues = [self._resoudre(v) for v in variantes]
        nullable = any(v.get("type") == "null" for v in resolues)
        return [v for v in resolues if v.get("type") != "null"], nullable

    def _alternatives_ts(self, type_ts: str) -> list[str]:
        alternatives = []
        for alternative in _decouper(type_ts, "|"):
            if alternative in self.types.alias:
                alternatives.extend(self._alternatives_ts(self.types.alias[alternative]))
            else:
                alternatives.append(alternative)
        return alternatives

    @staticmethod
    def _type_oa(schema: dict[str, Any]) -> str:
        if "type" in schema:
            return str(schema["type"])
        if "properties" in schema:
            return "object"
        return "inconnu"

    def _accepte(self, alternatives: list[str], schema: dict[str, Any], chemin: str) -> bool:
        """Vrai si l'une des alternatives TypeScript accepte toute valeur de `schema`."""
        type_oa = self._type_oa(schema)
        if type_oa in ("integer", "number"):
            return "number" in alternatives
        if type_oa == "boolean":
            return "boolean" in alternatives
        if type_oa == "string":
            if "string" in alternatives:
                return True
            litteraux = {a.strip("'") for a in alternatives if a.startswith("'")}
            valeurs = set(schema.get("enum", [])) | (
                {schema["const"]} if "const" in schema else set()
            )
            return bool(valeurs) and valeurs <= litteraux
        if type_oa == "array":
            for alternative in alternatives:
                if alternative.endswith("[]"):
                    interne = alternative[:-2].strip("()")
                    self.comparer(interne, schema.get("items", {}), f"{chemin}[]")
                    return True
            return False
        if type_oa == "object":
            if not schema.get("properties"):
                return any(a.startswith("Record<") for a in alternatives)
            # Union discriminée (`Field(discriminator=…)`, ex. les demandes de l'aperçu) : chaque
            # variante se confronte à l'interface dont le discriminant porte le même littéral,
            # pas à la première interface de l'union.
            discriminee = self._alternative_discriminee(alternatives, schema)
            if discriminee is not None:
                self._comparer_objet(discriminee, schema, chemin)
                return True
            for alternative in alternatives:
                if alternative in self.types.interfaces or alternative.startswith("{"):
                    self._comparer_objet(alternative, schema, chemin)
                    return True
            return False
        self.ecarts.append(f"{chemin} : schéma OpenAPI sans type exploitable ({schema})")
        return True

    def _alternative_discriminee(
        self, alternatives: list[str], schema: dict[str, Any]
    ) -> str | None:
        """L'interface TypeScript qu'une variante d'union discriminée désigne, ou `None` si la
        variante n'a pas de discriminant constant. Le discriminant est la propriété à valeur
        `const` que les variantes partagent ; l'interface retenue y porte le même littéral."""
        for nom, propriete in schema.get("properties", {}).items():
            valeur = self._resoudre(propriete).get("const")
            if not isinstance(valeur, str):
                continue
            for alternative in alternatives:
                champs = self.types.interfaces.get(alternative, ())
                if any(c.nom == nom and c.type_ts == f"'{valeur}'" for c in champs):
                    return alternative
        return None

    def _comparer_objet(self, type_ts: str, schema: dict[str, Any], chemin: str) -> None:
        if type_ts.startswith("{"):
            champs = _champs(_bloc(type_ts, 0))
        else:
            champs = self.types.interfaces[type_ts]
            self.interfaces_vues.add(type_ts)
        proprietes = schema.get("properties", {})
        requis = set(schema.get("required", []))
        for superflu in sorted(set(proprietes) - {champ.nom for champ in champs}):
            self.ecarts.append(
                f"{chemin}.{superflu} : servi par l'API, ni déclaré ni lu par la carte"
            )
        for champ in champs:
            ici = f"{chemin}.{champ.nom}"
            if champ.nom not in proprietes:
                self.ecarts.append(f"{ici} : lu par la carte, absent du contrat servi")
                continue
            _, nullable = self._alternatives_oa(proprietes[champ.nom])
            alternatives = self._alternatives_ts(champ.type_ts)
            tolere_absence = champ.optionnel or {"null", "undefined"} & set(alternatives)
            if (nullable or champ.nom not in requis) and not tolere_absence:
                self.ecarts.append(
                    f"{ici} : l'API peut l'omettre ou le rendre nul, la carte le déclare "
                    f"toujours présent ({champ.type_ts})"
                )
            self.comparer(champ.type_ts, proprietes[champ.nom], ici)

    def comparer(self, type_ts: str, schema: dict[str, Any], chemin: str) -> None:
        alternatives = [a for a in self._alternatives_ts(type_ts) if a not in ("null", "undefined")]
        variantes, _ = self._alternatives_oa(schema)
        for variante in variantes:
            if not self._accepte(alternatives, variante, chemin):
                self.ecarts.append(
                    f"{chemin} : l'API sert un {self._type_oa(variante)}, la carte attend "
                    f"`{type_ts}`"
                )


# --------------------------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------------------------


@pytest.fixture
def openapi(application: FastAPI) -> dict[str, Any]:
    """Contrat réellement servi — pas une copie, pas une intention."""
    return application.openapi()


#: Portée module : `types.ts` et `client.ts` ne sont lus et analysés qu'une fois ; aucun test ne
#: modifie ce qu'ils en tirent.
@pytest.fixture(scope="module")
def types_carte() -> TypesCarte:
    return lire_types()


@pytest.fixture(scope="module")
def appels() -> list[AppelCarte]:
    return lire_appels()


def _operation(openapi: dict[str, Any], appel: AppelCarte) -> dict[str, Any]:
    chemin = urlparse(_base_api_carte()).path.rstrip("/") + appel.chemin
    operation = openapi["paths"].get(chemin, {}).get(appel.methode)
    assert operation is not None, (
        f"{appel.fonction} : {appel.methode.upper()} {chemin} absent du contrat servi"
    )
    return operation


def _schema_succes(operation: dict[str, Any]) -> dict[str, Any]:
    for statut in ("200", "201"):
        if statut in operation["responses"]:
            return operation["responses"][statut]["content"]["application/json"]["schema"]
    raise AssertionError("aucune réponse 200/201 déclarée")


# --------------------------------------------------------------------------------------------
# Routes, méthodes, paramètres, corps
# --------------------------------------------------------------------------------------------


def test_la_carte_n_appelle_que_des_routes_servies(openapi, appels) -> None:
    """Chemin et méthode : la carte construit ses URL par chaînes, aucun compilateur ne veille."""
    for appel in appels:
        _operation(openapi, appel)


def test_les_parametres_de_requete_de_la_carte_sont_ceux_de_l_api(openapi, appels) -> None:
    ecarts = []
    for appel in appels:
        operation = _operation(openapi, appel)
        declares = {p["name"]: p for p in operation.get("parameters", []) if p["in"] == "query"}
        requis = {nom for nom, p in declares.items() if p.get("required")}
        if inconnus := appel.parametres - set(declares):
            ecarts.append(f"{appel.fonction} : paramètres inconnus de l'API {sorted(inconnus)}")
        if manquants := requis - appel.parametres:
            ecarts.append(f"{appel.fonction} : paramètres obligatoires omis {sorted(manquants)}")
    assert not ecarts, "\n".join(ecarts)


def test_les_corps_envoyes_par_la_carte_sont_ceux_de_l_api(openapi, appels) -> None:
    schemas = openapi["components"]["schemas"]
    ecarts = []
    for appel in appels:
        operation = _operation(openapi, appel)
        corps_attendu = operation.get("requestBody")
        if corps_attendu is None:
            if appel.corps:
                ecarts.append(f"{appel.fonction} : corps {sorted(appel.corps)} sans objet")
            continue
        schema = corps_attendu["content"]["application/json"]["schema"]
        schema = schemas[schema["$ref"].rsplit("/", 1)[-1]] if "$ref" in schema else schema
        if appel.corps is None:
            if corps_attendu.get("required"):
                ecarts.append(f"{appel.fonction} : corps obligatoire non envoyé")
            continue
        if inconnues := appel.corps - set(schema.get("properties", {})):
            ecarts.append(f"{appel.fonction} : clés de corps inconnues {sorted(inconnues)}")
        if manquantes := set(schema.get("required", [])) - appel.corps:
            ecarts.append(
                f"{appel.fonction} : clés de corps obligatoires omises {sorted(manquantes)}"
            )
    assert not ecarts, "\n".join(ecarts)


def test_chaque_route_de_carte_servie_est_appelee_par_la_carte(openapi, appels) -> None:
    """Une route de carte qu'aucun appel n'atteint est du code mort servi, et signé pour rien.

    `GET /carte/documents` l'a été : gardée en « repli » d'une carte antérieure alors que carte
    et backend sont toujours déployés dans leur dernière version.

    Aucune tolérance : les quatre routes de génération (HUB-08 à HUB-10) ont été servies un temps
    avant leurs écrans, sous une liste d'exception à échéance ; elle a disparu avec eux. Une route
    de carte se livre désormais avec l'écran qui l'appelle.
    """
    prefixe = urlparse(_base_api_carte()).path.rstrip("/")
    servies = {
        (chemin, methode)
        for chemin, operations in openapi["paths"].items()
        if chemin.startswith(prefixe + "/")
        for methode in operations
    }
    par_la_carte = {(appel.chemin, appel.methode) for appel in appels}
    appelees = {(prefixe + chemin, methode) for chemin, methode in par_la_carte}
    assert servies == appelees, (
        f"servies sans appel : {sorted(servies - appelees)} ; "
        f"appelées sans route : {sorted(appelees - servies)}"
    )


def test_la_base_des_appels_est_autorisee_par_l_app(appels) -> None:
    """`hubspot.fetch()` refuse (403) toute URL hors de `permittedUrls.fetch`."""
    manifeste = json.loads(_source("app-hsmeta.json"))
    autorisees = manifeste["config"]["permittedUrls"]["fetch"]
    base = _base_api_carte()
    for appel in appels:
        url = base + appel.chemin
        assert any(url.startswith(prefixe) for prefixe in autorisees), (
            f"{url} hors de permittedUrls.fetch {autorisees}"
        )


def test_les_scopes_de_l_app_sont_ceux_d_integrations() -> None:
    """Les scopes requis de l'app sont ceux que justifie `INTEGRATIONS.md` §1.2, décompte compris :
    un scope ajouté à la table pour un appel du backend ne peut plus manquer à l'app (`403`).
    Ne lit pas les appels du backend : la table se relit à chaque ajout d'appel HubSpot (§1.2)."""
    auth = json.loads(_source("app-hsmeta.json"))["config"]["auth"]
    # Un scope optionnel n'est pas accordé d'office : tout scope employé est requis.
    assert not auth["optionalScopes"]
    assert not auth["conditionallyRequiredScopes"]
    requis = set(auth["requiredScopes"])
    assert "oauth" in requis, "`oauth` est requis par la plateforme des projets (§1.2)"
    integrations = source(RACINE_CARTE.parents[2] / "INTEGRATIONS.md")
    table = re.search(r"^\| Scope \| Pourquoi.*?\n\n", integrations, re.MULTILINE | re.DOTALL)
    assert table, "table des scopes de `INTEGRATIONS.md` §1.2 introuvable"
    justifies = set(re.findall(r"^\| `([a-z_.]+)` \|", table[0], re.MULTILINE))
    assert requis - {"oauth"} == justifies, (
        f"déclarés sans justification : {sorted(requis - {'oauth'} - justifies)} ; "
        f"justifiés sans déclaration : {sorted(justifies - requis)}"
    )
    decompte = re.search(r"Soit \*\*(\w+)\*\* scopes", integrations[table.end() :])
    nombres = {5: "cinq", 6: "six", 7: "sept", 8: "huit", 9: "neuf", 10: "dix", 11: "onze"}
    assert decompte, "phrase « Soit **N** scopes » introuvable après la table de §1.2"
    assert decompte[1] == nombres.get(len(justifies)), (
        f"§1.2 annonce {decompte[1]} scopes, la table en justifie {len(justifies)}"
    )


# --------------------------------------------------------------------------------------------
# Réponses : champs, nullabilité, types de base
# --------------------------------------------------------------------------------------------


def test_les_types_de_la_carte_correspondent_aux_reponses_servies(
    openapi, types_carte, appels
) -> None:
    """Chaque champ déclaré par `types.ts` existe, avec une nullabilité et un type compatibles ;
    chaque champ servi à la carte est déclaré par `types.ts`."""
    confrontation = Confrontation(openapi, types_carte)
    for appel in appels:
        confrontation.comparer(
            appel.type_reponse,
            _schema_succes(_operation(openapi, appel)),
            f"{appel.fonction}→{appel.type_reponse}",
        )
    # Enveloppe d'erreur : lue par `client.ts` sur toute réponse non `ok`.
    confrontation.comparer(
        "EnveloppeErreur", {"$ref": "#/components/schemas/ErrorEnvelope"}, "EnveloppeErreur"
    )
    assert not confrontation.ecarts, "\n".join(confrontation.ecarts)


def test_types_ts_ne_decrit_que_des_reponses_de_l_api(openapi, types_carte, appels) -> None:
    """Une interface qu'aucune réponse n'atteint échappe à la confrontation : hors contrat."""
    confrontation = Confrontation(openapi, types_carte)
    for appel in appels:
        confrontation.comparer(appel.type_reponse, _schema_succes(_operation(openapi, appel)), "")
    confrontation.comparer("EnveloppeErreur", {"$ref": "#/components/schemas/ErrorEnvelope"}, "")
    orphelines = set(types_carte.interfaces) - confrontation.interfaces_vues
    assert not orphelines, f"interfaces de types.ts hors contrat : {sorted(orphelines)}"


def test_chaque_champ_declare_est_lu_par_la_carte(types_carte) -> None:
    """Un champ déclaré mais jamais lu est un contrat mort — `lien_admin` l'a été.

    Servi, déclaré, testé côté backend, il n'était lu par aucun composant : la carte reconstruisait
    le lien depuis un domaine en dur. Ce test l'aurait signalé. Les tests de la carte et leurs
    fabriques ne comptent pas : un champ que seul un test lit reste mort.
    """
    lecteurs = "\n".join(
        chemin.read_text(encoding="utf-8")
        for chemin in sources_front(RACINE_CARTE / "cards", "*.ts*", sans_tests=True)
        if chemin.name != "types.ts"
    )
    lecteurs = _sans_commentaires(lecteurs)
    morts = sorted(
        f"{interface}.{champ.nom}"
        for interface, champs in types_carte.interfaces.items()
        for champ in champs
        if (interface, champ.nom) not in CHAMPS_SERVIS_NON_LUS
        and not re.search(rf"\.{champ.nom}\b", lecteurs)
    )
    assert not morts, f"champs déclarés dans types.ts et lus nulle part : {morts}"
    declares = {
        (interface, champ.nom)
        for interface, champs in types_carte.interfaces.items()
        for champ in champs
    }
    assert declares >= CHAMPS_SERVIS_NON_LUS, (
        f"CHAMPS_SERVIS_NON_LUS cite des champs que types.ts ne déclare plus : "
        f"{sorted(CHAMPS_SERVIS_NON_LUS - declares)}"
    )


# --------------------------------------------------------------------------------------------
# Codes d'erreur
# --------------------------------------------------------------------------------------------


def _codes_backend() -> set[str]:
    """Tous les codes que l'API peut émettre : constantes `CODE_*` de `core/errors.py`.

    C'est l'ensemble **atteignable par les routes de la carte**, et non une approximation par
    excès : elles traversent la limite de taille (413), la validation (422), le filet (500), les
    gardes de signature, de liaison et de droits (401, 403, 409), les intégrations (502) et les
    services métier. Un code réservé à l'admin qui y entrerait un jour serait déjà traité.
    """
    codes = {
        valeur
        for nom, valeur in vars(errors).items()
        if nom.startswith("CODE_") and isinstance(valeur, str)
    }
    # Traduction des `IntegrationError` : doit rester l'un des codes ci-dessus.
    erreur_integration = integrations_base.IntegrationError("hubspot", "timeout", "délai dépassé")
    assert integrations_base.traduire_en_app_error(erreur_integration).code in codes
    return codes


def _codes_de_la_carte(types_carte: TypesCarte) -> tuple[set[str], set[str]]:
    """(codes traités par un écran dédié, codes renvoyés explicitement au rendu générique)."""
    source = _sans_commentaires(_source("cards/components/erreurs.tsx"))
    valeur = types_carte.constantes

    traites = set()
    for nom in re.findall(r"case (CODE_\w+)\s*:", source):
        assert nom in valeur, f"erreurs.tsx : {nom} n'est pas une constante de types.ts"
        traites.add(valeur[nom])

    replis = set()
    listes = re.findall(r"const CODES_\w+_SANS_ECRAN[^=]*=\s*\[([^\]]*)\]", source)
    assert listes, "erreurs.tsx : aucune liste de repli CODES_…_SANS_ECRAN"
    for liste in listes:
        for nom in re.findall(r"CODE_\w+", liste):
            assert nom in valeur, f"erreurs.tsx : {nom} n'est pas une constante de types.ts"
            replis.add(valeur[nom])
    return traites, replis


def test_les_cibles_de_la_carte_sont_celles_du_backend(types_carte) -> None:
    """`cible` est servie en `string` : rien ne compile en erreur si un code est renommé.

    La carte recopie les codes de cible pour ranger **chaque type dans sa section** (HUB-08,
    HUB-09, MET-20). Une cible renommée d'un seul côté ferait silencieusement disparaître un type
    de sa section — sans erreur, sans trou visible. D'où la vérification : chaque `CIBLE_*` de la
    carte vaut la constante du même nom de `core/natures.py`.
    """
    assert types_carte.cibles, "aucune constante CIBLE_* relevée dans types.ts"
    for nom, valeur in sorted(types_carte.cibles.items()):
        attendu = getattr(natures, nom, None)
        assert attendu == valeur, f"types.ts : {nom} = {valeur!r}, backend : {attendu!r}"


def test_les_raisons_de_refus_de_la_carte_sont_celles_du_backend(types_carte) -> None:
    """`details.raison` est une chaîne libre : une raison renommée d'un seul côté ferait
    silencieusement cesser la relecture du contexte après un refus pour incohérence (MET-10),
    ou la revérification après un refus de génération. Même chose pour les actions de MET-10
    (`ACTION_*`, lues dans `actions_fermees`) et le type d'un refus de confirmation (`TYPE_*`).

    Confrontées aux constantes de `services/synchronisation_action.py`, de
    `services/generation`, de `services/nommage.py` et de `core/errors.py` : une constante
    prise ailleurs par la carte fera échouer ce test, qui devra alors l'aller chercher où
    elle vit."""
    assert types_carte.raisons, "aucune constante RAISON_* relevée dans types.ts"
    for nom, valeur in sorted(types_carte.raisons.items()):
        attendu = next(
            (
                getattr(module, nom)
                for module in (synchronisation_action, generation, nommage, errors)
                if hasattr(module, nom)
            ),
            None,
        )
        assert attendu == valeur, f"types.ts : {nom} = {valeur!r}, backend : {attendu!r}"


def test_les_actions_de_met10_sont_celles_du_backend() -> None:
    """`actions_fermees` est typé par `ActionMet10`, miroir de `synchronisation_action.ACTIONS` :
    une action ajoutée d'un seul côté sortirait de l'énumération servie."""
    assert list(get_args(ActionMet10)) == list(synchronisation_action.ACTIONS)


def test_les_codes_d_analyse_de_la_carte_sont_ceux_du_backend(types_carte) -> None:
    """Le suivi d'une analyse tient à `'en_cours'` (la carte interroge tant que l'analyse
    travaille), le dépôt à `ETATS_ANALYSE_OUVERTS`, l'avertissement « cohérence non vérifiée »
    à `hubspot_indisponible`. Un code renommé d'un seul côté arrêterait le suivi ou tairait
    l'avertissement sans erreur : chaque constante doit valoir celle du même nom côté backend,
    et la liste des états ouverts être exactement celle du domaine. Même chose pour la
    provenance d'une donnée manquante (`ORIGINE_DONNEE_*`), qui attache « Régler les taux ».
    """
    assert types_carte.analyse, "aucune constante ETAT_ANALYSE_* relevée dans types.ts"
    for nom, valeur in sorted(types_carte.analyse.items()):
        attendu = getattr(constants, nom, None)
        assert attendu == valeur, f"types.ts : {nom} = {valeur!r}, backend : {attendu!r}"
    assert types_carte.etats_ouverts == list(constants.ETATS_ANALYSE_OUVERTS)


def test_la_taille_maximale_du_contexte_est_celle_du_backend(types_carte) -> None:
    """La carte refuse localement un contexte trop long (PHA-05) : avec une borne plus haute
    que celle du serveur, elle laisserait partir une saisie refusée en 422."""
    assert types_carte.taille_max_contexte == TAILLE_MAX_CONTEXTE


def test_les_codes_d_erreur_de_la_carte_existent_cote_backend(types_carte) -> None:
    """La carte branche sur `error.code` : un code qu'elle attend doit pouvoir arriver."""
    inconnus = set(types_carte.constantes.values()) - _codes_backend() - CODES_LOCAUX_CARTE
    assert not inconnus, f"codes de la carte inconnus du backend : {sorted(inconnus)}"


def test_chaque_code_du_backend_a_un_traitement_dans_la_carte(types_carte) -> None:
    """Sans écran ni repli déclaré, un code finirait en « ETIC Docs indisponible » — une panne
    affichée pour ce qui n'en est pas une (c'était le cas de `account_link_stale`).
    """
    traites, replis = _codes_de_la_carte(types_carte)
    assert not traites & replis, f"codes à la fois traités et en repli : {sorted(traites & replis)}"
    sans_traitement = _codes_backend() - traites - replis
    assert not sans_traitement, (
        f"codes du backend sans écran ni repli déclaré dans erreurs.tsx : {sorted(sans_traitement)}"
    )
