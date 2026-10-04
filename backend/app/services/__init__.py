"""Logique métier d'ETIC Docs — invariants, transactions et audit (`ARCHITECTURE.md` §2.1).

C'est ici que vit **toute** la règle métier : `api/v1/*` ne fait que déclarer chemin,
permission, schémas et appel de service ; `models/*` ne fait que persister. Chaque service
est testable sans HTTP.

Séquence obligatoire de toute mutation sensible :
**(1) contrôle de permission → (2) travail en transaction → (3) `audit.enregistrer`.**
Les services ne committent jamais : ils `flush`, et `core/db.py::get_db` valide ou annule la
transaction au retour du handler, **avant l'envoi de la réponse** — une mutation annulée n'a
donc pas d'entrée d'audit orpheline, et un commit refusé ne sort jamais en succès.

Aucun service n'est un stub (`501`, `ARCHITECTURE.md` §1.1). Les Lots 1 et 2 sont livrés ; les
points du Lot 3 portent un `TODO(Lot 3 — <exigence>, §<section>)` à l'endroit exact où ils
s'appliquent (l'exigence quand le cahier en nomme une, la section toujours), avec un
comportement par défaut explicite plutôt qu'une absence.

| Module | Exigences |
|---|---|
| `numero_etude` | MET-13, MET-14, MET-15 — voie **unique** du numéro d'étude |
| `roles_hubspot` | MET-03 — mapping **unique** rôle ↔ libellé HubSpot |
| `statuts_document` | DATA-03, INT-06 — machine à états |
| `audit` | NFR-04 — append-only, `flush` sans `commit` |
| `parametres` | ADM-04 — clés lues par le code validées à l'écriture |
| `export_json` | MET-12 |
| `tri` | tri des listes paginées, un mécanisme pour toutes |
| `documents` | ADM-01, ADM-02, DATA-03, MET-16 — explorateur, import (statut choisi), statuts |
| `types_document` | ADM-03 — référentiel, template Drive vérifié, balises |
| `etudes` | lecture, filtres, intervenants, cohérence avec HubSpot (§5.1.1) |
| `creation_etude` | §5.1.1, §15.6 — création à l'unité, convention cadre d'un BC |
| `alignement_hubspot` | §5.1.1 — alignement et rattachement sur la transaction |
| `incoherences` | §5.1.1 — signalement et levée des écarts avec HubSpot |
| `redaction_incoherences` | §5.1.1 — rédaction d'une incohérence pour l'affichage |
| `etudes_json` | ADM-05, MET-06 à MET-09, MET-17 — lecture, édition libre, resynchronisation |
| `coherence_json` | MET-17, PHA-04 — cohérence du JSON d'étude avec sa transaction |
| `synchronisation_action` | MET-10 — synchronisation avant toute action sur le JSON d'étude |
| `contexte_etude` | GEN-01 — contexte agrégé, sources indisponibles nommées |
| `resolution_balises` | GEN-02, ADM-03 — résolution d'une balise en valeur |
| `generation` | GEN-03 à GEN-08 — orchestration de la génération des documents |
| `analyse_phasage` | PHA-01 à PHA-07 — dépôt, états, cohérence et application du phasage |
| `phasage_resultat` | PHA-04, PHA-06 — rapprochement, blocs et écarts d'une extraction (pur) |
| `etat_phasage` | HUB-07, ADM-06 — état du phasage servi à la carte et à l'admin |
| `liaisons_compte` | AUTH-05 — orchestration du liage |
"""
