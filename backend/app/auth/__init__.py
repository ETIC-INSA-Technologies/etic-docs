"""Authentification et droits d'ETIC Docs (AUTH-01 à AUTH-09).

ETIC Docs est un **satellite** d'ETIC Members : il n'implémente ni login local, ni mot de
passe, ni RBAC local, et ne duplique jamais le domaine d'ETIC Members (membres, groupes,
permissions, mandats). Voir `docs/etic-members/AUTHENTICATION.md` — contrat normatif — et
`ARCHITECTURE.md` §5.

Modules :

- `sso` : la session de l'admin, confiée à la bibliothèque partagée `etic_auth` (SSO, session
  serveur, introspection, contrôle d'origine), réglée depuis les `Settings`.
- `deps` : `Principal`, la garde unique de l'admin `require_permission`, et celle de la carte.
- `hubspot_signature` : vérification de la signature v3 HubSpot et point d'extraction unique
  de l'identité HubSpot.
- `liaison` : résolution `hubspot_user_id ↔ membre` (rapprochement automatique, liage SSO).
- `liage_carte` : jeton de liage de la carte et liage en attente dans le cookie (AUTH-05).
- `depot_phasage`, `jeton_usage_unique` : lien de dépôt du phasage (AUTH-09) et la mécanique
  de jeton à usage unique qu'il partage avec le liage.

Aucun import n'est ré-exporté ici : chaque module est importé par son chemin complet, afin
qu'un import d'`app.auth` ne déclenche pas la chaîne des intégrations.
"""
