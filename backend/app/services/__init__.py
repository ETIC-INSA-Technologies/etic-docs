"""Logique métier d'ETIC Docs — invariants, transactions et audit (`ARCHITECTURE.md` §2.1).

C'est ici que vit **toute** la règle métier : `api/v1/*` ne fait que déclarer chemin,
permission, schémas et appel de service ; `models/*` ne fait que persister. Chaque service
est testable sans HTTP.

Séquence obligatoire de toute mutation sensible :
**(1) contrôle de permission → (2) travail en transaction → (3) `audit.enregistrer`.**
Les services ne committent jamais : ils `flush`, et `core/db.py::get_db` valide ou annule la
transaction au retour du handler, **avant l'envoi de la réponse** — une mutation annulée n'a
donc pas d'entrée d'audit orpheline, et un commit refusé ne sort jamais en succès.

Plus aucun service n'est un stub : aucune route ne répond `501`. Les points que le cahier
laisse ouverts (§15) portent un `TODO(Lot 1 — …)` à l'endroit exact où ils s'appliquent, avec
un comportement par défaut explicite plutôt qu'une absence.

| Module | État | Exigences |
|---|---|---|
| `numero_etude` | **réel** | MET-13, MET-14, MET-15 — voie **unique** du numéro d'étude |
| `roles_hubspot` | **réel** | MET-03 — mapping **unique** rôle ↔ libellé HubSpot |
| `statuts_document` | **réel** | DATA-03, INT-06 — machine à états |
| `audit` | **réel** | NFR-04 — append-only, `flush` sans `commit` |
| `parametres` | **réel** | ADM-04 — clés lues par le code validées à l'écriture |
| `export_json` | **réel** | MET-12 |
| `tri` | **réel** | tri des listes paginées, un mécanisme pour toutes |
| `documents` | **réel** | ADM-01, ADM-02, DATA-03 · statut à l'import paramétrable (TODO §15.3) |
| `types_document` | **réel** | ADM-03 — référentiel, template Drive vérifié, balises |
| `etudes` | **réel** | lecture, filtres, intervenants, cohérence avec HubSpot (§5.1.1) |
| `creation_etude` | **réel** | §5.1.1, §15.6 — création à l'unité, convention cadre d'un BC |
| `alignement_hubspot` | **réel** | §5.1.1 — alignement et rattachement sur la transaction |
| `incoherences` | **réel** | §5.1.1 — signalement et levée des écarts avec HubSpot |
| `etudes_json` | **réel** | ADM-05, MET-06 à MET-10 · TODO §15.5 (étape), §15.7 (resynchro auto) |
| `contexte_etude` | **réel** | GEN-01 — contexte agrégé, sources indisponibles nommées |
| `liaisons_compte` | **réel** | AUTH-05 — orchestration du liage |
"""
