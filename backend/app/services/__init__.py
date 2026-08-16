"""Logique métier d'ETIC Docs — invariants, transactions et audit (`ARCHITECTURE.md` §2.1).

C'est ici que vit **toute** la règle métier : `api/v1/*` ne fait que déclarer chemin,
permission, schémas et appel de service ; `models/*` ne fait que persister. Chaque service
est testable sans HTTP.

Séquence obligatoire de toute mutation sensible :
**(1) contrôle de permission → (2) travail en transaction → (3) `audit.enregistrer`.**
Les services ne committent jamais : ils `flush`, et `core/db.py::get_db` valide ou annule la
transaction en fin de requête — une mutation annulée n'a donc pas d'entrée d'audit orpheline.

| Module | État | Exigences |
|---|---|---|
| `numero_etude` | **réel** | MET-13, MET-14, MET-15 — voie **unique** du numéro d'étude |
| `roles_hubspot` | **réel** | MET-03 — mapping **unique** rôle ↔ libellé HubSpot |
| `statuts_document` | **réel** | DATA-03, INT-06 — machine à états |
| `audit` | **réel** | NFR-04 — append-only, `flush` sans `commit` |
| `parametres` | **réel** | ADM-04 |
| `export_json` | **réel** | MET-12 |
| `documents` | **réel** sauf import | ADM-01, DATA-03 · import **stub** ADM-02 §15.3 |
| `etudes` | **réel** sauf création | lecture · création **stub** §15.6 |
| `etudes_json` | **réel** sauf resynchro | ADM-05, MET-06/07/08/10 · resynchro **stub** §15.5 |
| `liaisons_compte` | **réel** | AUTH-05 — orchestration du liage |
| `types_document` | **stub** | ADM-03 |
| `contexte_etude` | **stub** (types réels) | GEN-01 |
"""
