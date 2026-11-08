#!/usr/bin/env python3
"""Backend local de la carte HubSpot servie par `hs project dev` sur le compte de test.

    python scripts/carte_locale.py init    [--db CHEMIN]             # (ré)initialise la base
    python scripts/carte_locale.py servir  [--db CHEMIN] [--port N]  # lance l'API dessus
    python scripts/carte_locale.py relayer [--port N] [--amont H:P]  # relais signant
    python scripts/carte_locale.py mesures [--journal CHEMIN]        # chronométrage, par route

L'environnement est celui de la démo locale (`demo_locale.poser_environnement` : `APP_ENV=dev`,
`AUTH_MODE=mock`, SQLite, hôtes externes en `.test`), **sauf HubSpot** : `HUBSPOT_PORTAL_ID`,
`HUBSPOT_APP_SECRET` et `HUBSPOT_PRIVATE_APP_TOKEN` sont ceux de l'app du compte de test, lus
dans l'environnement du processus, et l'API HubSpot est la vraie.

**Pourquoi un relais.** En production, HubSpot ajoute `portalId`, `userId` et `userEmail` à
chaque `hubspot.fetch()` puis signe l'URL. Le serveur de `hs project dev` redirige la requête
vers l'URL de `local.json` sans y ajouter l'identité (et ne signe que si `CLIENT_SECRET` est
posé) : le relais ajoute l'identité de l'utilisateur local et signe comme HubSpot
(`tests.aides.signer_v3`, le signataire des tests, écrit d'après le contrat et non d'après le
code qui vérifie). La garde de la carte s'applique telle qu'en production (NFR-01) — à ceci près
que le portail est celui que le relais déclare, `HUBSPOT_PORTAL_ID` : son contrôle ne peut pas
échouer ici. ETIC Members n'est jamais appelé : liaison posée par `init`, droits du membre de
démo par les en-têtes `X-Mock-*` du proxy de la démo.

Procédure et secrets : `hubspot-card/README.md` § 4 ; orchestration : `scripts/carte-locale.sh`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from statistics import median
from urllib.parse import quote

from demo_locale import MEMBRE_DEMO, RACINE_BACKEND, creer_base, lancer_api, poser_environnement

sys.path.insert(0, str(RACINE_BACKEND.parent / "scripts"))
from demo_proxy_mock import ENTETES_MOCK, Preparation, servir

BASE_PAR_DEFAUT = Path(os.environ.get("TMPDIR", "/tmp")) / "etic-docs-carte" / "carte.db"
PORT_API_PAR_DEFAUT = 8021
PORT_RELAIS_PAR_DEFAUT = 8022

#: Ce qui vient du compte de test plutôt que de l'environnement de la suite de tests.
VARIABLES_HUBSPOT = ("HUBSPOT_PORTAL_ID", "HUBSPOT_APP_SECRET", "HUBSPOT_PRIVATE_APP_TOKEN")

#: Utilisateur HubSpot que le relais déclare, lié par `init` au membre de démo.
UTILISATEUR_LOCAL = "1"

#: Seules les routes de la carte sont signées par HubSpot.
PREFIXE_CARTE = "/api/v1/carte/"


def poser_environnement_carte(base: Path) -> None:
    """Environnement de la démo, HubSpot excepté — **avant** tout import de `app`."""
    hubspot = {cle: os.environ.get(cle, "").strip() for cle in VARIABLES_HUBSPOT}
    manquantes = [cle for cle, valeur in hubspot.items() if not valeur]
    if manquantes:
        raise SystemExit(
            f"Absentes de l'environnement : {', '.join(manquantes)} — elles viennent de "
            "`.env.carte-test.local` (hubspot-card/README.md § 4)."
        )
    # `poser_environnement` écrase HUBSPOT_* par les valeurs de la suite de tests : relues après.
    poser_environnement(base)
    # Seuil 0 : la carte journalise chaque appel avec le relevé du serveur (mesure de bout en
    # bout, `hubspot-card/README.md` § « Diagnostic — la carte est lente »).
    os.environ.update(
        hubspot | {"HUBSPOT_API_BASE": "https://api.hubapi.com", "CARTE_SEUIL_LENT_MS": "0"}
    )


def initialiser(base: Path) -> None:
    """Base vide (schéma, seed), plus la liaison de l'utilisateur local au membre de démo."""
    creer_base(base)
    from app.core.db import SessionLocal
    from app.models.liaison_compte import LiaisonCompte

    with SessionLocal() as db:
        db.add(
            LiaisonCompte(hubspot_user_id=UTILISATEUR_LOCAL, membre_id=MEMBRE_DEMO, methode="sso")
        )
        db.commit()


def preparateur(portail: str, secret: str) -> Preparation:
    """Le crochet du relais : identité que HubSpot ajouterait, puis signature comme lui."""
    from tests.aides import signer_v3

    identite = {
        "portalId": portail,
        "userId": UTILISATEUR_LOCAL,
        "userEmail": ENTETES_MOCK["X-Mock-Email"],
    }
    signes = {"x-hubspot-request-timestamp", "x-hubspot-signature-v3"}

    def preparer(
        methode: str, chemin: str, entetes: dict[str, str], corps: bytes | None
    ) -> tuple[str, dict[str, str]]:
        if not chemin.startswith(PREFIXE_CARTE):
            return chemin, entetes
        base, _, requete = chemin.partition("?")
        # Une identité déjà présente serait en double (`401`) : celle du relais la remplace.
        paires = [p for p in requete.split("&") if p and p.partition("=")[0] not in identite]
        paires += [f"{cle}={quote(valeur, safe='')}" for cle, valeur in identite.items()]
        chemin = f"{base}?{'&'.join(paires)}"
        # Le backend reconstruit l'URI depuis le `Host` reçu, que le proxy relaie tel quel, sauf
        # `X-Forwarded-*`, qu'il lit en premier : retirés plus bas. Sans `Host`, la signature
        # échoue côté backend (`401`) plutôt qu'ici.
        hote = next((v for cle, v in entetes.items() if cle.lower() == "host"), "")
        horodatage = str(int(time.time() * 1000))
        signature = signer_v3(
            methode=methode,
            uri=f"http://{hote}{chemin}",
            corps=corps or b"",
            horodatage=horodatage,
            secret=secret,
        )
        entetes = {
            cle: v
            for cle, v in entetes.items()
            if cle.lower() not in signes and not cle.lower().startswith("x-forwarded-")
        }
        entetes |= {"X-HubSpot-Request-Timestamp": horodatage, "X-HubSpot-Signature-v3": signature}
        return chemin, entetes

    return preparer


def resumer_mesures(journal: Path) -> str:
    """Les relevés `carte.chronometrage` du journal de l'API, par route : nombre d'appels, total
    médian et maximal, puis la médiane de chaque étape, en millisecondes."""
    par_route: dict[str, list[dict[str, float]]] = {}
    for ligne in journal.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entree = json.loads(ligne)
        except ValueError:
            continue
        if not isinstance(entree, dict) or entree.get("message") != "carte.chronometrage":
            continue
        brutes = entree.get("etapes_ms")
        # Une durée masquée par le formateur des logs (`***`) n'est pas une mesure.
        etapes = {
            nom: duree
            for nom, duree in (brutes.items() if isinstance(brutes, dict) else ())
            if isinstance(duree, int | float)
        }
        if "total" in etapes:
            par_route.setdefault(str(entree.get("route")), []).append(etapes)
    if not par_route:
        return f"Aucun relevé dans {journal} : ouvrir la carte dans une fiche du compte de test."
    lignes = [f"{'route':<34} {'appels':>6} {'médiane':>8} {'max':>8}  étapes (médiane)"]
    for route, releves in sorted(par_route.items()):
        totaux = [releve["total"] for releve in releves]
        noms = sorted({nom for releve in releves for nom in releve} - {"total"})
        etapes = ", ".join(
            f"{nom} {median(r[nom] for r in releves if nom in r):.0f}" for nom in noms
        )
        lignes.append(
            f"{route:<34} {len(releves):>6} {median(totaux):>8.0f} {max(totaux):>8.0f}  {etapes}"
        )
    return "\n".join(lignes)


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(prog="carte_locale", description=__doc__.splitlines()[0])
    sous = parseur.add_subparsers(dest="commande", required=True)
    mesures = sous.add_parser("mesures", help="Résume le chronométrage du journal de l'API.")
    mesures.add_argument("--journal", type=Path, default=BASE_PAR_DEFAUT.parent / "api.log")
    for nom, aide in (
        ("init", "Crée ou réinitialise la base, sans étude."),
        ("servir", "Lance l'API (uvicorn --factory) sur la base."),
        ("relayer", "Relaie vers l'API en ajoutant identité HubSpot, signature et X-Mock-*."),
    ):
        commande = sous.add_parser(nom, help=aide)
        if nom in ("init", "servir"):
            commande.add_argument("--db", type=Path, default=BASE_PAR_DEFAUT, help="SQLite.")
        if nom == "servir":
            commande.add_argument("--port", type=int, default=PORT_API_PAR_DEFAUT)
        if nom == "relayer":
            commande.add_argument("--port", type=int, default=PORT_RELAIS_PAR_DEFAUT)
            commande.add_argument("--amont", default=f"127.0.0.1:{PORT_API_PAR_DEFAUT}")
    arguments = parseur.parse_args(argv)
    if arguments.commande == "mesures":
        # Lecture du journal seule : ni secrets ni environnement de l'API.
        print(resumer_mesures(arguments.journal))
        return 0

    base: Path = getattr(arguments, "db", BASE_PAR_DEFAUT).expanduser().resolve()
    base.parent.mkdir(parents=True, exist_ok=True)
    poser_environnement_carte(base)

    if arguments.commande == "init":
        initialiser(base)
        print(f"Base de la carte locale : {base}")
        return 0
    if arguments.commande == "relayer":
        preparer = preparateur(os.environ["HUBSPOT_PORTAL_ID"], os.environ["HUBSPOT_APP_SECRET"])
        servir(arguments.port, arguments.amont, preparer)
        return 0
    return lancer_api(base, arguments.port)


if __name__ == "__main__":
    sys.exit(main())
