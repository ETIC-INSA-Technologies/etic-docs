"""Journalisation structurée — NFR-08 (`ARCHITECTURE.md` §9).

Le format des logs et le masquage des secrets n'étaient couverts par aucun test, alors que ce
sont eux qui rendent un incident diagnosticable : sans `correlation_id`, suivre une requête de
bout en bout est impossible ; sans masquage, un `extra` malheureux publie un jeton dans les
journaux agrégés du VPS mutualisé.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest

from app.core.logging import (
    JsonFormatter,
    configure_logging,
    get_correlation_id,
    set_correlation_id,
)

#: Format et arguments exacts du log d'accès d'uvicorn (`protocols/http/h11_impl.py`) :
#: `(client_addr, method, full_path, http_version, status_code)`, chemin **avec** sa query string.
_FORMAT_ACCES_UVICORN = '%s - "%s %s HTTP/%s" %d'

#: Retour SSO : `code` et `state` sont des secrets à usage unique, mais un secret quand même.
_CHEMIN_CALLBACK_SSO = "/api/v1/auth/callback?code=code-sso-secret&state=etat-sso-secret"
#: Appel de la carte : `hubspot.fetch()` ajoute l'identité de l'utilisateur à chaque requête.
_CHEMIN_CARTE = (
    "/api/v1/carte/etude?dealId=123&userId=42&portalId=8632125"
    "&userEmail=prenom.nom%40etic-insa.com&appId=7"
)


def _formater(**extra: Any) -> dict[str, Any]:
    """Formate un enregistrement réel avec le formatter de production, et relit son JSON."""
    enregistrement = logging.LogRecord(
        name="eticdocs.essai",
        level=logging.INFO,
        pathname=__file__,
        lineno=42,
        msg="evenement_de_test",
        args=(),
        exc_info=None,
    )
    for cle, valeur in extra.items():
        setattr(enregistrement, cle, valeur)
    return json.loads(JsonFormatter().format(enregistrement))


def test_nfr08_chaque_ligne_est_un_json_portant_les_champs_attendus() -> None:
    """Une ligne = un objet JSON : c'est ce qui rend les journaux exploitables par un agrégateur."""
    charge = _formater(service="hubspot")

    assert charge["level"] == "INFO"
    assert charge["logger"] == "eticdocs.essai"
    assert charge["message"] == "evenement_de_test"
    assert charge["service"] == "hubspot"
    assert charge["source"].endswith(":42")
    assert charge["timestamp"].endswith("+00:00"), "UTC explicite (VPS mutualisé, §9)"


def test_nfr08_le_correlation_id_de_la_requete_est_repris() -> None:
    """NFR-08 : suivre une requête de bout en bout est un simple filtre sur ce champ."""
    set_correlation_id("abc123")
    try:
        charge = _formater()
    finally:
        set_correlation_id(None)

    assert charge["correlation_id"] == "abc123"
    assert get_correlation_id() is None


@pytest.mark.parametrize(
    "cle",
    ["token", "session_token", "SESSION_SECRET", "authorization", "cookie", "jeton_liage"],
)
def test_nfr08_les_cles_sensibles_sont_masquees(cle: str) -> None:
    """Le masquage porte sur le **nom** de la clé, quelle que soit sa casse ou son préfixe."""
    charge = _formater(**{cle: "valeur-tres-secrete"})

    assert charge[cle] == "***"
    assert "valeur-tres-secrete" not in json.dumps(charge)


def test_nfr08_le_masquage_descend_dans_les_structures_imbriquees() -> None:
    """Même règle que le journal d'audit, qui est récursif : deux règles pour les mêmes
    secrets, c'en est une de trop."""
    charge = _formater(
        contexte={"membre": "M-1", "identifiants": {"api_key": "sk-123"}},
        tentatives=[{"authorization": "Bearer xyz"}],
    )

    assert charge["contexte"]["identifiants"]["api_key"] == "***"
    assert charge["tentatives"][0]["authorization"] == "***"
    assert "sk-123" not in json.dumps(charge)
    assert charge["contexte"]["membre"] == "M-1", "seul le sensible est masqué"


def test_nfr08_un_extra_non_serialisable_ne_fait_pas_echouer_le_log() -> None:
    """Un log ne doit jamais casser le traitement qu'il documente."""

    class Opaque:
        def __str__(self) -> str:
            return "objet-opaque"

    charge = _formater(objet=Opaque())

    assert charge["objet"] == "objet-opaque"


def test_nfr08_la_trace_reste_cote_serveur() -> None:
    """`ARCHITECTURE.md` §3.3 : la trace est journalisée, jamais renvoyée à l'appelant."""
    try:
        raise ValueError("panne interne")
    except ValueError:
        import sys

        enregistrement = logging.LogRecord(
            "eticdocs.essai", logging.ERROR, __file__, 1, "echec", (), sys.exc_info()
        )
        charge = json.loads(JsonFormatter().format(enregistrement))

    assert "panne interne" in charge["exception"]


def _ligne_acces(chemin: str, statut: int = 200) -> dict[str, Any]:
    """Formate une ligne d'accès **telle qu'uvicorn la produit** (message à arguments)."""
    enregistrement = logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=_FORMAT_ACCES_UVICORN,
        args=("203.0.113.7:51234", "GET", chemin, "1.1", statut),
        exc_info=None,
    )
    return json.loads(JsonFormatter().format(enregistrement))


def test_nfr05_le_log_d_acces_ne_publie_ni_code_ni_state_du_retour_sso() -> None:
    """Le chemin reste lisible, les paramètres restent nommés, leurs valeurs disparaissent."""
    ligne = _ligne_acces(_CHEMIN_CALLBACK_SSO, 302)

    serialisee = json.dumps(ligne)
    assert "code-sso-secret" not in serialisee
    assert "etat-sso-secret" not in serialisee
    assert ligne["message"] == (
        '203.0.113.7:51234 - "GET /api/v1/auth/callback?code=***&state=*** HTTP/1.1" 302'
    )


def test_nfr05_le_log_d_acces_ne_publie_pas_l_email_de_l_utilisateur_hubspot() -> None:
    """`userEmail` arrive encodé (`%40`) : c'est cette forme-là qu'il ne faut pas retrouver."""
    ligne = _ligne_acces(_CHEMIN_CARTE)

    serialisee = json.dumps(ligne)
    assert "prenom.nom" not in serialisee
    assert "%40etic-insa.com" not in serialisee
    assert "userEmail=***" in ligne["message"]
    assert "/api/v1/carte/etude?" in ligne["message"], "le chemin reste diagnosticable"


def test_nfr05_le_masquage_vaut_pour_la_trace_et_les_extra() -> None:
    """Une exception httpx cite l'URL appelée ; un `extra` peut en citer une aussi."""
    try:
        raise RuntimeError("échec pour https://annuaire.test/members?search=a.b%40etic-insa.com")
    except RuntimeError:
        import sys

        enregistrement = logging.LogRecord(
            "eticdocs.essai", logging.ERROR, __file__, 1, "echec", (), sys.exc_info()
        )
    enregistrement.url = "https://annuaire.test/members?search=c.d%40etic-insa.com&limit=10"
    charge = json.loads(JsonFormatter().format(enregistrement))

    serialisee = json.dumps(charge)
    assert "a.b%40" not in serialisee
    assert "c.d%40" not in serialisee
    assert charge["url"] == "https://annuaire.test/members?search=***&limit=***"


def test_nfr08_un_jeton_bearer_cite_en_texte_libre_est_masque() -> None:
    """Un en-tête `Authorization` recopié dans un message, une trace ou un `extra` textuel."""
    try:
        raise RuntimeError("refus avec Authorization: Bearer eyJhbGc.charge-trace_secret")
    except RuntimeError:
        import sys

        enregistrement = logging.LogRecord(
            "eticdocs.essai",
            logging.ERROR,
            __file__,
            1,
            "en-tete %s",
            ("bearer jeton+/=",),
            sys.exc_info(),
        )
    enregistrement.detail = "appel avec Bearer abc.def-ghi~1 refusé"
    charge = json.loads(JsonFormatter().format(enregistrement))

    serialisee = json.dumps(charge, ensure_ascii=False)
    for secret in ("charge-trace_secret", "jeton+/=", "abc.def-ghi~1"):
        assert secret not in serialisee
    assert charge["message"] == "en-tete Bearer ***"
    assert charge["detail"] == "appel avec Bearer *** refusé"


def test_nfr05_la_configuration_route_le_log_d_acces_d_uvicorn_vers_le_masquage(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Bout en bout : c'est `configure_logging` — appelée par `create_app()`, donc en local comme
    dans l'image — qui fait passer `uvicorn.access` par le formatter JSON. Sans elle, uvicorn
    garderait son propre handler texte et le masquage ne s'appliquerait pas."""
    racine = logging.getLogger()
    handlers, niveau = list(racine.handlers), racine.level
    niveaux_tiers = {nom: logging.getLogger(nom).level for nom in ("httpx", "httpcore")}
    acces = logging.getLogger("uvicorn.access")
    handlers_acces, propagation_acces = list(acces.handlers), acces.propagate
    # Ce qu'uvicorn installe avant d'appeler la fabrique : un handler texte sur son logger.
    acces.addHandler(logging.StreamHandler())
    acces.propagate = False
    try:
        configure_logging("INFO")
        acces.info(
            _FORMAT_ACCES_UVICORN, "203.0.113.7:51234", "GET", _CHEMIN_CALLBACK_SSO, "1.1", 302
        )
        acces.info(_FORMAT_ACCES_UVICORN, "203.0.113.7:51234", "GET", _CHEMIN_CARTE, "1.1", 200)
        logging.getLogger("httpx").info(
            "HTTP Request: %s %s", "GET", "https://annuaire.test/members?search=e.f%40etic-insa.com"
        )
    finally:
        racine.handlers[:] = handlers
        racine.setLevel(niveau)
        for nom, niveau_tiers in niveaux_tiers.items():
            logging.getLogger(nom).setLevel(niveau_tiers)
        acces.handlers[:] = handlers_acces
        acces.propagate = propagation_acces

    sortie = capsys.readouterr()
    lignes = [json.loads(ligne) for ligne in sortie.out.splitlines() if ligne.strip()]
    assert [ligne["logger"] for ligne in lignes] == ["uvicorn.access", "uvicorn.access"]
    tout = sortie.out + sortie.err
    for valeur in ("code-sso-secret", "etat-sso-secret", "prenom.nom", "e.f%40"):
        assert valeur not in tout
