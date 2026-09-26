"""Abstraction « fournisseur d'IA » et ses implémentations (INT-08, INT-09).

L'analyse du phasage technique (§5.6) ne connaît que l'interface neutre de `base.py` :
`DemandeAnalyse` en entrée — le PDF, le schéma attendu, un contexte complémentaire éventuel,
un résultat précédent éventuel —, `ResultatAnalyse` en sortie — le résultat conforme au
schéma et la liste des manques. Le Lot 2 en livre deux implémentations : `claude.py` (API
Anthropic, SDK officiel) et `factice.py` (déterministe, sans réseau). La prise en charge
d'OpenAI relève du Lot 3 (§6.6) : elle s'écrira comme une troisième classe, sans toucher à
l'appelant.

| Module | Rôle |
|---|---|
| `base` | `FournisseurIA` (Protocol neutre), `DemandeAnalyse`, `ResultatAnalyse` |
| `prompt` | consignes données au modèle — c'est là que se joue l'anti-invention (PHA-02) |
| `claude` | implémentation Anthropic : clé et modèle réglés dans les paramètres (ADM-04) |
| `factice` | double des tests, réponses programmées, aucun appel réseau |

Ce paquet ne ré-exporte **volontairement rien** (même règle que `app/integrations`) : importer
l'abstraction ou le double ne doit pas tirer le SDK Anthropic.
"""
