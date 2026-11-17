"""Contrat consommé par la carte HubSpot — garde-fou d'alignement (HUB-01 à HUB-10).

**Répartition des garanties.** Les types de réponse de la carte sont générés depuis l'OpenAPI
(`hubspot-card/src/app/cards/api/openapi.gen.ts`, `npm run gen:api` de la carte, restreint aux
routes `/api/v1/carte/*`) et `api/types.ts` n'en donne que des alias. Présence, nullabilité,
type et valeurs d'enum de chaque champ lu sont donc vérifiés par `tsc` contre ce fichier, que la
CI régénère et compare (job 2, `scripts/verifier.sh contrat`). Ce test garde ce qu'aucun
compilateur ne voit : la jonction entre les chaînes de `client.ts` et les routes servies, et ce
que la carte recopie à la main.

**Ce que ce test lit.** Rien n'est recopié ici : tout est tiré des sources de la carte.

- `api/client.ts` : chaque appel `appeler<T>(chemin, { methode, parametres, corps })` donne la
  route, la méthode, les paramètres de requête, les clés du corps et le type de réponse attendu.
- `api/types.ts` : les alias vers les schémas générés, et les codes recopiés (`CODE_*`,
  `RAISON_*`, `CIBLE_*`, états d'analyse…).
- `api/openapi.gen.ts` : les routes et les schémas qu'il décrit.
- `components/erreurs.tsx` : les codes d'erreur traités (`case CODE_…`) et ceux qui retombent
  **explicitement** sur un rendu générique (`CODES_…_SANS_ECRAN`).
- `config.ts` et `app-hsmeta.json` : la base des appels et `permittedUrls.fetch` ; les scopes
  de l'app, confrontés à ceux que justifie `INTEGRATIONS.md` §1.2.

**Ce qu'il garantit.** Il échoue si :

- la carte appelle une route, une méthode, un paramètre ou une clé de corps que l'API ne connaît
  pas, ou omet un paramètre obligatoire — et, en sens inverse, laisse sans appel une route de
  carte servie (c'était le cas de `GET /carte/documents`, repli d'une compatibilité morte) ;
- le type qu'un appel attend n'est pas, par son alias, le schéma que la route sert ;
- `types.ts` décrit à la main une forme que le contrat donne (une interface ou un objet au lieu
  d'un alias) — c'est ainsi que le miroir d'autrefois a dérivé, deux fois ;
- `openapi.gen.ts` ne décrit pas exactement les routes de carte servies et les schémas qu'elles
  atteignent (fichier périmé : `npm run gen:api` de la carte) ;
- un champ servi à la carte n'est lu nulle part : les schémas de la carte ne portent que ce
  qu'elle lit (`app/schemas/carte.py`), un champ servi pour rien alourdit chaque ouverture
  (c'était le cas de `lien_admin`, servi, déclaré et ignoré) ;
- la carte branche un code d'erreur inconnu du backend, ou laisse un code du backend sans
  traitement ni repli déclaré ; ou un code recopié diffère de celui du backend.

**Limite assumée.** « Lu nulle part » se vérifie par nom (`.champ` hors des fichiers de types) :
un champ homonyme lu sur un autre objet suffit à le satisfaire. Elle attrape le cas réel, un
champ que plus aucun code ne touche. Les champs de schémas partagés avec l'admin que la carte ne
lit pas sont nommés dans `CHAMPS_SERVIS_NON_LUS`, plutôt que couverts par un homonyme.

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
from app.services import documents, frais, generation, nommage, synchronisation_action
from tests.aides import source, sources_front

pytestmark = pytest.mark.croise

#: Racine de la carte. Variable de module, pour pouvoir rejouer ce test sur une autre version de
#: la carte (extraite par `git archive`) et vérifier qu'il en aurait vu les défauts.
RACINE_CARTE = Path(__file__).resolve().parents[2] / "hubspot-card" / "src" / "app"

#: Codes produits par la carte elle-même, jamais par le backend.
CODES_LOCAUX_CARTE = frozenset({"reponse_illisible"})

#: Champs **servis à la carte et qu'elle ne lit pas**, par schéma OpenAPI, dits ici plutôt que
#: masqués par un homonyme lu ailleurs. Tous viennent de schémas partagés avec l'admin
#: (`schemas/generation.py`, `schemas/document.py`), qui les affiche.
CHAMPS_SERVIS_NON_LUS = frozenset(
    {
        # Chemin de configuration d'une balise : un détail que la carte n'affiche pas.
        ("DonneeManquanteOut", "source"),
        # Provenance d'une donnée manquante, en clair : la carte ne l'affiche pas, le `message`
        # dit déjà où corriger. Son code (`origine`), lui, est lu : il attache « Régler les taux ».
        ("DonneeManquanteOut", "origine_libelle"),
        # Doublons de ce que la carte lit ailleurs : `type.famille`, `document.id`.
        ("ApercuGenerationOut", "famille"),
        # Libellé de la famille (« Commercial ») : la fenêtre de génération ne l'affiche plus,
        # il chargeait l'en-tête sans rien apprendre de plus que le type choisi.
        ("ApercuGenerationOut", "famille_libelle"),
        ("DocumentConcerneOut", "id"),
        # Avenants (`schemas/document.py::AvenantsOut`, commun à l'admin) : la carte n'importe
        # pas de document, et ne lit donc pas ce qu'un document accepte par import.
        ("DocumentCarteOut", "types_avenant_acceptes"),
    }
)

#: Seules formes de `types.ts` écrites à la main hors des codes : la lecture défensive de
#: l'enveloppe d'erreur, dont le corps peut venir d'un proxy (champs tous facultatifs).
INTERFACES_LOCALES = frozenset({"EnveloppeErreur"})

#: Seule forme admise pour un `export type` de `types.ts` : un nom (`Schemas` ou un autre alias),
#: suivi d'accès indexés, éventuellement sous `NonNullable<…>` — ni objet, ni union, ni `&`.
DERIVATION = re.compile(r"(?:NonNullable<)?(\w+)(?:\[(?:'[\w.-]+'|number)\])*>?")

#: Fichiers de types de la carte : ni l'un ni l'autre ne « lit » un champ.
FICHIERS_DE_TYPES = frozenset({"types.ts", "openapi.gen.ts"})


# --------------------------------------------------------------------------------------------
# Lecture des sources TypeScript — volontairement minimale : la carte suit un style régulier
# (`prettier`), et ce test échoue bruyamment plutôt que de deviner s'il ne reconnaît pas une forme.
# --------------------------------------------------------------------------------------------


def _source(chemin: str) -> str:
    return source(RACINE_CARTE / chemin)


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


@dataclass
class TypesCarte:
    #: Interfaces écrites à la main (nom seul : leur forme n'est pas confrontée).
    interfaces: set[str] = field(default_factory=set)
    #: Alias exportés : nom → expression TypeScript.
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

    def schema(self, alias: str) -> str | None:
        """Schéma OpenAPI qu'un alias désigne (`Schemas['X']`, au besoin par un autre alias qui
        le nomme tel quel), sinon `None`."""
        expression = self.alias.get(alias, "")
        if expression in self.alias:
            return self.schema(expression)
        trouve = re.fullmatch(r"Schemas\['([\w.-]+)'\]", expression)
        return trouve[1] if trouve else None


def lire_types() -> TypesCarte:
    source = _sans_commentaires(_source("cards/api/types.ts"))
    types = TypesCarte()
    # Exportées ou non : une forme locale écrite à la main est une forme écrite à la main.
    types.interfaces = set(re.findall(r"\binterface (\w+)", source))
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


def _nom_schema(ref: str) -> str:
    return ref.removeprefix("#/components/schemas/")


def schemas_atteints(openapi: dict[str, Any], racines: Any) -> set[str]:
    """Schémas que `racines` (fragment du document) atteint, de proche en proche par `$ref`.

    Même parcours que `restreindreALaCarte` de `frontend/scripts/gen-api.mjs`, réécrit ici
    volontairement : c'est lui qui contrôle le fichier que l'autre produit."""
    schemas = openapi["components"]["schemas"]
    atteints: set[str] = set()
    a_voir = [racines]
    while a_voir:
        noeud = a_voir.pop()
        if isinstance(noeud, list):
            a_voir.extend(noeud)
        elif isinstance(noeud, dict):
            ref = noeud.get("$ref")
            if isinstance(ref, str) and _nom_schema(ref) not in atteints:
                atteints.add(_nom_schema(ref))
                a_voir.append(schemas[_nom_schema(ref)])
            a_voir.extend(noeud.values())
    return atteints


def lire_genere() -> tuple[set[str], set[str]]:
    """(routes, schémas) que décrit `openapi.gen.ts`."""
    source = _source("cards/api/openapi.gen.ts")
    debut_paths = source.index("export interface paths {")
    debut_components = source.index("export interface components {")
    fin_components = source.index("\nexport ", debut_components + 1)
    routes = set(re.findall(r'^    "(/[^"]+)": \{$', source[debut_paths:debut_components], re.M))
    # Un nom qui n'est pas un identifiant (`Foo-Output`) est écrit entre guillemets.
    schemas = set(
        re.findall(r'^        "?([\w.-]+)"?: ', source[debut_components:fin_components], re.M)
    )
    return routes, schemas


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
# Réponses : types générés, alias, champs lus
# --------------------------------------------------------------------------------------------

#: Schéma de l'enveloppe d'erreur, lue par `client.ts` sur toute réponse non `ok`.
ENVELOPPE_ERREUR = {"$ref": "#/components/schemas/ErrorEnvelope"}


def _schemas_servis_a_la_carte(openapi: dict[str, Any], appels: list[AppelCarte]) -> set[str]:
    """Schémas des réponses que la carte lit : succès de chaque appel, et enveloppe d'erreur."""
    racines = [_schema_succes(_operation(openapi, appel)) for appel in appels]
    return schemas_atteints(openapi, [*racines, ENVELOPPE_ERREUR])


def test_le_fichier_genere_decrit_exactement_le_contrat_de_la_carte(openapi) -> None:
    """`openapi.gen.ts` est commité : périmé, `tsc` vérifierait la carte contre un contrat qui
    n'est plus servi. La CI le compare octet par octet (job 2) ; ici, routes et schémas."""
    prefixe = urlparse(_base_api_carte()).path.rstrip("/") + "/"
    servies = {chemin for chemin in openapi["paths"] if chemin.startswith(prefixe)}
    routes, schemas = lire_genere()
    attendus = schemas_atteints(openapi, [openapi["paths"][chemin] for chemin in servies])
    assert routes == servies, (
        f"routes servies absentes : {sorted(servies - routes)} ; "
        f"routes générées non servies : {sorted(routes - servies)} — `npm run gen:api` de la carte"
    )
    assert schemas == attendus, (
        f"schémas manquants : {sorted(attendus - schemas)} ; "
        f"schémas en trop : {sorted(schemas - attendus)} — `npm run gen:api` de la carte"
    )


def test_types_ts_n_ecrit_aucune_forme_du_contrat_a_la_main(types_carte) -> None:
    """Le miroir écrit à la main a dérivé deux fois sans qu'aucune suite ne le voie : la carte a lu
    des champs que l'API n'a jamais servis, puis ignoré `lien_admin`. Chaque type est désormais un
    alias d'un schéma généré, ou d'un alias qui en dérive ; seule l'enveloppe d'erreur, lue sans
    la croire, est écrite à la main."""
    assert types_carte.interfaces == INTERFACES_LOCALES, (
        f"interfaces écrites à la main : {sorted(types_carte.interfaces - INTERFACES_LOCALES)}"
    )
    a_la_main = sorted(
        nom
        for nom, expression in types_carte.alias.items()
        if not (trouve := DERIVATION.fullmatch(expression))
        or trouve[1] not in {"Schemas", *types_carte.alias}
    )
    assert not a_la_main, f"types de types.ts qui ne dérivent pas du contrat : {a_la_main}"


def test_chaque_appel_attend_le_schema_que_sa_route_sert(openapi, types_carte, appels) -> None:
    """`appeler<T>` caste la réponse : rien ne compile en erreur si `T` désigne le schéma d'une
    autre route. L'alias de `T` doit être le schéma de la réponse 200/201 de la route appelée."""
    ecarts = []
    for appel in appels:
        servi = _schema_succes(_operation(openapi, appel))
        attendu = _nom_schema(servi.get("$ref", "(schéma en ligne)"))
        lu = types_carte.schema(appel.type_reponse)
        if lu != attendu:
            ecarts.append(f"{appel.fonction} : attend {appel.type_reponse} ({lu}), sert {attendu}")
    assert not ecarts, "\n".join(ecarts)


def test_chaque_champ_servi_est_lu_par_la_carte(openapi, appels) -> None:
    """Un champ servi mais jamais lu est un contrat mort — `lien_admin` l'a été.

    Servi, déclaré, testé côté backend, il n'était lu par aucun composant : la carte reconstruisait
    le lien depuis un domaine en dur. Ce test l'aurait signalé. Les tests de la carte et leurs
    fabriques ne comptent pas : un champ que seul un test lit reste mort.
    """
    schemas = openapi["components"]["schemas"]
    servis = {
        (nom, champ)
        for nom in _schemas_servis_a_la_carte(openapi, appels)
        for champ in schemas[nom].get("properties", {})
    }
    lecteurs = "\n".join(
        source(chemin)
        for chemin in sources_front(RACINE_CARTE / "cards", "*.ts*", sans_tests=True)
        if chemin.name not in FICHIERS_DE_TYPES
    )
    lecteurs = _sans_commentaires(lecteurs)
    morts = sorted(
        f"{schema}.{champ}"
        for schema, champ in servis - CHAMPS_SERVIS_NON_LUS
        if not re.search(rf"\.{champ}\b", lecteurs)
    )
    assert not morts, f"champs servis à la carte et lus nulle part : {morts}"
    assert servis >= CHAMPS_SERVIS_NON_LUS, (
        f"CHAMPS_SERVIS_NON_LUS cite des champs que la carte ne reçoit plus : "
        f"{sorted(CHAMPS_SERVIS_NON_LUS - servis)}"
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
    `services/generation`, de `services/nommage.py`, de `core/errors.py`, de
    `services/documents.py` et de `services/frais.py` : une constante
    prise ailleurs par la carte fera échouer ce test, qui devra alors l'aller chercher où
    elle vit."""
    assert types_carte.raisons, "aucune constante RAISON_* relevée dans types.ts"
    for nom, valeur in sorted(types_carte.raisons.items()):
        attendu = next(
            (
                getattr(module, nom)
                for module in (
                    synchronisation_action,
                    generation,
                    nommage,
                    errors,
                    documents,
                    frais,
                )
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
