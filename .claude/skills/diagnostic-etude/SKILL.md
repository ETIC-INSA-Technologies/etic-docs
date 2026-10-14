---
name: diagnostic-etude
description: Diagnostiquer une étude ETIC Docs à partir de son numéro (4 chiffres, ou 5+ pour un BC) quand Lino signale une anomalie — « type de contrat incohérent », identifiant/numéro divergent, montant à zéro ou vide, titre sans identifiant, transaction supprimée ou fusionnée, identifiant en double, erreur ou bandeau d'incohérence dans la carte HubSpot ou l'admin. Confronte la transaction HubSpot (portail 8632125) aux règles du code.
---

# Diagnostic d'une étude

Lecture seule : **rien n'est écrit dans HubSpot ni dans le dépôt**. La base de prod est inaccessible : le côté « ETIC Docs » se lit dans la comparaison affichée (carte/admin) — demander la capture à Lino si elle manque. Le code fait foi : relire la fonction citée si un doute subsiste.

## 1. Charger les outils (un seul appel)

`ToolSearch` `select:mcp__claude_ai_HubSpot__search_crm_objects,mcp__claude_ai_HubSpot__get_crm_objects,mcp__claude_ai_HubSpot__search_properties` — `chatInsights` est obligatoire dans `search_crm_objects`. Identifiants : `get_crm_objects.objectIds` = liste d'**entiers** ; dans `associatedWith`, utiliser `objectIdValues` (entiers) — `objectIds` y est une liste de **chaînes**, dépréciée.

## 2. Lire la transaction

- Jeton = **les 4 premiers chiffres** (un BC `NNNNn` se cherche par `NNNN`). `search_crm_objects` DEAL, `filterGroups: [{"filters": [{"propertyName": "dealname", "operator": "CONTAINS_TOKEN", "value": "NNNN"}]}]` — même filtre que `HubSpotClient.chercher_transactions`. La réponse mêle la CC **et** ses BC : trier par `type_de_contrat`, puis `dealname.strip().startswith("NNNN")`.
- `properties` = `PROPRIETES_TRANSACTION` (`backend/app/integrations/hubspot.py`), telles quelles : `hs_object_id, dealname, type_de_contrat, dealstage, pipeline, amount, total_signe_sans_frais, frais_de_gestion, eco_participation, nombre_de_jeh, date_signature, date_de_fin, closedate, createdate, hs_lastmodifieddate`.
- Associations : `search_crm_objects` CONTACT (puis COMPANY) avec `filterGroups: [{"associatedWith": [{"objectType": "deals", "operator": "EQUAL", "objectIdValues": [<id>]}]}]`, `properties: ["firstname", "lastname"]`. **Le MCP ne rend pas les libellés d'association** : les lire sur la fiche (panneau Associations) ou dans l'audit de la dernière resynchronisation (`nb_contacts_associes`, `nb_intervenants`, `nb_clients` — l'audit ne compte ni signataires ni payeurs).
- `dealname` en repr (le JSON brut montre les doubles espaces, pas les insécables) :
  `python3 - <<'EOF'` / `print(repr("""<dealname>"""))` / `EOF`.

## 3. Rejouer les règles du code

Depuis `backend/` (le venv tourne hors base, sans configuration) :

```bash
.venv/bin/python - <<'EOF'
from app.services.numero_etude import deriver_identifiant
from app.services import coherence_json
p = {...}  # coller le dict `properties` de l'étape 2
try: print(deriver_identifiant(p.get("dealname"), p.get("type_de_contrat")))
except Exception as e: print(getattr(e, "code", type(e).__name__), e)
print(coherence_json.blocs_hubspot(p, [], payload={}, pourcentages_defauts={"montant_frais_gestion": 15.0, "montant_eco_participation": 3.0}))
EOF
```

Les pourcentages de frais par défaut de prod peuvent différer de 15 % et 3 %, et un frais fixé depuis la carte (`frais_saisis` du JSON d'étude) prime sur la transaction : ce calcul ne le voit pas.

| Règle (code d'erreur / nature) | Propriété | Fichier : fonction |
|---|---|---|
| 4 chiffres en tête, sinon `invalid_deal_name` (MET-14) ; seuls les espaces de tête/fin sont retirés | `dealname` | `numero_etude.py` : `deriver_identifiant` |
| BC ⇔ forme **stricte** `NNNN - BC n[ - libellé]` (un espace de chaque côté, `BC` majuscule, n sans zéro de tête) ; CE/CC dont le nom mentionne un BC ⇒ `contract_type_mismatch` | `dealname`, `type_de_contrat` | `numero_etude.py` : `_MOTIF_NOM_BC`, `_MOTIF_MENTION_BC` |
| Type vide/inconnu (≠ `CE`/`CC`/`BC`) ⇒ `invalid_contract_type`, jamais de repli CE | `type_de_contrat` | `numero_etude.py` : `lire_type_contrat` |
| Étude figée ≠ dérivation ⇒ `type_contradictoire` / `numero_divergent` ; la resync **refuse** et ne change jamais type ni numéro (MET-15) | idem | `numero_etude.py` : `constater_ecarts` ; `etudes_json.py` : `resynchroniser` |
| Bouton « Aligner » proposé seulement si pas de `raison` (HubSpot dérive un identifiant), identifiant cible libre, pas une CC qui encadre des BC | idem | `alignement_hubspot.py` : `proposer_correction`, `_exiger_faisable` |
| Transaction introuvable : `404` ⇒ supprimée ; `id` rendu ≠ `hubspot_deal_id` ⇒ fusionnée | `hs_object_id` | `etudes.py` : `constat_transaction_introuvable`, `verifier_transactions` |
| Identifiant déjà pris par l'étude d'une autre transaction ⇒ `identifiant_en_double` (« Rattacher » si l'ancienne ne le revendique plus) | `dealname` | `etudes.py` : `constat_doublon`, `transaction_revendique` |
| CC d'un BC : une seule transaction `CC` dérivant exactement `NNNN` ; sinon `introuvable` / `ambigue` / `type_incompatible` | `dealname`, `type_de_contrat` | `creation_etude.py` : `convention_cadre` |
| Bloc `transaction` : `amount = total_signe_sans_frais + frais_de_gestion + eco_participation` ; frais vides ⇒ repli Paramètres ; `"0"` n'est pas vide ; illisible ⇒ `None` | ces 4 | `coherence_json.py` : `PROPRIETES_MONTANTS`, `transaction_hubspot` |
| Bloc `dates` : vidé entièrement si fin < signature | `date_signature`, `date_de_fin` | `coherence_json.py` : `_dates` |
| `json_divergent` : bloc HubSpot corrigé dans l'admin ⇒ levé par une resync | montants, dates, contacts | `coherence_json.py` : `_champs_divergents` |
| `phasage_incoherent` (seulement s'il y a des phases) : JEH des phases = `nombre_de_jeh` ; `prix_total` vs `total_signe_sans_frais` à `max(1 €, 1 € × nb JEH)` près ; intervenant de phase associé | `nombre_de_jeh`, `total_signe_sans_frais` | `coherence_json.py` : `controles_phasage_en_echec` |
| Personnes (libellé **affiché** → rôle, comparé tel quel) : « Client.e » = **client** (nom interne `signataire`), « Signataire » = signataire (`signataire_decideur`), « Intervenant.e », « payeur » (destinataire des factures) ; tout autre libellé est ignoré | libellés d'association | `roles_hubspot.py` : `role_metier_connu` |
| Titre = nom sans le préfixe (`None` si rien ne suit) ; réécrit à la resync et à l'alignement | `dealname` | `numero_etude.py` : `IdentifiantEtude.titre` |

## 4. Conclure (format court)

- **Cause** : la règle en défaut, la valeur réelle (repr) et la valeur attendue.
- **Correction HubSpot** (Lino la fait) : nom, type ou propriété à corriger — **ou**, si HubSpot est juste et l'étude figée : bouton de la carte (« Aligner »/« Rattacher », `eticdocs.write`, backend déployé) — **ou** bug de code, avec fichier : fonction et test à écrire.
- Lien : `https://app.hubspot.com/contacts/8632125/record/0-3/<id>`.

## Pièges déjà rencontrés

- Double espace après le tiret (`NNNN -  BC n`) ou espace final : invisibles dans HubSpot, seul le repr les montre. La forme stricte est **une décision de Lino** : ne jamais relâcher une règle de validation sans lui demander.
- « 0 € » = `totaux.prix_total` (somme des phases), pas `amount` : normal tant qu'aucun phasage n'est appliqué. Une CC n'a pas d'`amount`.
- `frais_de_gestion` / `eco_participation` sont des **montants**, pas des taux. `date_de_signature_de_la_ce` est un ancien champ texte hétérogène, non lu : ne pas s'y fier.
- La recherche par numéro rend plusieurs transactions (CC + BC) : ne pas conclure sur la première.
- `associationTypes[].label` (API v4) est le libellé **affiché** (« Intervenant.e »), pas le nom interne : avant le 2026-10-14, `roles_hubspot` comparait les noms internes et ne reconnaissait aucun contact. Si l'audit montre encore `nb_contacts_associes` > 0 mais aucun rôle, comparer le libellé du portail, caractère par caractère, à la table de `roles_hubspot.py` (ou à la correspondance HubSpot réglée dans l'admin).
- Exemples génériques uniquement (« NNNN - Nom », « NNNN - BC n ») dans tout message ou test, jamais un nom de transaction réel.
