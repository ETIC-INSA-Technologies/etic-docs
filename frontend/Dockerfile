# Image du front admin ETIC Docs — build Vite puis service statique par nginx.
# TLS et routage de domaine : reverse proxy existant du VPS (ARCHITECTURE.md §12).

# ---- Étape 1 : build ------------------------------------------------------
FROM node:24-alpine AS build

WORKDIR /app

# Couche de dépendances séparée : un changement de source ne réinstalle rien.
COPY package.json package-lock.json ./
# `npm ci` impose le lockfile — un build reproductible ne résout pas de versions.
RUN npm ci

COPY . .
# Les modules communs à la carte et à l'admin vivent dans la carte (ARCHITECTURE.md §9) : le
# contexte nommé `carte-commun` (`hubspot-card/src/app/cards/commun`, `additional_contexts` de
# docker-compose.yml) les pose où l'admin les importe, `../hubspot-card/…` depuis `/app`.
COPY --from=carte-commun . /hubspot-card/src/app/cards/commun/

# `npm run build` = `tsc -b && vite build` : un écart de types casse l'image,
# il ne part pas en production.
RUN npm run build

# ---- Étape 2 : service ----------------------------------------------------
# Correctifs Alpine publiés depuis la dernière reconstruction de l'image nginx (curl, brotli…) :
# sans eux, le scan Trivy du job 6 reste rouge tant que l'amont n'a pas republié. Étage à part,
# pour qu'un build local le rejoue seul (`--no-cache-filter systeme`, scripts/tester-images.sh).
FROM nginx:1.31-alpine AS systeme
RUN apk upgrade --no-cache

FROM systeme AS runtime

# Le contenu par défaut de nginx n'a rien à faire dans l'image finale.
RUN rm -rf /usr/share/nginx/html/* /etc/nginx/conf.d/default.conf

COPY nginx.conf /etc/nginx/conf.d/eticdocs.conf
COPY --from=build /app/dist /usr/share/nginx/html
COPY docker-entrypoint.sh /usr/local/bin/eticdocs-entrypoint.sh
RUN chmod +x /usr/local/bin/eticdocs-entrypoint.sh

# Port non privilégié : le conteneur n'a pas besoin de tourner en root.
EXPOSE 8080

# Seule déclaration de la sonde : `docker-compose.yml` n'en redéclare pas. Route `/healthz` de
# `nginx.conf` ; `wget` vient du busybox de l'image nginx alpine.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD wget --quiet --tries=1 --spider http://127.0.0.1:8080/healthz || exit 1

# Notre entrypoint écrit env.js puis DÉLÈGUE à celui de l'image officielle
# (qui gère templates, permissions et signaux) — on ne le court-circuite pas.
ENTRYPOINT ["/usr/local/bin/eticdocs-entrypoint.sh"]
CMD ["nginx", "-g", "daemon off;"]
