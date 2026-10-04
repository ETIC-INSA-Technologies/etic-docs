#!/usr/bin/env python3
"""Proxy d'en-têtes de la démo locale d'ETIC Docs (`scripts/demo-locale.sh`).

En `AUTH_MODE=mock`, l'API lit l'identité dans des en-têtes `X-Mock-*`
(`backend/app/auth/deps.py`) que le navigateur n'envoie pas. Ce proxy s'intercale
entre Vite et l'API et les ajoute à chaque requête : un membre de démo porteur des
trois droits d'ETIC Docs (`eticdocs.manage`, `write`, `read`).

Usage : python scripts/demo_proxy_mock.py [--port 8012] [--amont 127.0.0.1:8011]

Réservé au poste de développement : l'API refuse `AUTH_MODE=mock` hors `APP_ENV=dev`.
"""

from __future__ import annotations

import argparse
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

#: En-têtes du mode mock — doivent rester ceux de `app/auth/deps.py`.
ENTETES_MOCK = {
    "X-Mock-Membre-Id": "membre-demo",
    "X-Mock-Email": "membre.demo@exemple.test",
    "X-Mock-Nom-Affichage": "Membre de démo",
    "X-Mock-Permissions": "eticdocs.manage,eticdocs.write,eticdocs.read",
    "X-Mock-Superadmin": "0",
}

#: En-têtes « hop-by-hop » ou recalculés : les réémettre tels quels casse la
#: réponse (Node/Vite répond 502 sur un Content-Length en double ou incohérent).
NON_TRANSMIS = {
    "connection",
    "keep-alive",
    "transfer-encoding",
    "content-length",
    "proxy-connection",
    "upgrade",
    "te",
    "trailer",
}


def fabriquer_gestionnaire(hote: str, port: int) -> type[BaseHTTPRequestHandler]:
    class Gestionnaire(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _relayer(self) -> None:
            longueur = int(self.headers.get("Content-Length") or 0)
            corps = self.rfile.read(longueur) if longueur else None
            entetes = {
                cle: valeur
                for cle, valeur in self.headers.items()
                if cle.lower() not in NON_TRANSMIS and not cle.lower().startswith("x-mock-")
            }
            entetes.update(ENTETES_MOCK)
            connexion = http.client.HTTPConnection(hote, port, timeout=120)
            try:
                connexion.putrequest(self.command, self.path, skip_accept_encoding=True)
                # Valeurs non ASCII (nom d'affichage) en latin-1 : Starlette relit
                # les en-têtes dans ce même encodage.
                for cle, valeur in entetes.items():
                    connexion.putheader(cle, valeur.encode("latin-1", "replace"))
                if corps is not None:
                    connexion.putheader("Content-Length", str(len(corps)))
                connexion.endheaders(corps)
                reponse = connexion.getresponse()
                contenu = reponse.read()
            except OSError as exc:
                message = f"API injoignable sur {hote}:{port} : {exc}".encode()
                self.send_response(502)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(message)))
                self.end_headers()
                self.wfile.write(message)
                return
            finally:
                connexion.close()

            self.send_response(reponse.status, reponse.reason)
            for cle, valeur in reponse.getheaders():
                if cle.lower() not in NON_TRANSMIS:
                    self.send_header(cle, valeur)
            self.send_header("Content-Length", str(len(contenu)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(contenu)

        # Noms imposés par `BaseHTTPRequestHandler`.
        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _relayer  # noqa: N815
        do_HEAD = do_OPTIONS = _relayer  # noqa: N815

    return Gestionnaire


def main() -> None:
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parseur.add_argument("--port", type=int, default=8012)
    parseur.add_argument("--amont", default="127.0.0.1:8011", help="hôte:port de l'API")
    arguments = parseur.parse_args()
    hote, _, port = arguments.amont.rpartition(":")
    serveur = ThreadingHTTPServer(
        ("127.0.0.1", arguments.port), fabriquer_gestionnaire(hote, int(port))
    )
    print(f"Proxy mock : 127.0.0.1:{arguments.port} -> {arguments.amont}", flush=True)
    serveur.serve_forever()


if __name__ == "__main__":
    main()
