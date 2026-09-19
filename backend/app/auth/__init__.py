"""Authentification et droits d'ETIC Docs (AUTH-01 à AUTH-07).

ETIC Docs est un **satellite** d'ETIC Members : il n'implémente ni login local, ni mot de
passe, ni RBAC local, et ne duplique jamais le domaine d'ETIC Members (membres, groupes,
permissions, mandats). Voir `docs/etic-members/AUTHENTICATION.md` — contrat normatif — et
`ARCHITECTURE.md` §5.

Modules :

- `etic_members` : client HTTP serveur-à-serveur du SSO ETIC Members (échange de code,
  introspection avec cache court, annuaire).
- `session` : helpers de la session du satellite (jeton côté serveur, `state` anti-CSRF).
- `hubspot_signature` : vérification de la signature v3 HubSpot et point d'extraction unique
  de l'identité HubSpot.
- `liaison` : résolution `hubspot_user_id ↔ membre` (rapprochement automatique, liage SSO).
- `deps` : `Principal` et la dépendance de garde unique `require_permission`.

Aucun import n'est ré-exporté ici : chaque module est importé par son chemin complet, afin
qu'un import d'`app.auth` ne déclenche pas la chaîne des intégrations.
"""
