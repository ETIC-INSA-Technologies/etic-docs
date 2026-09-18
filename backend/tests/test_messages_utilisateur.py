"""Messages d'erreur montrés à l'utilisateur — ni renvoi au cahier, ni jargon d'implémentation.

Le `message` d'une erreur d'API n'est pas un journal : la carte HubSpot l'affiche tel quel dans
son repli « Opération refusée » (`conflict`, `invalid_request`, `validation_error`,
`json_schema_invalid`, `invalid_status_transition`, `payload_too_large`), et l'admin fait de
même pour ses refus de saisie. Un membre y lirait donc un code d'exigence (`MET-14`), un renvoi
(`§5.1.1`) ou un nom de fichier du dépôt (`DIRECTORY_API.md`) sans pouvoir en faire quoi que ce
soit.

Deux vérifications complémentaires :

- **statique**, sur tout `app/` : chaque message littéral passé à `AppError` ou à ses
  fabriques (`conflict`, `invalid_request`, `conflit_si_doublon`…), les valeurs par défaut de
  leur paramètre `message`, et les motifs des validateurs de `schemas/` (repris dans
  `details.errors[].msg`). Les messages des `IntegrationError` n'y figurent pas : ils ne vont
  qu'aux journaux, la réponse n'en porte qu'un texte générique (`traduire_en_app_error`) ;
- **par HTTP**, sur les deux messages construits à l'exécution que la carte reçoit le plus
  souvent : le refus de validation d'un corps et le dépassement de taille.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from tests.aides import RACINE_APP, chemin_avec_params, erreur, modules_applicatifs

#: Code d'exigence (`MET-14`, `ADM-02`, `NFR-06`), renvoi de section, nom de fichier du dépôt.
MOTIF_INTERDIT = re.compile(r"[A-Z]{2,4}-\d{2}|§|\.md\b")

#: Mots français courants écrits sans leurs accents : un message ainsi rédigé paraît cassé.
MOTIF_SANS_ACCENTS = re.compile(
    r"\b(donnees|envoyees|requete|etat|ete|reessayez|ulterieurement|depasse|autorisee|"
    r"momentanement|fonctionnalite)\b",
    re.IGNORECASE,
)

#: Fabriques dont le message est le **premier** argument positionnel.
_MESSAGE_EN_PREMIER = frozenset(
    {
        "unauthenticated",
        "forbidden",
        "not_found",
        "conflict",
        "invalid_request",
        "not_implemented",
        "external_service_unavailable",
        "conflit_si_doublon",
        "_erreur_schema",
    }
)
#: Constructeurs dont le message est le **second** argument positionnel (après le code).
_MESSAGE_EN_SECOND = frozenset({"AppError", "reponse_erreur", "_valeur_refusee"})


Portee = dict[str, list[ast.AST]]


def _affectations(noeuds: list[ast.stmt] | ast.AST) -> Portee:
    """Affectations simples `nom = valeur` — toutes, une variable pouvant en recevoir plusieurs
    (`message = exc.detail if … else "…"`, puis `message = _MESSAGE_INTERNE`)."""
    portee: Portee = {}
    racines = noeuds if isinstance(noeuds, list) else [noeuds]
    for racine in racines:
        for noeud in ast.walk(racine):
            if isinstance(noeud, ast.Assign) and len(noeud.targets) == 1:
                cible, valeur = noeud.targets[0], noeud.value
            elif isinstance(noeud, ast.AnnAssign) and noeud.value is not None:
                cible, valeur = noeud.target, noeud.value
            else:
                continue
            if isinstance(cible, ast.Name):
                portee.setdefault(cible.id, []).append(valeur)
    return portee


def _texte(noeud: ast.AST, portee: Portee) -> list[str]:
    """Parties littérales d'un message : chaîne, f-string, concaténation, conditionnelle,
    variable ou constante nommée, entrée d'une table de messages (`messages[raison]`)."""
    if isinstance(noeud, ast.Constant) and isinstance(noeud.value, str):
        return [noeud.value]
    if isinstance(noeud, ast.JoinedStr):
        return ["".join(v.value if isinstance(v, ast.Constant) else "…" for v in noeud.values)]
    if isinstance(noeud, ast.BinOp) and isinstance(noeud.op, ast.Add):
        return ["".join(_texte(noeud.left, portee) + _texte(noeud.right, portee))]
    if isinstance(noeud, ast.IfExp):
        return _texte(noeud.body, portee) + _texte(noeud.orelse, portee)
    if isinstance(noeud, ast.Name):
        return [t for valeur in portee.get(noeud.id, []) for t in _texte(valeur, portee)]
    if isinstance(noeud, ast.Subscript):
        return _texte(noeud.value, portee)
    if isinstance(noeud, ast.Dict):
        return [t for valeur in noeud.values if valeur for t in _texte(valeur, portee)]
    return []


def _nom_appele(appel: ast.Call) -> str | None:
    if isinstance(appel.func, ast.Name):
        return appel.func.id
    if isinstance(appel.func, ast.Attribute):
        return appel.func.attr
    return None


def _argument_message(appel: ast.Call, *, validateur: bool) -> ast.AST | None:
    nom = _nom_appele(appel)
    if nom in _MESSAGE_EN_PREMIER or (validateur and nom == "ValueError"):
        argument = appel.args[0] if appel.args else None
    elif nom in _MESSAGE_EN_SECOND:
        argument = appel.args[1] if len(appel.args) > 1 else None
    else:
        return None
    for mot_cle in appel.keywords:
        if mot_cle.arg == "message":
            argument = mot_cle.value
    return argument


def _messages(chemin: Path) -> list[tuple[int, str]]:
    """Messages destinés à l'utilisateur dans un module, avec leur ligne.

    Une variable se résout dans la fonction qui l'utilise, puis au niveau du module — jamais
    dans une autre fonction : un paramètre `message` n'est pas la variable homonyme d'à côté.
    """
    arbre = ast.parse(chemin.read_text(encoding="utf-8"))
    validateur = chemin.is_relative_to(RACINE_APP / "schemas")
    module = _affectations([n for n in arbre.body if isinstance(n, (ast.Assign, ast.AnnAssign))])
    fonctions = [
        n for n in ast.walk(arbre) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]

    trouves: list[tuple[int, str]] = []
    vus: set[int] = set()
    for fonction in fonctions:
        parametres = fonction.args.args + fonction.args.kwonlyargs
        portee = {**module, **{p.arg: [] for p in parametres}, **_affectations(fonction.body)}
        defauts: list[ast.expr | None] = [None] * (
            len(fonction.args.args) - len(fonction.args.defaults)
        )
        defauts += fonction.args.defaults + fonction.args.kw_defaults
        for parametre, defaut in zip(parametres, defauts, strict=True):
            if parametre.arg == "message" and defaut is not None:
                trouves += [(fonction.lineno, t) for t in _texte(defaut, module)]
        for noeud in ast.walk(fonction):
            if isinstance(noeud, ast.Call) and id(noeud) not in vus:
                vus.add(id(noeud))
                argument = _argument_message(noeud, validateur=validateur)
                if argument is not None:
                    trouves += [(noeud.lineno, t) for t in _texte(argument, portee)]
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Call) and id(noeud) not in vus:
            argument = _argument_message(noeud, validateur=validateur)
            if argument is not None:
                trouves += [(noeud.lineno, t) for t in _texte(argument, module)]
    return trouves


def _tous_les_messages() -> list[tuple[str, int, str]]:
    return [
        (str(chemin.relative_to(RACINE_APP.parent)), ligne, texte)
        for chemin in modules_applicatifs()
        for ligne, texte in _messages(chemin)
    ]


def test_le_balayage_voit_les_messages_de_l_api() -> None:
    """Garde-fou du garde-fou : un balayage qui ne trouverait plus rien serait vert à tort."""
    messages = {texte for _, _, texte in _tous_les_messages()}

    assert len(messages) > 50
    # Un message de chaque forme : littéral, f-string, table de messages, défaut de fabrique.
    assert "Un paramètre porte déjà cette clé." in messages
    assert any(m.startswith("Le nom de la transaction HubSpot « …") for m in messages)
    assert any("ETIC Docs ne choisit pas à votre place" in m for m in messages)
    assert "Ressource introuvable." in messages


def test_aucun_message_d_erreur_ne_renvoie_au_cahier_des_charges() -> None:
    fautifs = [
        f"{module}:{ligne} — {texte}"
        for module, ligne, texte in _tous_les_messages()
        if MOTIF_INTERDIT.search(texte)
    ]

    assert fautifs == []


def test_aucun_message_d_erreur_n_est_ecrit_sans_accents() -> None:
    fautifs = [
        f"{module}:{ligne} — {texte}"
        for module, ligne, texte in _tous_les_messages()
        if MOTIF_SANS_ACCENTS.search(texte)
    ]

    assert fautifs == []


# --- Messages construits à l'exécution, tels que la carte les reçoit ----------------------------


@pytest.fixture
def poster_carte(client, entetes_carte, entetes_write, make_liaison):
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")

    def _poster(corps: bytes):
        chemin = chemin_avec_params("/api/v1/carte/etudes", userId="HS-1")
        return client.post(
            chemin,
            content=corps,
            headers={
                **entetes_carte(chemin, methode="POST", corps=corps),
                **entetes_write,
                "Content-Type": "application/json",
            },
        )

    return _poster


def _lisible(message: str) -> bool:
    return not MOTIF_INTERDIT.search(message) and not MOTIF_SANS_ACCENTS.search(message)


def test_un_corps_invalide_envoye_par_la_carte_recoit_un_message_lisible(poster_carte) -> None:
    reponse = poster_carte(json.dumps({"hubspot_deal_id": ""}).encode())

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "validation_error"
    assert corps["message"] == "Les données envoyées sont invalides."
    assert _lisible(corps["message"])


def test_un_corps_trop_gros_envoye_par_la_carte_recoit_un_message_lisible(poster_carte) -> None:
    reponse = poster_carte(json.dumps({"hubspot_deal_id": "D" * (1024 * 1024)}).encode())

    assert reponse.status_code == 413, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "payload_too_large"
    assert corps["message"] == "Les données envoyées dépassent la taille maximale autorisée (1 Mo)."
    assert _lisible(corps["message"])
