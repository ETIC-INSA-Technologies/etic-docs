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

Les modules de ce paquet, leur rôle et les exigences qu'ils portent : `ARCHITECTURE.md` §1.
"""
