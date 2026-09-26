"""Clients des services externes — seul endroit du projet qui parle HTTP vers l'extérieur.

`ARCHITECTURE.md` §2.1 : `integrations/*` expose un module par service externe. Ce paquet ne
ré-exporte **volontairement rien** : importer `app.integrations.annuaire` ne doit pas tirer les
dépendances Google de `app.integrations.drive` (temps d'import, surface de dépendances).

| Module | Service | Exigences |
|---|---|---|
| `base` | socle HTTP commun (timeouts, retries, erreurs) | NFR-06, NFR-07, NFR-08 |
| `hubspot` | CRM HubSpot, lecture seule | INT-01, INT-02 |
| `drive` | Google Drive partagé « ETIC Docs » | INT-03, INT-04, INT-05 |
| `annuaire` | annuaire ETIC Members | AUTH-07 |
| `signature` | abstraction « fournisseur de signature » | INT-06 |
| `ia` | abstraction « fournisseur d'IA » (Claude, factice) | INT-08, INT-09 |
"""
