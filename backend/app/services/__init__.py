"""Logique métier d'ETIC Docs — invariants, transactions et audit (`ARCHITECTURE.md` §2.1).

C'est ici que vit **toute** la règle métier : `api/v1/*` ne fait que déclarer chemin,
permission, schémas et appel de service ; `models/*` ne fait que persister. Chaque service
est testable sans HTTP.

Séquence obligatoire de toute mutation sensible :
**(1) contrôle de permission → (2) travail en transaction → (3) `audit.enregistrer`.**
Les services ne committent jamais : ils `flush`, et `core/db.py::get_db` valide ou annule la
transaction au retour du handler, **avant l'envoi de la réponse** — une mutation annulée n'a
donc pas d'entrée d'audit orpheline, et un commit refusé ne sort jamais en succès.

Aucun service n'est un stub (`501`, `ARCHITECTURE.md` §1.1). Un point non livré porte, à
l'endroit exact où il s'applique, un marqueur `TODO(Lot <n> — <exigence>, §<section>)` — forme
vérifiée par `tests/test_stubs.py` : l'exigence est obligatoire pour un stub et pour le Lot 2 ;
le Lot 3, non spécifié (cahier §3.4), peut ne citer qu'une section. Le comportement par défaut
reste explicite plutôt qu'absent.

| Module | Exigences |
|---|---|
| `numero_etude` | MET-13, MET-14, MET-15 — voie **unique** du numéro d'étude |
| `roles_hubspot` | MET-03 — mapping **unique** rôle ↔ libellé HubSpot |
| `statuts_document` | DATA-03, INT-06 — machine à états |
| `audit` | NFR-04 — append-only, `flush` sans `commit` |
| `parametres` | ADM-04 — clés lues par le code validées à l'écriture |
| `export_json` | MET-12 |
| `tri` | tri des listes paginées, un mécanisme pour toutes |
| `documents` | ADM-01, ADM-02, DATA-03, MET-16 — statut choisi obligatoirement à l'import (§8.2) |
| `types_document` | ADM-03, MET-04, MET-05 — référentiel, template Drive vérifié, balises |
| `etudes` | lecture, filtres, intervenants, cohérence avec HubSpot (§5.1.1) |
| `creation_etude` | §5.1.1, §15.6 — création à l'unité, convention cadre d'un BC |
| `alignement_hubspot` | §5.1.1 — alignement et rattachement sur la transaction |
| `incoherences` | §5.1.1 — signalement et levée des écarts avec HubSpot |
| `redaction_incoherences` | §5.1.1 — comparaison et message d'une incohérence |
| `etudes_json` | ADM-05, MET-06 à MET-09, MET-17 — seul chemin d'écriture du JSON d'étude |
| `coherence_json` | MET-17, PHA-04 — référence HubSpot du JSON d'étude |
| `synchronisation_action` | MET-10 — resynchronisation avant toute action |
| `contexte_etude` | GEN-01, GEN-07 — contexte agrégé, sources indisponibles nommées |
| `resolution_balises` | GEN-02, ADM-03 — balise → valeur, service pur |
| `generation` | GEN-03 à GEN-08 — orchestration de la génération (paquet) |
| `analyse_phasage` | PHA-01 à PHA-07 — machine à états de l'analyse du phasage |
| `phasage_resultat` | PHA-04, PHA-06 — complément, blocs, écarts (module pur) |
| `etat_phasage` | HUB-07, ADM-06 — état du phasage servi à la carte et à l'admin |
| `frais` | §5.4.4, §15.8 — frais de gestion et éco-participation fixés depuis la carte |
| `acompte` | GEN-18 — montants de l'acompte et du solde d'une PC, CE ou BC (module pur) |
| `type_client` | GEN-14 — type de client retenu : enregistré, sinon déduit de l'entreprise (pur) |
| `noms_intervenants` | HUB-03, MET-18 — noms lus dans HubSpot à l'affichage, jamais stockés |
| `liaisons_compte` | AUTH-05 — orchestration du liage |
"""
