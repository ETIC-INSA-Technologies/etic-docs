# ARCHITECTURE.md — Contrat d'implémentation ETIC Docs

> **Document vivant et contraignant.** Il fixe le **comment** : couches, conventions, noms de
> modules et signatures des seams partagés. Le **quoi** et le **pourquoi** sont dans
> `CAHIER_DES_CHARGES.md` (source de vérité fonctionnelle, numérotation `§X.Y` stable) ; le schéma
> de la base est dans `DATABASE.md` ; les contrats des services externes dans `INTEGRATIONS.md`.
>
> Ce document est le **contrat que tous les contributeurs — agents comme humains — respectent**.
> Un module, une convention ou une route décrits ici ne changent pas sans que ce document change
> dans le même commit (§13).

| Question | Source de vérité |
|---|---|
| Besoins, règles métier, critères d'acceptation | `CAHIER_DES_CHARGES.md` |
| Schéma de la base (colonnes, index, ERD) | `DATABASE.md` |
| Contrat exact de l'API | OpenAPI — `/docs` (hors production) |
| Intégrations externes (HubSpot, Drive, ETIC Members, Anthropic, LiveConsent, Slack) | `INTEGRATIONS.md` |
| Variables d'environnement | `.env.example` |
| Installation, développement | `README.md` |
| Déploiement, sauvegarde, restauration, configuration hors dépôt | `EXPLOITATION.md` |

Référence d'inspiration : `docs/etic-members/ARCHITECTURE_REFERENCE.md`. **Règle d'or** : reprendre
l'architecture, **ne jamais dupliquer le domaine d'ETIC Members** (membres, groupes, permissions,
mandats). Aucune `DATABASE_URL` vers ETIC Members, aucune table miroir : uniquement l'API externe.

---

## 1. Périmètre livré (Lots 1, 2, envoi en signature et canal Slack du Lot 3)

Le **socle** (Lot 1) et la **production documentaire** (Lot 2 : documents d'étude et intervenants,
génération composée comprise, analyse du phasage technique) sont livrés, ainsi que, du Lot 3
(cahier §3.4), l'**envoi en signature électronique** (cahier §6.4), le **canal Slack des
intervenants**, les **notifications Slack de la signature** (cahier §6.7) et le **journal des
erreurs** (cahier §8.7) ; trésorerie et
automatisations ne sont pas spécifiées. **Aucun
endpoint ne répond `501`**.

Ce qui **reste** n'est pas du code : les **recettes de bout en bout** (cahier §13.2, §13.4 et
§13.5) sur le portail HubSpot, le Drive, l'API Anthropic, LiveConsent et Slack réels. Ce qu'aucun test ne
peut constater est tenu dans `INTEGRATIONS.md` §7, ce qui reste à faire dans `README.md`
§ « État ». Les questions du cahier (§15) sont toutes tranchées et appliquées au code.

Chaque ligne donne le rôle du module, ses points d'entrée et les règles qu'une lecture rapide du
code ne révèle pas — surtout les règles d'unicité (« **la** seule fonction qui… ») : une seconde
implémentation de l'une d'elles est une régression. Les règles métier sont dans le cahier.

| Zone | État et règles |
|---|---|
| `core/*`, `models/*`, `alembic/*`, seed | **Réel** — l'application démarre, migre, seede |
| `auth/*` — SSO, introspection, garde de permission, signature HubSpot, liaison de compte | **Réel** — AUTH-01 à AUTH-06 (§5) |
| `integrations/*` — HubSpot, Drive/Docs/Slides, annuaire, signature, IA, Slack | **Réel** — clients avec timeouts et retries (§6). Les clients LiveConsent et Slack ne sont testés que sur l'API simulée : recette réelle à jouer (cahier §13.5 ; `INTEGRATIONS.md` §7) |
| `services/numero_etude.py` (MET-13/14) | **Réel + testé** — **la** fonction unique qui dérive le numéro d'étude (§13.1) ; la référence d'une convention cadre ou d'un BC se lit par `core/references.reference_etude` (§15.29) |
| `services/roles_hubspot.py` (MET-03) | **Réel + testé** — seul module du mapping des rôles HubSpot (§13.1) |
| `services/statuts_document.py` (DATA-03) | **Réel + testé** — deux voies de transition (`DATABASE.md` §6) : manuelle (`brouillon → envoye → signe`, sans retour) et signature électronique (`brouillon → envoye` à l'envoi, puis `signe` ou retour au `brouillon`). **Une seule écriture** de statut, `appliquer` (`UPDATE` conditionnel sur le statut lu ; `False` si rien n'a changé, l'appelant refuse), utilisée par l'admin et par `services/signature/`. Aucune transition proposée pendant un envoi ouvert (SIG-10). `signe_le` : date réelle du fournisseur en date de Paris, sinon la présomption du jour (§15.16) |
| `models/dossier_signature.py` — table `dossiers_signature` (`DATABASE.md` §4.20) | **Réel + testé** — un dossier ouvert au plus par document (index unique partiel) ; un dossier ouvert resté sans identifiant externe au-delà d'un délai est un **envoi interrompu**, que `services/signature/suivi.py` reprend |
| `services/audit.py` (NFR-04) | **Réel** — §10 |
| `schemas/etude_json/` (MET-06/07/11) | **Réel + testé** — validation, recalcul et versionnement du JSON d’étude (v7). Le recalcul vit dans un `model_validator` que rien ne contourne (§13.1). L'identifiant d'un livrable n'est jamais attribué par le schéma (c'est `etudes_json`). Bornes et contrôles de phase sont partagés avec les saisies refusées en amont. Un intervenant à 0 JEH ne s'écrit pas, quelle que soit l'écriture, sauf dans une répartition fausse, gardée telle quelle pour être signalée ; « juste » est **le** prédicat `repartition_juste`, partagé avec le refus d'une saisie |
| `services/parametres.py` (ADM-04), `services/export_json.py` (MET-12) | **Réel** — `REGLAGES` est le seul registre des clés que le code consomme (valeurs admises, refus, défaut) : validation à l'écriture, repli des accesseurs typés et `GET /parametres/reglages` en découlent ; la plage unique de l'acompte est `schemas/etude_json/v7.py::pourcentage_acompte_admis`. `valeurs(db, cles)` lit plusieurs clés en **une** requête, relue à chaque appel, sans cache — la préparation d'une génération l'emploie plutôt qu'un accès par clé |
| `core/natures.py` — registre des natures (MET-04 amendée, §15.19) | **Réel + testé** — **seul** endroit du code qui connaît une nature et ses propriétés (famille, cible, avenants, acompte, modification, signabilité…). `definition(nature)` est la seule lecture du registre (`None` pour un type libre). `cible()` est **la** règle de MET-16, appliquée par la seule propriété `TypeDocument.cible` : ailleurs, on teste `type.cible` |
| `core/references.py` — références et noms des documents (§15.29) | **Réel + testé** (`tests/test_nommage.py`) — module **pur** : référence `<étude>/<document>/<modification>` et bloc du nom de fichier de chaque document. `code_affiche` est le seul code affiché d'un type, servi tel quel par les schémas de sortie |
| `services/nommage.py` — numéro d'intervenant (§15.29) | **Réel + testé** — numéro d'un RM attribué sous verrou de l'étude, à la génération comme à l'import (`409 numero_intervenant_concurrent` si le numéro imprimé a été pris). `designation_document` est la seule construction de la désignation, partagée par la génération et l'aperçu |
| `services/types_document.py` — référentiel des types (ADM-03) | **Réel + testé** — CRUD et archivage ; un type de référence ne se supprime pas et garde sa famille ; un type libre ne prend pas un code de nature. Prédicats uniques : `template_pour` (template du type de contrat de l'étude, sinon celui du type — MET-04 amendée) et `est_proposable`, **le** prédicat « générable » (génération, avenants, sorties). Une balise d'intervenant, de livrable (MET-20) ou d'avenant ne se remplit que sur un document de cette cible : règle rejouée à chaque point d'entrée qui pourrait la violer. Le template est lu **une fois**, analysé et mis en cache par processus ; un template mal formé est refusé **avant toute copie** (`409 template_mal_forme`), l'écran de contrôle le montre sans refuser |
| `services/balises.py` — référentiel des balises (ADM-03, §15.15) | **Réel + testé** (`tests/test_balises.py`) — source vérifiée **à l'enregistrement** : catalogue, ou propriété présente sur le portail (HubSpot injoignable : acceptée sur la forme du nom et journalisée). Un changement de source qui violerait l'emploi par un type (hors famille, hors avenant, hors livrable) est refusé en `409`. La suppression retire la balise de ses types et les nomme dans l'audit. Aucune balise n'est semée |
| `services/import_balises.py` — balises de référence (ADM-03, §15.15) | **Réel + testé** (`tests/test_import_balises.py`) — importe `seeds/balises_reference.json` par `scripts/importer_balises.py [--simulation]` dans le conteneur `api`, **jamais** par une route ni par le seed (`EXPLOITATION.md` § « Importer les balises de référence »). Crée et rattache ce qui manque, **ne modifie, ne détache ni ne supprime jamais rien** ; un refus unitaire est rapporté sans arrêter l'import ; journal comme l'admin, sous l'acteur système. Reprend les étapes de `balises.creer` et le contrôle `types_document.refuser_inemployables`, sans les recopier |
| `services/resolution_balises.py` — résolution des balises (GEN-02, GEN-04) | **Réel + testé** — module **pur** (importé sans base ni client HubSpot, `tests/test_rendus_purete.py` ; ses constantes viennent de `core/constants.py`), **seul** à connaître la grammaire des sources (données préparées, propriétés du portail `hubspot.<provenance>.<nom>`, balises d'élément `<élément>.<champ>` que les exécuteurs de `rendus/` importent ; catalogue : cahier §5.7). Point d'entrée `resoudre`. Règles : seules les balises du template retenu sont exigées, et une clé que le type n'emploie pas est une donnée manquante ; **toute** valeur passe par `neutraliser_balises`, si bien qu'une valeur ne forme jamais une balise ; `livrables_numerotes` est la seule numérotation L<n> ; la liste `intervenants` n'imprime jamais le taux de rétribution (GEN-08) ; le module ne nomme aucun écran (l'endroit où corriger vient de `core/libelles`) ; la durée de l'étude est calculée (`rendus/echeancier`), jamais lue dans HubSpot |
| `services/acompte_client.py` — acompte et type de client de l'onglet Trésorerie (GEN-18, GEN-14) | **Réel + testé** — les choix des fenêtres de génération sans type de document : proposés par `generation/demandes.py` (`acompte_propose`, `type_client_propose`), écrits par les écritures journalisées de `etudes_json` dans la séquence des fenêtres (`generation/fenetre.ecrire_apres_resynchronisation` : MET-10, écriture, validation) ; l'association à une entreprise n'est lue que si aucun type n'est enregistré |
| `services/acompte.py` — acompte et solde (GEN-18) | **Réel + testé** — module **pur**, partagé par la demande `acompte` et les balises. **Seule** définition du prix sans frais (`prix_sans_frais`, que `frais.py` importe, MET-19) : le prix des phases facturées quand l'étude en a, à défaut le total signé (§15.39), pour que le tableau de budget et le total HT s'additionnent. L'acompte se compose des frais puis d'un nombre entier de JEH facturés, le plus petit montant qui atteint le pourcentage visé (§15.57) : calcul **exact**, en centimes entiers, par programmation dynamique sur un champ de bits des montants atteignables — jamais glouton, faux dès deux prix ; il rend le pourcentage réel et la composition, et rien pour un acompte actif sans JEH à retenir. Solde = reste ; TTC indicatif au taux de `core/constants` (aucun paramètre) ; les montants de l'étude partagent la même base |
| `services/type_client.py` — type de client (GEN-14) | **Réel + testé** — module **pur**, **la** règle partagée par la demande `type_client` et la donnée `etude.type_client` : le choix enregistré dans le JSON, sinon `entreprise` si une entreprise est associée à la transaction, `particulier` sinon |
| `services/contexte_etude.py` (GEN-01) | **Réel + testé** — sources externes indépendantes lues ensemble, état dégradé nommé. Les propriétés du portail que désignent les balises sont lues en lot sous leur **nom du portail** (sans la correspondance HubSpot) ; les contacts ETIC (GEN-19), par propriétaire HubSpot puis annuaire ; ni les unes ni les autres ne sont persistés ni journalisés (`DATABASE.md` §10). `agreger`, appelé par la seule génération, exige sa resynchronisation et son client HubSpot : le JSON est repris sans relire `etudes_json`, la transaction et ses associations sans les relire dans HubSpot |
| `services/etudes_json.py` — resynchronisation HubSpot (MET-09) | **Réel + testé** — écrit les blocs de provenance HubSpot (cahier §5.4) et **préserve tels quels** phases, livrables, objectifs, limites (PHA-06) et taux de rétribution (GEN-08). Attribue l'identifiant manquant d'un livrable et refuse un identifiant que ni le JSON persisté ni un document de l'étude ne portait (MET-20). Seconde voie d'écriture du phasage, la **correction à la génération** (GEN-17, `corriger`) : mêmes contrôles de cohérence que l'édition (MET-17) ; à plusieurs intervenants, une répartition qui en omet un est refusée avant d'écrire (`409 correction_incoherente`) ; des JEH donnés à un contact hors transaction sont enregistrés puis signalés |
| `services/documents.py` — import et gestion (ADM-02) | **Réel + testé** — statut **choisi obligatoirement** à l'import (§15.3) ; l'import suit MET-10 comme toute action : HubSpot injoignable ou étude incohérente ⇒ refus, rien n'est déposé. **Le** contrôle « ce contact est intervenant de l'étude » (`intervenant_de_l_etude`) et `verifier_livrable` (MET-20) sont partagés avec la génération. **Un document vivant par livrable et par type** (`refuser_livrable_deja_documente`, rejoué sous verrou de l'étude) vaut à l'import et au rattachement, pas à la génération — seule la régénération (GEN-06) donne un second PVFR à un livrable. `document_en_signature` fonde le refus `409 signature_en_cours`, opposé au changement de statut et à la génération de la même cible |
| `services/avenants.py` — avenants rattachés (§5.3, §15.14) | **Réel + testé** — liens entre types (table `types_document_avenants`, réglables depuis l'un ou l'autre type) ; `verifier_parent`, partagé par l'import et la génération (même étude, type lié, parent **signé** et non avenant) ; rangs par type d'avenant (§15.27) ; types proposés, qui portent aussi la suggestion de GEN-06 ; dernières modifications signées, lues par la génération (§15.27). **Rupture unique** (§15.29) : `refuser_seconde_rupture` rejoue la règle **sous verrou du document d'origine** au changement de statut et au référencement d'un import — deux brouillons de rupture peuvent coexister, un seul s'engage. La sorte « rupture » se lit sur le type (`DATABASE.md` §4.5) |
| `services/creation_etude.py` — création d'une étude (§5.1.1) | **Réel + testé** — CE, CC, BC ; convention cadre d'un BC retrouvée ou créée ; identifiant lu dans HubSpot, jamais fourni par le client |
| `services/suppression_etude.py` — suppression d'une étude (§5.1.1) | **Réel + testé** — cascade de la base (JSON, analyses, incohérences, jetons, dossiers de signature) ; références de documents après confirmation ; CC encadrant des BC refusée ; étude dont un document a un envoi en signature ouvert refusée (`409 signature_en_cours`) ; dossier Drive à la corbeille sur demande, après les refus et avant la base ; HubSpot non touché |
| `services/renommage_document.py` — renommage d'un document depuis l'admin (ADM-02) | **Réel + testé** — fichier Drive lu (absent, à la corbeille ou hors du Drive partagé : `409 document_absent_du_drive`, rien de renommé) puis renommé, PDF exporté renommé au mieux, puis base par `UPDATE` conditionnel sur le fichier et le nom lus (`409 document_modifie` sinon) ; un nom déjà en base est reporté sur un fichier renommé à la main |
| `services/suppression_document.py` — suppression d'un document non signé (DATA-04) | **Réel + testé** — refus d'une seule règle (`documents.refus_suppression`, qui sert aussi `supprimable` et, à l'admin, son motif `motif_non_supprimable`, affiché tel quel) — un document dont un numéro est en jeu (`documents.numero_en_jeu`) n'est supprimé que par l'admin, confirmé ; corbeille Drive du PDF puis du fichier, avant la base ; `DELETE` conditionnel sur l'état vérifié (`409 document_modifie` sinon) ; signalement d'un livrable orphelin levé |
| `services/incoherences.py`, `services/synchronisation_action.py` — incohérences étude ↔ transaction (§5.1.1, MET-10) | **Réel + testé** — détection, levée automatique, journalisation ; **aucune correction** dans ces modules (elles vivent dans `alignement_hubspot.py` et `montants_hubspot.py`, §7). Une incohérence ouverte refuse toute action, sauf ce que dit **une seule table**, `synchronisation_action.ACTIONS_TOLERANTES` (un contenu incohérent laisse ouvertes les fenêtres qui le réparent, pas la génération). La carte reçoit `actions_fermees` et ouvre ses fenêtres selon la même règle. Les contrôles du phasage ont une seule source, `coherence_json`, lue par l'analyse (PHA-04) comme par le contrôle du JSON (MET-17) |
| `integrations/ia/` — fournisseur d'IA (INT-08, INT-09) | **Réel + testé** — `claude.py` (SDK Anthropic, sortie structurée) et `factice.py`, le double sans réseau sur lequel tourne la suite |
| `services/lignes_hubspot.py` — lignes de la transaction, stockage des phases vendues (§15.41, MET-09, MET-19) | **Réel + testé** — module qui décide des lignes sans appeler HubSpot : bloc `lignes` du JSON (reflet des lignes lues), valeurs cibles d'une ligne de phase et de frais, plan de création, de modification et de suppression des lignes face à la transaction (une ligne que l'application n'a pas créée est remplacée), champs d'une phase repris de sa ligne à la resynchronisation. L'écriture elle-même passe par `montants_hubspot.py` ; une transaction sans aucune ligne n'est pas contrôlée. |
| `services/analyse_phasage.py` — machine à états de l'analyse (§5.6) | **Réel + testé** — dépôt (PHA-01 : PDF rangé dans le dossier Drive de l'étude sous un nom standardisé, à la place de l'analyse précédente et de son PDF, mis à la corbeille — une seule analyse par étude, §15.40 ; **sans** ligne `documents` ni type `PT` — le phasage n'est pas un document d'étude, §15.11 ; contexte de l'étude — un seul, commun, que le dépôt remplace, §15.47 — borné et contrôlé avant tout dépôt), sources (PHA-08 : nature obligatoire au dépôt, rangé sous `<identifiant> - <PC|CE|BC> (source) - <titre>.pdf` hors phasage ; ou un document de l'étude, PC, CE ou BC admis par sa nature, exporté en mémoire par le Drive sans fichier déposé ; seul un fichier déposé part à la corbeille au remplacement), tâche de fond (PHA-02/03, contexte joint, et la fiche de l'étude d'une nouvelle analyse — PHA-09 — ou la fiche de base de « compléter »), cohérence bloquante (PHA-04), sortie de l'attente (PHA-05), correction de l'aperçu avant confirmation (PHA-06, GEN-17 : un écart refuse en `409 correction_incoherente` sans rien enregistrer), application (PHA-06), traçabilité et durée (PHA-07, NFR-10). Une étude CC n'admet que sa CC (`natures_admises`) et suit, sur la même machine à états, le parcours réduit de `services/convention_cadre.py` : schéma, prompt système et fiche de l'étude propres, choisis une fois depuis la source (`sorte_analyse`, sur le seul prédicat `core/natures.est_convention_cadre`), résultat `prete` sans confrontation à HubSpot, correction de l'aperçu par `convention_cadre` (synthèse, type de client), application qui n'écrit que ses dates dans HubSpot (`montants_hubspot.cible_du_document`) ; correction et application partagent leur ossature avec celles d'un phasage, seuls les contrôles et la projection diffèrent. La tâche vit dans le processus (§12) |
| `services/convention_cadre.py` — analyse d'une convention cadre (§5.6) | **Réel + testé** — module sans état ni appel externe : fiche de l'étude transmise à l'IA (synthèse, type de client, telles que le JSON les porte), **date de signature** (dernière des dates des cartouches de signature, une seule suffit) et **date de fin** (signature plus la durée en mois calendaires) calculées par le backend (cahier §15.55), propriétés HubSpot qui en découlent, projection de l'application (description et objectifs du bloc `synthese`, type de client, rien d'autre ; absents du document, ceux de l'étude restent) et correction de l'aperçu |
| `services/phasage_resultat.py` — complément, écarts, corrections (PHA-04 à PHA-06) | **Réel + testé** — module **pur** qui décide ce qui est un écart. Complète ce qu'un phasage n'écrit pas : prix du JEH par défaut des paramètres (lu par `analyse_phasage.controler`, signalé par `prix_par_defaut` et corrigeable dans l'aperçu seulement), intervenants (tous les JEH à l'unique intervenant, sinon la répartition saisie). **Une seule** fonction contrôle la répartition, `repartition_a_revoir`, pour `completer` comme pour la correction de l'aperçu. Les écarts sont rédigés comme les incohérences, avec les issues qui lèvent l'attente. **Une seule fusion** des corrections pour les deux voies (aperçu d'analyse et génération), `appliquer_corrections`. `extraction_corrigee` admet l'ajout, le retrait et la réorganisation des phases de l'aperçu et refuse une correction qui **ajoute** un manque bloquant. Le backend **classe les manques** (PHA-10, `manques_bloquants`, calculés sur le résultat : aucune phase, phase sans JEH, non située, numérotée deux fois ; les autres facultatifs) et tire la fiche de l'étude du JSON (`fiche_etude`, PHA-09) |
| `services/differences_analyse.py` — ce qui change à l'application (PHA-09) | **Réel + testé** — module **pur** : différences par bloc entre le payload projeté et le JSON en vigueur (phases par numéro, livrables et éléments client par nom, acompte, type de client), propriétés HubSpot que l'application mettra à jour — montants du calcul unique, dates et durée de la garantie du document — contre les reflets du JSON, et avertissement d'un montant total imprimé qui diffère du montant écrit ; pour une convention cadre, la synthèse et le type de client seulement (`differences_convention_cadre`) ; valeurs rédigées, sans appel externe |
| `auth/depot_phasage.py` — lien de dépôt (AUTH-09) | **Réel + testé** — jeton à usage unique tranché par la base, rattaché à une étude et à un membre, porté par le **fragment** de l'URL (jamais journalisé) ; lu sans être consommé pour servir le contexte de l'étude à la page ; à cette lecture comme au dépôt, les droits du membre sont relus dans ETIC Members |
| `auth/jeton_usage_unique.py` — liens de liage et de dépôt | **Réel + testé** — aléa de 256 bits dont seule l'empreinte est en base, réclamation par `UPDATE` conditionnel, lecture sans réclamation aux mêmes conditions, purge à chaque écriture ; un jeton hors de la forme attendue est refusé sans lire la base et journalisé par sa forme seule, jamais sa valeur |
| `auth/sso.py` — session de l'admin par `etic_auth` (AUTH-01) | **Réel + testé** — bibliothèque partagée `etic-insa-auth`, réglée depuis les `Settings` sans variable propre ; anti-CSRF des écritures par cookie compris (`403`, `raison: origine_non_admise`), carte et page de dépôt exemptées. Session réelle vérifiée de bout en bout sur la démo (faux ETIC Members) ; jamais en production : premier consommateur serveur de la bibliothèque |
| `services/generation/` — génération des documents (§5.5, §5.7) | **Réel + testé**. Préparation (contrôles, template, contexte, résolution), fenêtres que le serveur décide (correction, acompte, type de client, synthèse d'une CC), écriture, pose des photos des membres (`photos.py`, GEN-19 : lien signé que Google lit, `replaceImage`), export PDF ; `__init__` réexporte ce qu'appellent les routes. Règles : **une** lecture de `etudes_json` par génération, après la resynchronisation (MET-10) ; la composition est rejouée **à blanc** dès l'aperçu, si bien que ce qu'elle refuserait est refusé **avant** la copie (les mêmes refus restent à l'écriture en garde-fou). `fenetre.enregistrer_fenetre` est **la** séquence unique des fenêtres qui écrivent le JSON : contrôles **avant** HubSpot et toute écriture, puis MET-10, écriture, `commit` et aperçu recalculé sans seconde resynchronisation. `preparation.conditions_meme_cible` est la cible de GEN-06, partagée par la régénération et le refus d'une cible en signature. Après la copie, tout échec est compensé (corbeille, NFR-06) ; une balise relevée et restée en clair est un refus ; un brouillon régénéré est remplacé par un `UPDATE` conditionnel sur son statut ; deux **premières** générations simultanées de la même cible : l'index unique partiel `uq_documents_brouillon_genere` (`DATABASE.md` §4.5) refuse la seconde (`409 brouillon_concurrent`), copie compensée |
| `services/retribution.py` — rétribution des intervenants (GEN-08) | **Réel + testé** — sur le modèle des frais : lecture et confirmation précédées de MET-10, taux inhabituel accepté et journalisé. Fraction ↔ pourcentage par `core/taux.py` seul, partagé avec le journal et les balises. La génération ne règle pas le taux : un taux absent est une donnée manquante (GEN-04) |
| `services/montants_hubspot.py` — montants et lignes écrits dans HubSpot (MET-19, PHA-06, HUB-11, §5.1.1, §15.39, §15.41) | **Réel + testé** — **seul** module, avec ceux qui l'appellent (`analyse_phasage.py` à l'application, `generation/correction.py`, `frais.py`, `alignement_hubspot.py`), à écrire dans HubSpot, par `HubSpotClient.modifier_transaction` (scope `crm.objects.deals.write`, montants) et, dans le même geste, les lignes de la transaction que lui prépare `lignes_hubspot.py` (`HubSpotClient.creer_ligne`, `modifier_lignes`, `supprimer_lignes`, scope `crm.objects.line_items.write`). Tient la **règle effective** des frais et sa provenance (`regles_effectives` : enregistrée dans le bloc `regles_frais`, sinon le montant que porte la transaction, sinon le pourcentage par défaut), le **calcul unique** des montants (`montants_cibles`, `proprietes_cibles`) et l'**écart unique** avec HubSpot (`ecart`), que l'écriture envoie et que rédigent le bouton d'alignement et l'aperçu du phasage (`annoncer`, calculé une fois par aperçu) — montants, dates et garantie y sont des propriétés de la cible, que lit une seule table (`PROPRIETES_ECRITES` : lecture, comparaison, texte écrit, rédaction) ; la transaction **projetée** (`transaction_projetee`) est celle contre laquelle l'application d'un phasage se contrôle. **Une seule écriture** pour les quatre gestes (`ecrire`, qui écrit la cible que l'appelant construit — `cible`, `cible_etude` : les montants et les lignes du modèle, avec les dates de signature et de fin et la durée de la garantie qu'une analyse de document écrit, PHA-09, défaites comme les montants ; `cible_du_document` : ces seules propriétés, sans montant ni ligne lue ou écrite, l'analyse d'une convention cadre —, la même cible que lit `annoncer`) : elle n'écrit que les lignes et les propriétés qui changent, journalise chacune des deux écritures **avant** le premier appel à HubSpot (`flush`), et **possède la transaction de la base du geste** — elle valide ce que le geste y a écrit avec l'audit une fois HubSpot écrit, l'annule sur un refus ou une validation en échec ; l'appelant valide la resynchronisation de MET-10 avant d'écrire, et ne valide ni n'annule rien d'autre —, supprime ensuite les lignes en trop (après la validation, `INTEGRATIONS.md` §1.6), puis resynchronise sur la transaction écrite, sans la relire ; rien ne change, rien n'est resynchronisé. Une remise en état défait l'écriture interrompue, pas à pas, en ordre inverse ; une création à l'effet incertain fait relire les lignes une fois. Les verrous du geste (analyse appliquée, ligne du JSON corrigée) sont tenus pendant les appels à HubSpot, bornés par leurs délais : c'est ce qui garde le geste exclusif. **Tout ou rien** : un refus de HubSpot est défait dans HubSpot, la base est annulée et le geste répond `502` en nommant la cause (§15.39) ; seule une panne de la resynchronisation qui suit laisse le geste réussi (`retard_admis` : l'application du phasage et la correction l'admettent, la première en avertissant ; la fixation des frais et l'alignement la lèvent) ; l'étude n'a aucune copie des montants, le bloc `transaction` du JSON étant leur reflet. La tolérance prix des phases / total signé, `coherence_json.tolerance_prix_total`, est l'arrondi au centime du prix du JEH (0,005 € par JEH facturé) |
| `services/rendus/` — génération composée (§5.7, GEN-09 à GEN-15) | **Docs et Slides branchés et testés** sur les services simulés ; comportements à constater sur un vrai Slides : `INTEGRATIONS.md` §7 n° 20. Analyse des templates (`marqueurs` ; syntaxe dans `docs/templates/GUIDE_MARQUEURS.md`), conditions, deux exécuteurs (Docs, Slides) et des planificateurs (tableau, grille, diapositive, échéancier, sommaire). Règles : **syntaxe anglaise seule** (§15.30) ; la grammaire des balises d'élément est **importée** de `resolution_balises`, jamais recopiée ; dans un document de cible intervenant ou livrable, les balises de cet élément désignent l'élément du document, et template et copie s'analysent avec la même cible. Les **directives de signature** (`{{#signature …}}`) ne sont ni un rendu ni une balise : elles restent dans la copie ; `roles_signature` est **le** relevé des signataires, leur absence un constat non bloquant. `conditions.decider_analyse` est **la** construction de la décision, partagée par les exécuteurs et la préparation ; une donnée absente lève une erreur, jamais « faux ». Une composition tient en **un** `batchUpdate` (NFR-10), identifiants des copies imposés. Les planificateurs sont **purs** — ni base, ni appel Google, ni syntaxe de template : « le template porte le style, le code la géométrie », longueurs en points ; un débordement est signalé, jamais tronqué. `echeancier.phase_finale` est la seule définition du livrable final et `duree_etude` (options exclues, §15.17) est partagée avec la balise `etude.duree_semaines` ; rien n'est écrit dans le JSON |
| `services/signature/` — signature électronique (SIG-01 à SIG-10) | **Réel + testé** (fournisseur factice, HubSpot et annuaire simulés). Envoi, annulation, relance ; le rappel et le balayage périodique (désactivable, §12) passent par **un chemin unique**, `suivi.appliquer_statut`, qui relit toujours le statut chez le prestataire. `sortie.envoyable` est **la** règle (nature signable, document généré). Les emplacements de signature sont les directives retrouvées dans le PDF exporté — origine de la page en bas à gauche, **hypothèse à confirmer** avec LiveConsent. Règles de l'envoi : MET-10 au titre de la génération ; le dossier est créé et validé **avant** l'appel au prestataire ; une issue **incertaine** (délai, réseau, `5xx`) fait chercher la demande par sa référence avant toute conclusion — recherche en échec : dossier laissé ouvert pour le balayage, `502` ; écriture locale en échec après l'envoi : demande annulée chez le prestataire. La contrepartie est le contact « Signataire », par `resolution_balises.contact_unique` (la règle « un et un seul » de la génération), ou l'intervenant du document. Un signataire au rôle inconnu est écarté du suivi avant toute persistance, jamais rattaché par son rang ; le suivi ne garde aucun e-mail (MET-18). Le rappel ne lève jamais ; une erreur sur le certificat de preuve est journalisée et tolérée ; un dossier d'un autre fournisseur que celui configuré se clôt localement |
| `services/canal_intervenants.py` — canal Slack des intervenants (HUB-14) | **Réel + testé** (espace Slack et HubSpot simulés). Une action de carte : MET-10 comme toute action (`ACTION_CANAL_SLACK`, sans exception) ; le canal que désigne `slack_intervenant_id` est **repris, jamais remplacé** (le bot le rejoint ; introuvable — supprimé ou privé — ou archivé : `409` qui dit quoi faire) ; sinon un canal public `intervenant<identifiant>` est créé — **création jamais rejouée**, nom pris ou issue incertaine : le canal public de ce nom est cherché et repris —, puis son identifiant écrit dans la transaction, seul stockage (`502` qui le dit si HubSpot refuse : le clic suivant retrouve le canal par son nom). Invités : chef de projet (e-mail du propriétaire HubSpot) et intervenants du bloc Personnes (e-mails de la fiche contact), retrouvés par `users.lookupByEmail`, puis par le même identifiant sur les domaines de l'espace (`team.info`) ; un introuvable ou un refus d'invitation est rendu par son nom, jamais bloquant ; personne n'est retiré. Ni nom, ni e-mail, ni identifiant Slack de personne conservé, journalisé ou audité (MET-18) |
| `services/notifications_slack.py` — notifications de la signature et alertes (INT-12, INT-13) | **Réel + testé** (Slack et HubSpot simulés). Notifications : appelé par `services/signature` une fois l'étape enregistrée — envoyé (ou envoi interrompu retrouvé), signé, refusé, expiré, échéance proche (balayage) ; jamais l'annulation. Alertes, dans le canal réglé `slack.canal_alertes` : refus d'accès (observateur de `integrations.base`), crédits de signature épuisés, dossier bloqué au balayage, notification refusée par Slack ; une même alerte au plus une fois par jour (mémoire du processus). Chaque message est une **tâche détachée**, qui lit dans sa propre session ce qu'il cite puis poste ; le bot rejoint un canal public au besoin. **Au mieux** : tout échec journalisé, message perdu, l'issue de la signature n'en dépend jamais (cahier §15.50, §15.51) |
| `services/journal_erreurs.py` — journal des erreurs (ADM-07) | **Réel + testé** sur SQLite par vidage synchrone de la file ; le fil d'écriture et l'`INSERT … ON CONFLICT` sur PostgreSQL ne se constatent qu'en déploiement. Handler de la racine (§3.4), étiquettes domaine et service, regroupement par empreinte, marquage « traitée », purge à 90 jours (`DATABASE.md` §4.21) |
| Front admin, carte HubSpot | **Réels** sur tous les parcours livrés — côté admin depuis la vue d'une étude (ADM-06) et la page de dépôt `/phasage/depot` (AUTH-09), côté carte par ses onglets. Frais, taux de rétribution, correction d'incohérence, correction du contenu et dossier Drive se font aussi depuis la fiche de l'étude (routes d'admin, §7). Tests vitest des deux ; la carte par l'exécuteur du SDK (`hubspot-card/README.md` § « Tests de la carte »). Le contrat de la carte est gardé par `tests/test_contrat_carte.py` : une route de carte servie doit être appelée, un champ servi doit être lu |

### 1.1 Convention de marquage

Tout point non livré porte un marqueur **grep-able** citant son exigence ou sa section. Un
marqueur réellement présent dans le code, à titre d'exemple — `grep -rn "TODO(Lot " backend/
frontend/ hubspot-card/` fait foi, pas cette page :

```tsx
// hubspot-card/src/app/cards/milieu/onglets/OngletTresorerie.tsx
// TODO(Lot 3 — §7.4) : formulaire de demande liée à la trésorerie, adossé aux devis HubSpot.
```

La forme est vérifiée par `backend/tests/test_stubs.py` : pour **tout** marqueur du front et de la
carte, et dans le backend pour tout module qui porte un stub. Un marqueur de **Lot 2** cite une
**exigence** (le lot est spécifié) ; un marqueur de Lot 3 peut ne citer qu'une section, le Lot 3
n'en ayant pas encore (cahier §3.4). Un marqueur dont le motif a disparu se retire : il mentirait
sur l'état.

Un endpoint stub répond `501` via `AppError("not_implemented", …)` — jamais `200` avec une donnée
inventée. Un stub ne ment pas sur son état, et il **cite l'exigence qu'il porte** : un stub sans
exigence identifiée est un écart, pas une décision. `backend/tests/test_stubs.py` dérive
l'inventaire des stubs du code (analyse AST des appels à `not_implemented`) et fait échouer la suite
si l'un d'eux échappe à cette règle.

---

## 2. Organisation du dépôt

```
etic-docs/
  CAHIER_DES_CHARGES.md      # source de vérité fonctionnelle
  DATABASE.md                # schéma + ERD, tenu à jour avec alembic/versions/
  ARCHITECTURE.md            # ce document — contrat d'implémentation
  INTEGRATIONS.md            # contrats des services externes
  README.md                  # présentation, installation, développement
  EXPLOITATION.md            # déploiement, sauvegarde et restauration, configuration hors dépôt
  CLAUDE.md                  # consignes de travail des sessions Claude Code
  .claude/                   # agent navigateur-hubspot, skills de projet, réglages (plugin methode)
  .env.example               # TOUTES les variables, commentées
  .gitignore
  docker-compose.yml
  .github/workflows/ci.yml
  docs/etic-members/         # contrats publiés par ETIC Members (recopiés, non modifiés)
  docs/etic-data/            # instance PostgreSQL mutualisée (recopiée, non modifiée)
  scripts/                   # outillage du poste — hors image, hors application
    installer-poste.sh       # premier poste : prérequis, uv, venv, node_modules (ONBOARDING.md)
    verifier.sh              # rejoue les jobs de la CI, avec cache par étape
    preparer-worktree.sh     # relie venv et node_modules d'un worktree au checkout principal
    tester-migration.sh      # cycle upgrade / downgrade / upgrade sur PostgreSQL (Docker)
    synchro-contrats-members.sh  # compare et recopie les contrats d'ETIC Members
    demo-locale.sh, faux_etic_members.py  # admin local avec données de démo (skill /demo-locale)
    demo_proxy_mock.py       # en-têtes de droits de la carte locale (carte_locale.py)
    carte-locale.sh          # backend local + hs project dev du compte de test (skill /voir-carte)
  backend/
    pyproject.toml           # deps + ruff + pytest
    Dockerfile
    docker-entrypoint.py     # migrations puis seed, au démarrage du conteneur
    alembic.ini
    alembic/
      env.py
      versions/              # schéma de départ 0026_…, puis migrations numérotées — le dossier fait foi
    scripts/                 # export_openapi.py (contrat du front), demo_locale.py,
                             # carte_locale.py (carte du compte de test, relais signant),
                             # importer_balises.py (balises de référence, à la demande)
    app/
      main.py                # create_app() : middlewares, handlers, routeurs
      core/                  # config, db, errors, logging, constants, natures
      models/                # SQLAlchemy 2 (Mapped/mapped_column)
      schemas/               # Pydantic v2 — contrat public
      auth/                  # SSO ETIC Members, gardes, signature HubSpot
      integrations/          # clients HTTP externes
      services/              # TOUTE la logique métier
      api/v1/                # routeurs minces
    tests/                   # pytest, SQLite en mémoire
    seeds/                   # seed idempotent ; balises_reference.json (liste versionnée)
  frontend/                  # React 19 + TS + Vite + Tailwind
  hubspot-card/              # projet développeur HubSpot (UI Extension)
```

### 2.1 Séparation par couches — non négociable

- `api/v1/*` — routeurs **minces** : chemin, permission, schéma d'entrée/sortie, appel de service,
  sérialisation. **Aucune règle métier, aucune requête SQL.**
- `services/*` — la logique, les invariants, les transactions, l'audit. Testable sans HTTP.
- `schemas/*` — validation et **contrat public** ; c'est de là que le front dérive ses types (§8).
- `integrations/*` — un module par service externe, seul endroit qui parle HTTP vers l'extérieur.
- `models/*` — persistance uniquement, aucune logique métier.

Séquence obligatoire de toute mutation sensible :
**(1) contrôle de permission → (2) travail en transaction → (3) `audit.enregistrer`**.

---

## 3. Backend — conventions transverses

### 3.1 Stack et versions

Python **3.12** (`backend/.python-version`, l'image `python:3.12-slim`), dépendances figées par
**uv** dans `backend/uv.lock` — CI, image et venv local installent ce lock.
FastAPI, Pydantic v2 + `pydantic-settings`, SQLAlchemy 2.x (`Mapped`/`mapped_column`), Alembic,
`psycopg` v3, `httpx`, `tenacity`, `etic-insa-auth` (session de l'admin, §5.1),
`google-api-python-client` + `google-auth`,
`python-multipart`, `pypdf`, `anthropic` (SDK officiel du fournisseur d'IA, INT-08 — il embarque son
propre client HTTP, `httpx2`, distinct du `httpx` des autres intégrations, §6).
Dev : `pytest`, `pytest-xdist`, `respx`, `ruff` (lint **et** format, ligne à **100**), `pip-audit`.

Nommage du code en **français** quand il porte du vocabulaire métier (`etude`, `numero`,
`resynchroniser`), en anglais pour le vocabulaire technique traversant (`get_db`, `require_permission`).
Les **codes d'erreur machine** sont en anglais ; les **messages utilisateurs** en français.

### 3.2 `core/config.py`

`Settings` (`pydantic-settings`, `.env`), lue par `get_settings()` (mis en cache).
`check_startup_configuration(settings)` lève une erreur si un secret requis est absent ou resté au
placeholder du dépôt ; `create_app` l'appelle **en premier**, avant de construire la session de
l'admin qui a besoin de ses secrets (`auth/sso.py`), donc avant que l'app serve la moindre
requête (NFR-02) : une API qui répond « healthy » avec des sessions forgeables est le pire mode de
panne. L'export OpenAPI (`scripts/export_openapi.py`) pose pour cela des secrets factices, et lui
seul.

Variables (toutes documentées dans `.env.example`) :

| Variable | Rôle |
|---|---|
| `APP_ENV` | `dev` \| `staging` \| `prod` — `/docs` désactivé si `prod` |
| `LOG_LEVEL` | niveau des logs structurés (NFR-08) |
| `DATABASE_URL` | base `eticdocs`, rôle **applicatif** `eticdocs_app` (`DATABASE.md` §9) |
| `DATABASE_URL_OWNER` | rôle **propriétaire** `eticdocs_owner`, réservé aux migrations Alembic (DDL) ; absente en exécution normale, `alembic/env.py` retombe alors sur `DATABASE_URL`. C'est cette séparation qui garantit **au niveau base** que l'application ne peut ni modifier ni supprimer une entrée d'audit (NFR-04) |
| `SESSION_SECRET` | signature du cookie de session de l'admin — son seul usage ; 32 caractères au moins, **exigé partout**, `dev` compris |
| `ENCRYPTION_KEY` | chiffrement au repos (jetons de session, clé API du fournisseur d'IA) : 32 octets en hexadécimal (`openssl rand -hex 32`), **exigée partout**, `dev` compris, **distincte** de `SESSION_SECRET` (démarrage refusé sinon). Aucune ancienne clé n'est lue : la changer ferme les sessions et impose de ressaisir la clé Claude |
| `ADMIN_BASE_URL` | base des liens profonds (HUB-05) et du `redirect_uri` du SSO |
| `CORS_ORIGINS` | origines autorisées du front admin (CSV) |
| `ETIC_MEMBERS_API`, `ETIC_MEMBERS_AUTHORIZE_URL` | API et URL d'autorisation d'ETIC Members ; HTTPS exigé hors `dev` |
| `ETIC_APP_CODE` | `eticdocs` |
| `ETIC_APP_SECRET` | secret d'application ETIC Members — **jamais** côté navigateur ; exigé partout, `dev` compris |
| `HUBSPOT_APP_SECRET` | secret client de l'app privée — vérification de signature v3 (AUTH-03) |
| `HUBSPOT_PRIVATE_APP_TOKEN` | jeton de l'app privée (lecture CRM, INT-01/INT-02 ; écriture des montants, `services/montants_hubspot.py`) |
| `HUBSPOT_API_BASE` | `https://api.hubapi.com` |
| `HUBSPOT_PORTAL_ID` | Hub ID du portail ETIC — seul portail dont la carte est acceptée (AUTH-03) ; exigé hors `dev` |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | JSON du compte de service (INT-05) |
| `GOOGLE_SHARED_DRIVE_ID` | identifiant du Drive partagé « ETIC Docs » |
| `GOOGLE_DRIVE_ROOT_FOLDER_ID` | dossier racine de l'arborescence dans ce Drive (INT-03) ; vide = racine du Drive partagé |
| `SIGNATURE_FOURNISSEUR` | `aucun` \| `factice` \| `liveconsent` (valeurs : `EXPLOITATION.md` §1) ; défaut `factice` en `dev`, `aucun` ailleurs ; `factice` refusé au démarrage hors `dev`. Lue par la seule fabrique `integrations.signature.fournisseur_signature` |
| `SIGNATURE_BALAYAGE_MINUTES` | période du balayage de secours des envois en signature ouverts ; `0` le désactive — la suite de tests le pose à `0` |
| `LIVECONSENT_API_BASE` | API LiveConsent — en HTTPS hors `dev` |
| `LIVECONSENT_USERNAME`, `LIVECONSENT_DEVELOPER_KEY`, `LIVECONSENT_SECRET_KEY` | identifiants LiveConsent (`EXPLOITATION.md` §1) ; exigés hors `dev` quand le fournisseur est `liveconsent` ; jamais journalisés |
| `SLACK_BOT_TOKEN` | jeton de bot (`xoxb-…`) de l'app Slack « ETIC Docs » (`EXPLOITATION.md` §1) ; vide : le canal Slack des intervenants n'est pas proposé (`409 slack_desactive`) et aucune notification de signature n'est postée ; une valeur d'exemple hors `dev`, ou un jeton qui n'est pas de bot, refusés au démarrage ; jamais journalisé. Lue par la seule fabrique `integrations.slack.client_slack` |
| `SLACK_USER_TOKEN` | jeton d'utilisateur (`xoxp-…`) du compte administrateur Slack qui a installé l'app (`EXPLOITATION.md` §1), qui invite au canal des intervenants (`INTEGRATIONS.md` §8.1) ; vide : le bot invite, et un compte invité de l'espace est refusé ; sans `SLACK_BOT_TOKEN`, une valeur d'exemple hors `dev`, ou un jeton qui n'est pas d'utilisateur, refusés au démarrage ; jamais journalisé. Lue par la seule fabrique `integrations.slack.client_invitations` |
| `EXTERNAL_TIMEOUT_SECONDS` | timeout par défaut des appels externes (NFR-07), lectures Google comprises |
| `EXTERNAL_MAX_RETRIES` | tentatives supplémentaires (NFR-07) |
| `GOOGLE_TIMEOUT_COPIE_SECONDS`, `GOOGLE_TIMEOUT_LOT_SECONDS`, `GOOGLE_TIMEOUT_EXPORT_SECONDS` | délais d'une copie de template, d'un lot Docs ou Slides et d'un export PDF — les trois appels lourds, **jamais rejoués** ; bornés sous 90 s |
| `AUTH_MODE` | `etic_members` (défaut) \| `mock` — **`mock` réservé aux tests et à la carte locale**, refusé hors `APP_ENV=dev` ; il ne fixe que les droits d'une requête de carte (en-têtes `X-Mock-*`), jamais la session de l'admin |

`AUTH_MODE=mock` ne désactive **jamais** la vérification de signature HubSpot en production
(NFR-01) : la garde de démarrage rejette `APP_ENV=prod` combiné à un mode de contournement.

### 3.3 `core/errors.py` — enveloppe unique

```json
{ "error": { "code": "forbidden", "message": "Permission insuffisante.",
             "details": { "required_permission": "eticdocs.manage" } } }
```

`AppError(code, message, http_status=400, details=None)` et ses fabriques `unauthenticated` (401),
`forbidden` (403), `not_found` (404), `conflict` (409), `invalid_request` (400), `not_implemented`
(501). `register_exception_handlers` installe quatre handlers (et `main.py` deux autres, pour
`IntegrationError` et `DebitDepasseError`) : `AppError`, `RequestValidationError` (erreurs Pydantic
**assainies** — on garde `loc`/`type`/`msg`, on **jette les valeurs saisies**), `HTTPException`, et
un filet `Exception` qui journalise la trace côté serveur et renvoie un `internal_error` nu.
**Jamais** de trace, de secret, de jeton ni d'interne SQL dans une réponse.

Codes HTTP : 400 malformé · 401 non authentifié · 403 permission · 404 introuvable · 405 méthode
non servie (`invalid_request`) · 409 conflit · 413 corps trop volumineux · 422 validation ·
429 débit dépassé (`rate_limited`) · 500 interne · 501 non implémenté · 502 service externe
indisponible.

Codes métier stables (anglais, machine) :

| Code | HTTP | Exigence |
|---|---|---|
| `unauthenticated`, `forbidden`, `not_found`, `conflict`, `validation_error`, `internal_error` | | socle |
| `not_implemented` | 501 | stub §1.1 |
| `invalid_deal_name` | 400 | MET-14 — le `dealname` ne permet pas de dériver l'identifiant |
| `study_number_mismatch` | 409 | MET-15 — écart entre identifiant dérivé et identifiant en base |
| `invalid_contract_type` | 400 | §5.1.1 — propriété `type_de_contrat` absente ou hors de CE/CC/BC |
| `contract_type_mismatch` | 409 | §5.1.1 — type de contrat contradictoire avec le nom, ou avec l'étude |
| `study_identifier_taken` | 409 | §5.1.1 — identifiant déjà attribué à l'étude d'une autre transaction |
| `study_already_exists` | 409 | §5.1.1 — la transaction a déjà son étude |
| `framework_agreement_unresolved` | 400 | §5.1.1 — convention cadre d'un BC introuvable ou ambiguë |
| `json_schema_invalid` | 422 | MET-07 |
| `invalid_status_transition` | 409 | DATA-03 |
| `account_link_required` | 401 | AUTH-05 — la carte doit proposer le liage SSO |
| `account_disabled` | 403 | AUTH-06 — le compte ETIC Members lié est désactivé |
| `account_alumni` | 403 | AUTH-06 — le compte lié est celui d'un ancien membre |
| `account_link_stale` | 409 | AUTH-06 — la liaison désigne un membre inconnu d'ETIC Members |
| `external_service_unavailable` | 502 | NFR-06 |
| `rate_limited` | 429 | limiteur de débit — `Retry-After` et `details.retry_after_seconds` |

**Limitation de débit** (`core/limitation_debit.py`, `LimitationDebitMiddleware`) : reprise du
limiteur d'ETIC Members — plafond par IP **et** plafond global par chemin, fenêtre glissante d'une
minute, IP lue dans `scope["client"]` (déjà réécrit par `uvicorn --proxy-headers` depuis le
`X-Forwarded-For` que Traefik écrase, §12), réponse `429 rate_limited`. Le middleware passe
**avant** toute authentification, et son `429` porte `X-Request-ID` et les en-têtes CORS. Plafonds :
`REGLES_DEBIT`. Les choix qui ne se lisent pas dans le code :

- **Décompte tout ou rien**, comme ETIC Members : une requête n'est décomptée que si elle passe
  tous ses plafonds. Refusée par son plafond d'IP, elle ne compte pas au global — sinon une seule
  source sature le global et rend `429` à tout le monde ; refusée par le global, elle n'use pas
  le quota de son IP.
- **Carte** (`/api/v1/carte/*`, un seul compteur pour toutes ses routes) : le middleware n'applique
  que le plafond par IP ; le global ne compte que les requêtes à signature valide, décomptées dans
  `get_principal_carte` juste après la vérification (`DebitDepasseError`, même réponse). La carte
  est limitée par IP et non par `hubspot_user_id`, qui n'est pas encore vérifié à ce stade ; l'IP
  vue est celle de la sortie de `hubspot.fetch`, partagée par tous les utilisateurs : le plafond
  par IP y est de fait un plafond de trafic de la carte, aligné sur celui qu'ETIC Members
  applique à `/authz/permissions`.
- **Photo d'un membre** (`/api/v1/photos/*`) : anonyme, lue par les serveurs de Google pendant une
  génération ; chaque appel relit l'annuaire, que le global protège.
- **Rappel de signature** (`/api/v1/signature/retour/*`) : seul un jeton **connu** compte au
  global ; un jeton inconnu tombe sous un plafond par IP d'échec, pour que des jetons au hasard ne
  privent pas les vrais rappels du global.
- **Dépôt de phasage** (`/api/v1/phasage/depot`), seule route anonyme qui reçoive un fichier : le
  plafond par IP borne une source (l'IP est celle du navigateur) ; le global, propre à la route et
  large, ne protège que le serveur — serré, quelques IP sans jeton suffiraient à bloquer tous les
  dépôts légitimes. Sa lecture préalable (`…/depot/contexte`) a les mêmes plafonds, ses compteurs.
- `/api/v1/auth/login` (anonyme, démarre un SSO), `/api/v1/auth/liage` (anonyme, réclame en base
  le jeton du lien de liage) et `/api/v1/incoherences/verifier` (relit dans HubSpot la transaction
  de chaque étude) ont leurs plafonds propres.

Compteurs en mémoire du processus (contrainte d'un seul worker, §12), purgés entre deux tests.

`schemas/common.py` fournit `Paginated[T] = { items, total, limit, offset }`, `OkResponse`, et le
modèle d'enveloppe d'erreur **déclaré dans l'OpenAPI** (`responses=` à l'inclusion des routeurs) —
le front branche sa logique sur `error.code`, donc un code renommé casse la compilation du front.

Toute liste paginée accepte `?tri=<clé>&sens=asc|desc`. Les clés sont un `Literal` du schéma de la
liste, miroir de la table `TRIS` de son service — un test garde les deux alignés — et
`services/tri.py` traduit la paire en `ORDER BY` (valeurs absentes en fin de liste, identifiant en
départage ; `NULLS LAST` posé seulement là où un `NULL` peut survenir, pour que PostgreSQL parcoure
l'index à rebours plutôt que de trier la table). `tri.paginer` sert toutes les listes : filtres
écrits une fois, total compté en sous-requête, jointures de tri et chargements ajoutés à la page
seule. Le front dérive de ces `Literal` ses colonnes triables. Études et documents acceptent aussi
`?recherche=` (jokers `%`/`_` neutralisés).

### 3.4 `core/logging.py` — observabilité (NFR-08)

Logs **structurés JSON**, niveau configurable. `correlation_id` porté par un `ContextVar`, posé par
`CorrelationIdMiddleware` depuis l'en-tête `X-Request-ID` ou un `uuid4`, réémis en réponse et
injecté dans chaque enregistrement de log **et** dans `evenements_audit.correlation_id`.
Les erreurs d'intégration portent le nom du service externe (`service="hubspot"`).
**Jamais** de jeton ni de secret journalisé.

Le formatter masque les `extra` à clé sensible **et les valeurs de toute query string** citée dans
une ligne (message, trace, `extra` textuel) : `?code=***&state=***`, ainsi que tout jeton
`Bearer` qui y serait recopié (`Bearer ***`, comme ETIC Members). C'est ce qui rend sûr le log
d'accès d'uvicorn, conservé faute de log de requête applicatif — il écrirait sinon le `code` et le
`state` du retour SSO et le `userEmail` de chaque appel de la carte (NFR-05). `configure_logging`
y fait passer `uvicorn.access` dans tous les modes de lancement, et ramène `httpx`/`httpcore` à
`WARNING` (leur ligne `INFO` cite l'URL de chaque appel sortant, dont la recherche d'annuaire par
e-mail). Tests : `tests/test_logging.py`.

**Journal des erreurs** (cahier ADM-07) : le `lifespan` pose sur la racine un second handler,
`services/journal_erreurs.py::JournalErreurs`, qui recopie dans la table `erreurs`
(`DATABASE.md` §4.21) tout enregistrement de niveau `WARNING` ou plus — aucun module n'a à s'y
inscrire : **journaliser suffit**. Une ligne `INFO` n'y entre que marquée `AU_JOURNAL_ERREURS`
(`core/logging.py`), en gravité `info` : un fait à relire qui n'est pas un incident. `emit` ne fait que mettre l'occurrence en file ; un fil dédié
l'écrit dans sa propre session et purge le journal. Message, `extra` et trace y passent par le même
masquage que la ligne JSON (`contexte_masque`, `trace_masquee`, qui formate la trace une fois
pour les deux). Ni ce que le journal écrit de lui-même ni ce qui se journalise dans son fil n'y
entre, ni une ligne dont l'`extra` porte `HORS_JOURNAL_ERREURS` (`core/logging.py`) : elle reste
dans les logs du conteneur — ainsi d'une incohérence détectée (`services/incoherences.py`), qui se
traite et se lève depuis sa page, ou d'un refus rendu à l'utilisateur dans le fonctionnement
normal (création d'étude, action ou resynchronisation sur une étude incohérente). Un taux de
rétribution inhabituel confirmé y entre, lui, comme avertissement (GEN-08). Les loggers de
bibliothèques de `LOGGERS_HORS_JOURNAL` n'y entrent pas davantage, tel celui des nouvelles
tentatives de `googleapiclient`. **Un incident, une ligne, inscrite par qui le traite** : les échecs
que journalisent les clients d'`integrations/` (tentatives, refus, échec final) en restent
exclus — un `404` attendu, un refus que l'appelant guérit ne sont pas des incidents. L'appelant
inscrit l'échec avec son contexte (service et code dans l'`extra`), ou le laisse remonter : le
`502` qui en sort y entre alors, avec le service, la cause en `code` et le `diagnostic` que
`traduire_en_app_error` reporte de l'`IntegrationError`. L'appelant qui inscrit l'incident puis
rend un `502` le marque `deja_journalisee` (`core/errors.py`). Seul un **refus d'accès**
définitif (jeton, droit) est inscrit là où il est signalé (`signaler_acces_refuse`, avec son
diagnostic) : un réglage à corriger, même quand l'appelant le tait ; il marque
l'`IntegrationError` (`journalisee`), que `traduire_en_app_error` reporte sur l'`AppError`, et
les handlers du `502` ne le réinscrivent pas — un appelant qui en fait un incident de son
propre point de vue (notification non envoyée) y ajoute sa ligne. Une exception non gérée, journalisée par
`FiletExceptionsMiddleware`, est marquée de même : le journal ignore toute ligne dont l'exception
porte `journalisee` (ici celle d'`uvicorn.error`, qui la reçoit relayée). Un démarrage qui échoue
est journalisé et écrit avant la fin du processus. Le **domaine** se déduit du nom du logger
(`DOMAINES_PAR_LOGGER`) : un module de `services/`, `integrations/` ou `auth/` qui journalise
doit y figurer, `tests/test_journal_erreurs.py` le contrôle. Le **service** se lit dans le
`service` de l'`extra` ou de l'exception : nommer le service dans un log d'échec d'intégration
reste la règle. Sur SQLite (tests, démo), le journal ne démarre pas.

### 3.5 `core/db.py`

`engine`, `SessionLocal`, `get_db()` (session par requête, commit en fin de requête, rollback sur
exception). Aucune session globale, aucun `Session` créé dans un routeur.

**Aucun accès base sur la boucle d'événements.** SQLAlchemy est synchrone : exécuté sur la boucle,
un aller-retour PostgreSQL bloque toutes les requêtes du worker (un seul worker uvicorn). Une route
qui n'attend rien est donc `def` — FastAPI l'exécute dans son threadpool, comme toutes les routes
d'ETIC Members. Une route qui attend HubSpot, Drive ou ETIC Members reste `async`, et chacune de
ses étapes base — construction de la réponse comprise, qui relit horodatages et relations —
passe par `run_in_threadpool` ; les services regroupent ce qui se suit en une étape synchrone,
pour limiter les allers-retours de thread. Un délai (`asyncio.timeout`) ne couvre que les appels
externes, jamais une étape base : une annulation laisserait la session de la requête à un thread
encore actif. Vérifié par `tests/test_auth_boucle_evenements.py`, qui relève le SQL émis depuis
le thread de la boucle.

### 3.6 `core/constants.py`

Valeurs partagées du domaine, alignées sur `DATABASE.md` §2 — **valeurs stockées en ASCII sans
accent** : permissions, statuts, familles, rôles métier, types d'acteur, provenances des balises.
Les permissions et leur implication fondent l'autorisation :

```python
PERMISSION_MANAGE = "eticdocs.manage"   # AUTH-02, AUTH-08 — seul droit qui ouvre l'admin
PERMISSION_WRITE  = "eticdocs.write"    # AUTH-02 — écritures de la carte
PERMISSION_READ   = "eticdocs.read"     # AUTH-02 — lectures de la carte
IMPLICATIONS_PERMISSIONS = {PERMISSION_MANAGE: {PERMISSION_WRITE, PERMISSION_READ},
                            PERMISSION_WRITE: {PERMISSION_READ}}  # droits cumulatifs
```

Le module est importable par le code pur (`resolution_balises`, `rendus/`) : une constante qu'il
lit est déclarée ici et réexportée, au besoin, par `integrations/hubspot.py` ou
`services/parametres.py`. Le défaut d'un paramètre n'y figure pas : il n'est écrit qu'au registre
`REGLAGES` (`services/parametres.py`), et le code pur reçoit en argument, sans valeur par défaut,
la valeur réglée que la génération a lue.

Leurs **libellés** d'affichage (« Envoyé », « Transaction renommée »…) vivent en un seul endroit,
`core/libelles.py`, et l'API les sert à côté des codes (champs `*_libelle`, et
`details.service_libelle` d'un `502`). Ni l'admin ni la carte ne traduisent un code pour
l'afficher ; seules les options des listes déroulantes de l'admin en gardent une copie,
confrontée mot pour mot au backend par `tests/test_libelles.py`.

Les **valeurs** (montants, nombres, dates) s'écrivent toutes par `core/typographie.py`, une forme
par usage : à l'écran, un montant rond perd ses centimes, comme dans l'admin ; un document généré
les garde toujours. Un nombre reçu d'un payload ou de HubSpot se lit par `core/nombres.py`.

---

## 4. Modèle de données

`DATABASE.md` fait foi. Contraintes d'implémentation :

- **PK** : `mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True,
  autoincrement=True)` dans les modèles ; les migrations déclarent explicitement
  `sa.Identity(always=True)` (conforme à `DATABASE.md` §2). `parametres` a une clé naturelle `cle`.
- **Types portables** (`models/base.py`) — c'est ce qui permet de faire tourner toute la suite de
  tests sur **SQLite en mémoire**, sans conteneur : `JSONBType` (JSON, JSONB sous PostgreSQL),
  `TimestampMixin` (`updated_at` posé par `onupdate=now()` et jamais par un service), `Base`
  déclarant la **convention de nommage** `pk_/uq_/fk_/ck_/ix_` (`DATABASE.md` §2) et
  `eager_defaults` — les valeurs calculées par la base reviennent par `RETURNING`, sans `SELECT`
  après le `flush`.
- **Index Postgres-only** — GIN `jsonb_path_ops` et index d'expression sur `payload` : déclarés
  **uniquement dans la migration Alembic**, jamais dans les métadonnées SQLAlchemy, sans quoi
  `create_all()` casse sur SQLite. Les noms d'index de `DATABASE.md` §5 font foi ; là où la
  convention automatique ne les produit pas (`ix_evenements_audit_cible`), l'index est **nommé
  explicitement**.
- **Listes contrôlées** : `CHECK` + validation Pydantic, jamais d'`ENUM` PostgreSQL.
- **Aucune colonne de contenu binaire** (INT-04) — les fichiers vivent sur le Drive.
- Un modèle par fichier, tous ré-exportés par `models/__init__.py` (Alembic autogenerate en dépend).

Migrations : **une seule tête**, numérotation lisible au-dessus du schéma de départ
`0026_schema_de_depart.py` (`DATABASE.md` §8), `downgrade` implémenté, `DATABASE.md` mis à jour
**dans le même commit**. Le seed (`seeds/seed.py`), *create-only*, pose les dix-sept
**types de référence** de `core/natures.py` avec leurs liens d'avenant de départ (`DATABASE.md`
§7) — un redéploiement n'écrase jamais ce qu'un administrateur a modifié, et recrée un type de référence
manquant. Les types libres (factures…) s'administrent.

---

## 5. Authentification et droits

### 5.1 Admin web — SSO ETIC Members (AUTH-01, AUTH-02, AUTH-08)

Contrat : `docs/etic-members/AUTHENTICATION.md` ; ce qu'ETIC Docs en fait (`state`, PKCE,
`redirect_uri`, introspection, rafraîchissement, traduction des erreurs amont, limites de débit) :
`INTEGRATIONS.md` §2.2. **Rien n'en est dupliqué ni deviné.** Ce qui suit est la conception
propre à ETIC Docs.

**La session de l'admin est celle de la bibliothèque partagée des applications ETIC**,
`etic-insa-auth` (module `etic_auth`, dépôt `etic-packages`), en version exacte dans
`backend/pyproject.toml`. ETIC Docs n'en réimplémente rien : flux SSO (`state`, PKCE S256, `suivant`
restreint à un chemin relatif), session serveur, introspection à chaque requête et son cache,
coalescence, verrou et budget du rafraîchissement, révocation, contrôle d'origine des écritures et
routes `/api/v1/auth/login`, `/callback`, `/me`, `/preferences`, `/logout` sont les siens ; son
comportement observable est décrit dans `INTEGRATIONS.md` §2.2. Le jeton d'accès n'est jamais
décodé : identité et droits viennent des réponses JSON d'ETIC Members.

Ce qu'ETIC Docs règle (`auth/sso.py`, `construire_auth`, appelé par `create_app` après
`check_startup_configuration`) :

- **Aucune variable propre** : `ConfigSSO` est construit depuis les `Settings` (§3.2) —
  `ADMIN_BASE_URL` comme adresse de l'application (`redirect_uri` =
  `{ADMIN_BASE_URL}/api/v1/auth/callback`), `SESSION_SECRET` pour signer le cookie,
  `ENCRYPTION_KEY` pour chiffrer les jetons, `EXTERNAL_TIMEOUT_SECONDS` et
  `EXTERNAL_MAX_RETRIES` pour le transport, `CORS_ORIGINS` comme origines admises, l'identifiant
  de corrélation en `X-Request-ID`. L'instance vit dans `app.state.auth` (`auth_de(request)`).
- **Cookie** : `__Host-etic_session` en HTTPS (`Secure`, `Path=/`, sans `Domain` : un autre
  sous-domaine d'etic-insa.com ne peut ni le poser ni l'écraser), `eticdocs_session` sans HTTPS
  (poste de développement, démo) — le nom par défaut sans HTTPS serait partagé par toutes les
  applications ETIC lancées sur `127.0.0.1`. `httponly`, `SameSite=Lax`, **signé, pas chiffré** :
  il ne porte que l'état transitoire du SSO, le liage en attente (§5.2) et une **clé opaque**.
- **Session serveur**, table `sessions_admin` (`DATABASE.md` §4.10), tenue par
  `StockageSQLAlchemy` dans sa propre transaction par écriture : jetons **chiffrés au repos**
  (AES-256-GCM, clé dérivée d'`ENCRYPTION_KEY` par HKDF sous le contexte de la bibliothèque, liée
  à la ligne), empreinte de la clé du cookie, échéances. Le contexte HKDF diffère de celui des
  secrets d'intégration (`DATABASE.md` §4.8) : la même clé d'infrastructure ne chiffre jamais deux
  choses avec la même clé dérivée. `ENCRYPTION_KEY` est **dédiée** au chiffrement,
  `SESSION_SECRET` ne fait que signer : chacun tourne sans casser l'autre. Clé neuve à chaque
  connexion ; durée absolue de 12 h, **jamais prolongée**.
- **Droits** : `implications=IMPLICATIONS_PERMISSIONS` (`manage ⇒ write ⇒ read`) ; statut : seul
  `active` passe, et dès le retour du SSO — un `alumni` ou un `disabled` n'obtient pas de session et
  revient sur `/login?erreur=account_alumni` (ou `account_disabled`).
- **Contrôle d'origine** (anti-CSRF entre sous-domaines same-site) : une méthode non sûre qui
  porte le cookie exige `Sec-Fetch-Site: same-origin` ou un `Origin` admis, sinon `403`
  (`raison: origine_non_admise`) ; la carte (`/api/v1/carte`) et la page de dépôt
  (`/api/v1/phasage/depot`) en sont exemptées (`CHEMINS_SANS_COOKIE`).
- **Échec du SSO** : la bibliothèque renvoie vers la page de connexion de l'admin,
  `/login?erreur=<code>`, avec le seul code machine.
- **Verrous et caches en mémoire du processus** (verrou de rafraîchissement, caches
  d'introspection et de droits) : ils ne valent que pour un **worker unique** (§12).
- **Deux clients HTTP vers ETIC Members** : celui de la bibliothèque (SSO, introspection, droits de
  la carte, préférences), fermé au `lifespan` par `auth.fermer()` ; celui de `integrations/base.py`
  pour l'annuaire et l'inscription du liage (§6).

Liage depuis la carte (AUTH-05) : la confirmation qui écrit la liaison locale (§5.2) inscrit aussi
l'identifiant HubSpot sur la fiche du membre, avec **son** jeton d'accès, obtenu par
`AuthEtic.au_nom_du_membre` (`INTEGRATIONS.md` §2.4). Au mieux : un refus amont est journalisé et
ne défait pas le liage local.

Les seams de l'autorisation (`auth/deps.py`) :

```python
@dataclass(frozen=True)
class Principal:
    membre_id: str
    email: str | None
    permissions: frozenset[str]
    is_superadmin: bool
    origine: Literal["admin", "carte"]
    hubspot_user_id: str | None = None

    def a_permission(self, code: str) -> bool: ...

async def get_principal(request: Request) -> Principal: ...  # session admin, par etic_auth
def require_permission(code: str) -> Callable[..., Awaitable[Principal]]: ...  # sur get_principal
Gestion = Annotated[Principal, Depends(require_permission(PERMISSION_MANAGE))]
```

`require_permission` est la **dépendance de garde unique** des routes de l'admin : aucune route
protégée « à la main » dans un handler — les routeurs de l'admin importent l'alias `Gestion`.
`get_principal` traduit le principal d'`etic_auth` en `Principal` d'ETIC Docs (`origine="admin"`),
que partagent la carte, le dépôt et les services. La carte a sa propre garde,
`get_principal_carte` (§5.2). Les gardes restent `async` (elles attendent ETIC Members) et passent
tout accès base par `run_in_threadpool` (§3.5). Le `403` porte `details.required_permission`. Les
permissions d'un superadministrateur arrivent déjà développées — le joker `*` n'apparaît jamais.
Les trois droits sont **cumulatifs** (`manage ⇒ write ⇒ read`) : la bibliothèque développe la
liste de la session, `Principal.permissions_effectives` applique `IMPLICATIONS_PERMISSIONS` à celle
de la carte, et c'est cette liste développée que `a_permission` consulte et que `/auth/me` et la
carte reçoivent. Prévoir
`permissions: []` : tout membre actif peut se connecter, l'identité ne confère aucun droit.
**Le serveur fait autorité, toujours** ; les gardes côté interface sont cosmétiques.

**L'admin est réservée à `manage` (AUTH-08).** Toutes les routes de données de l'admin (§7) sont
gardées par `require_permission(PERMISSION_MANAGE)`, consultations comprises ; seules les routes
`/auth/*` restent ouvertes à toute session, pour que l'interface affiche son profil à un membre sans
`manage`. `eticdocs.read` et `eticdocs.write` ne servent que la carte (§5.2). Le test structurel
`test_auth08_aucune_route_admin_sans_garde_manage` parcourt l'arbre de dépendances de l'application
et échoue si une route de l'admin échappe à cette garde.

### 5.2 Carte HubSpot — requêtes signées (AUTH-03 à AUTH-06)

Signature v3 : `auth/hubspot_signature.py::verifier_signature_v3`,
`base64(HMAC-SHA256(secret, méthode + URI + corps + horodatage))` comparée en temps constant,
horodatage hors tolérance rejeté ; contrat dans `INTEGRATIONS.md` §1.3 (invariant §13.1 : vérifiée
**avant** tout traitement métier, `401` sinon).

`get_principal_carte` (`auth/deps.py`) : (1) vérifie la signature ; (2) refuse un paramètre
d'identité en double (`401`, `raison="identite_hubspot_ambigue"`), vérifie que le `portalId` signé
est `HUBSPOT_PORTAL_ID` (sinon `401`, `raison="portail_inattendu"`) et résout le `hubspot_user_id` ;
(3) cherche la `liaison_compte` ; (4) à défaut, tente le **rapprochement automatique par
`hubspot_id`** (AUTH-04) via l'annuaire et persiste la liaison ; (5) à défaut, lève
`account_link_required` (401) — la carte propose alors le liage SSO (AUTH-05). Les droits appliqués
sont ceux du compte ETIC Members lié (AUTH-06) : les lectures exigent `eticdocs.read`, toutes les
écritures `eticdocs.write`. La carte reçoit la liste développée pour masquer ses actions d'écriture
sans `write` et le lien « Ouvrir l'admin » sans `manage` (HUB-05). Chaque liage est journalisé
(`compte.liage`) ; une requête attribuée par une liaison connue n'écrit rien.

> **Identité et droits sont deux choses distinctes (AUTH-06).** L'identité vient de la signature
> HubSpot et de la liaison de compte ; les droits, de la route des droits d'ETIC Members lue avec
> les seuls identifiants d'application, en cache mémoire court par membre (qui borne le délai de
> révocation comme l'introspection côté admin) ; une panne sort en `502`, **jamais** en droits
> vides. Contrat et raisons : `INTEGRATIONS.md` §2.3.

> **Décision — statut du membre lié** (`AuthEtic.verifier_statut`, la même règle que la session
> de l'admin, §5.1). Un membre `disabled` ou `alumni` peut être lié (le rapprochement cherche tous
> statuts confondus, `INTEGRATIONS.md` §2.3) ; c'est à sa première requête que son statut est vu.
> Seul `active` passe : `disabled` → `account_disabled` (403) ; `alumni` → `account_alumni` (403) —
> le contrat laisse le choix, ETIC Docs **refuse** : un ancien membre n'a pas vocation à agir sur
> les études d'ETIC, et le code est distinct parce que le message l'est ; tout autre statut →
> refus, un statut inconnu ne vaut pas « actif ». Une liaison qui désigne un membre supprimé d'ETIC
> Members donne `account_link_stale` (409) : la bibliothèque lève `MembreInconnu` (un `502` par
> défaut), `resoudre_droits_carte` le traduit — une incohérence entre les deux systèmes, qu'un
> administrateur tranche, pas une panne.

> **Décision — l'e-mail n'est jamais un critère de liaison silencieuse (AUTH-04).** Seul le
> `hubspot_id`, inscrit sur la fiche ETIC Members au terme d'un liage SSO, lie sans interaction ;
> l'annuaire n'est pas interrogé par e-mail. Raisons et conséquences : `INTEGRATIONS.md` §2.4.

> **Identité HubSpot** — tranché dans `INTEGRATIONS.md` §1.4 : elle est lue dans la query string
> signée, jamais dans un en-tête ou le corps (une valeur que l'extension choisit n'est pas une
> identité), par un point d'extraction unique,
> `auth/hubspot_signature.py::extraire_identite_hubspot`, sans repli permissif. `userId` n'étant
> unique qu'au sein d'un portail, le `portalId` signé est comparé à `HUBSPOT_PORTAL_ID` avant toute
> lecture de l'identité : l'app installée sur un second portail ne peut pas hériter des liaisons du
> portail d'ETIC.

> **Décision — anti-rejeu des actions de la carte (NFR-09).** Une requête signée reste valable
> pendant la tolérance de la signature, donc rejouable ; générer un document, déposer ou appliquer
> un phasage, confirmer une rétribution ne convergent pas, et tenir une liste de routes
> « convergentes » est exactement ce qu'on oublie. La règle : **toute route d'écriture de la
> carte** passe par `get_principal_carte_action`, qui consigne l'empreinte de la signature dans
> `empreintes_requetes_carte` (`DATABASE.md` §4.12) — après vérification de la signature, avant tout
> traitement métier. C'est la contrainte d'unicité qui tranche, jamais une lecture suivie d'une
> écriture : la même requête présentée deux fois reçoit `401` au second passage, quel que soit le
> worker. Les lectures gardent `get_principal_carte` et n'écrivent rien. La rétention vaut **deux**
> tolérances (`RETENTION_EMPREINTE_SECONDES`) : la signature est vérifiée avant la garde,
> l'empreinte consignée après — avec une seule tolérance, une requête rejouée en bord de fenêtre
> trouvait l'empreinte d'origine déjà purgée. Purge à l'écriture suivante, sans tâche planifiée.
> **Exception : le rejeu du proxy HubSpot après une panne.** `hubspot.fetch()` représente la même
> requête signée après une réponse 5xx ; refusée en `401` « déjà prise en compte », elle ferait
> lire à l'utilisateur qu'une action en échec a abouti. La réponse ≥ 500 d'une action consignée est
> donc retenue cinq minutes en mémoire (`auth/reponses_carte.py` — un seul processus,
> `backend/Dockerfile`) et rendue telle quelle au rejeu, qui ne déclenche toujours rien ; une
> réponse 2xx ou 4xx n'est pas retenue, son rejeu reste refusé. Retirer l'empreinte sur un 5xx
> laisserait HubSpot retraiter l'action : une panne survenue après un effet (document copié,
> HubSpot écrit) le doublerait.
> Un contrôle structurel vérifie qu'aucune écriture de la carte n'y échappe
> (`tests/test_auth_carte_signature.py`).

> **Mécanisme du liage — un jeton à usage unique, jamais un cookie (AUTH-05).** L'identité HubSpot
> n'existe que sur une requête signée, relayée par les serveurs de HubSpot et donc **sans cookie** ;
> le membre ETIC Members n'existe que dans la session ouverte par le SSO, dans le navigateur. Aucune
> requête ne porte les deux. Le pont est un jeton à usage unique et court, émis par la garde de la
> carte quand une requête signée arrive sans liaison et joint à son refus `account_link_required`
> (`details.url_liage`) — donc sur une requête dont la signature a déjà fixé l'identité HubSpot,
> enregistrée dans une ligne `jetons_liage` (`DATABASE.md` §4.11 ; `auth/liage_carte.py`, orchestré
> par `services/liaisons_compte.py`) :
>
> 1. `GET /auth/liage?jeton=…` vérifie le jeton et **réclame** sa ligne par un `UPDATE`
>    conditionnel : usage unique garanti par la base. Le cookie ne reçoit que la référence de la
>    ligne, puis le navigateur part se connecter
>    (`/auth/login?suivant=/api/v1/auth/liage/confirmation`) — la connexion d'`etic_auth`, sans
>    point d'extension ni paramètre propre au liage ;
> 2. au retour du SSO, `GET /auth/liage/confirmation` affiche une **page de confirmation**
>    (l'utilisateur est dans un onglet ouvert depuis HubSpot) — e-mail et identifiant HubSpot relus
>    dans la ligne, compte ETIC Members de la session, « Lier » et « Annuler ». Rien n'est encore
>    écrit ;
> 3. `POST /auth/liage/confirmer` (jeton anti-CSRF de la page, CSP propre) supprime la ligne, écrit
>    la liaison et l'inscrit chez ETIC Members ; `POST /auth/liage/annuler` supprime la ligne sans
>    rien lier.
>
> Un échec du SSO dans cet onglet atterrit, comme toute connexion, sur `/login?erreur=<code>` de
> l'admin ; sans session, ou passé l'échéance du liage, la page de confirmation refuse ensuite et
> abandonne le liage, ligne comprise. La déconnexion vide le cookie, liage en attente compris,
> sans supprimer la ligne : elle part à son échéance (10 min), purgée à la première écriture
> suivante.
>
> La confirmation n'est pas décorative : le jeton est un porteur, et sans elle un lien transmis
> par un tiers liait son compte HubSpot au compte ETIC Members de celui qui l'ouvrait. L'e-mail
> HubSpot ne voyage ni dans l'URL ni dans le cookie, et disparaît avec la ligne.

> **Décision — le liage s'ouvre dans un onglet, jamais dans une iframe (AUTH-05).** Le SSO
> ETIC Members n'est pas embarquable : `frame-ancestors 'none'`, Google refuse d'être framé, et la
> session ETIC Members vit en `localStorage`, partitionné dans une iframe tierce — trois obstacles
> structurels. La carte ouvre donc `/api/v1/auth/liage` dans un onglet (`Link` externe), **jamais
> par `openIframeModal`**. L'onglet ne rend pas la main à l'extension : c'est l'utilisateur qui
> signale son retour, et le backend réinterrogé qui fait foi.

> **Décision — la page de dépôt s'ouvre dans une fenêtre HubSpot (AUTH-09).** Aucun des trois
> obstacles ne la concerne : ni SSO ni session, son jeton voyage dans le fragment de l'URL. La carte
> l'ouvre par `openIframeModal`, dont la fermeture fait relire l'état de l'analyse. C'est la seule
> page de l'admin qu'nginx laisse afficher en iframe, et sous `https://app.hubspot.com` seulement
> (`frontend/nginx.conf`) ; la carte la déclare dans `permittedUrls.iframe`.

> **Décision — l'écart de numéro est constaté à la lecture, jamais corrigé (MET-15).** Le nom de
> la transaction n'est pas stocké : `GET /carte/contexte` le relit dans HubSpot et compare le numéro
> qu'il désigne à celui de l'étude. Le contrôle est **non levant** : HubSpot indisponible ou nom non
> conforme ⇒ `ecart_numero` reste `null`, l'incident est journalisé, la carte reste lisible
> (NFR-06). « Je ne sais pas » se dit en n'affichant rien, jamais en affirmant « aucun écart ».
> Aucune renumérotation automatique : elle casserait les dossiers Drive et les documents rattachés.

Ce qui **n'est jamais** fait : login local, mot de passe, RBAC local, table miroir des membres,
stockage des permissions en base, secret d'application côté navigateur, CORS sur `/api/ext/v1`.

---

## 6. Intégrations externes

`integrations/base.py` est le **seul** endroit qui construit un client HTTP (§13.1). `client_http`
pose toujours un timeout (NFR-07) et un contexte TLS construit une fois par processus (le
chargement du magasin de certificats coûte, et httpx le repaierait à chaque client).
`appeler_json` applique la politique commune de rejeu et de traduction des pannes
(`INTEGRATIONS.md` §0 : jamais de rejeu sur un 4xx métier, `IntegrationError` rendue `502` au
bord). `rejouable=False` marque un appel **non idempotent**, une seule tentative : la création
d'une ligne HubSpot, qu'un rejeu doublerait
(`INTEGRATIONS.md` §1.6) ; les écritures de LiveConsent, dont l'envoi en signature
(`INTEGRATIONS.md` §4) ; la création d'un canal Slack et un message Slack (`INTEGRATIONS.md` §8).
Un refus d'accès définitif (`401`, `403`) est remis aux observateurs (`observer_acces_refuse`,
`signaler_acces_refuse`) par le client qui le constate — `appeler_json` par défaut,
`signaler_refus=False` pour l'appel fait au nom d'un membre (`PATCH /me`, son jeton) et pour
les clients qui signalent eux-mêmes le refus, précisé : LiveConsent (un `401` qui survit au
renouvellement du jeton, un `403` d'adresse IP) et l'annuaire (`_preciser`) ; Drive
(hors quota), Claude et Slack hors d'`appeler_json`. Depuis un thread d'AnyIO (route
synchrone), l'alerte est créée sur la boucle (`anyio.from_thread`). Les alertes
s'y abonnent depuis `services/` (cahier INT-13) : `integrations` ne dépend pas des services.

**Motif d'un refus** (cahier NFR-06) : une cause n'est jamais déduite du seul statut HTTP, ni d'un
mot-clé cherché dans le texte du service. Tout refus porte `IntegrationError.motif`, le message
d'erreur que le service écrit, lu dans son format documenté (`INTEGRATIONS.md` §0), tel quel, sur
une ligne, tronqué à 500 caractères, query strings et jetons `Bearer` masqués. Son code précis et
la référence de la requête, s'il les donne, l'accompagnent (`IntegrationError.precisions_service` :
`code_service`, `reference_service`). Un client qui précise l'erreur la recopie
(`IntegrationError.preciser`). Le motif part dans les logs (`motif_amont` et les précisions, portés
par `contexte_journal`), donc au journal des erreurs, et dans les détails de l'erreur exposée
(`traduire_en_app_error` : `statut_service`, `motif_service`, `code_service`,
`reference_service`) ; sans message de l'appelant, un `4xx` y est dit refus, pas panne. Une cause
précise n'est écrite que sur un **code machine documenté** du service ou si une relecture la
constate.

| Module | Rôle | Exigences |
|---|---|---|
| `integrations/hubspot.py` | `HubSpotClient`, **en lecture** sauf deux écritures : `modifier_transaction` (les montants de l'étude, §15.39, par `services/montants_hubspot.py` ; l'identifiant du canal Slack des intervenants, par `services/canal_intervenants.py`) et `creer_ligne`, `modifier_lignes`, `supprimer_lignes` (les lignes de la transaction, réservées à `services/montants_hubspot.py`, `INTEGRATIONS.md` §1.6 ; cahier §15.41). Il lit : transaction, lignes, contacts et libellés d'association, entreprise, propriétaires, définitions de propriétés. Une instance par action : ce qu'elle lit l'est une fois, jamais de cache global de données du CRM (seules les métadonnées du portail — définitions de propriétés, propriétaires — ont un cache court du processus). Tous les chemins portent la version datée de l'API (`INTEGRATIONS.md` §1.5). **Noms propres au portail** : la `CorrespondanceHubSpot` en vigueur traduit à l'aller et au retour, et **tout** est rendu sous sa forme canonique — sauf `proprietes_portail`, qui lit les propriétés désignées par les balises sous leur nom du portail (l'admin les a choisies dans la liste du portail). | INT-01, INT-02, §15.12, §15.15, GEN-19 |
| `services/correspondance_hubspot.py` | Lecture, enregistrement et mise en vigueur de la correspondance (clés `hubspot.*`, réservées dans les Paramètres) : noms modifiés vérifiés sur le portail, toute la correspondance vérifiée à la demande, mise en vigueur après le commit et au démarrage. `roles_hubspot` et `numero_etude` gardent leurs tables fixes : la traduction est faite par le client. | ADM-04, §15.12 |
| `services/prompts_ia.py` | Registre des textes réglables envoyés à une IA — le prompt système de chaque analyse (clé, analyse, libellé, défaut) ; lecture et remplacement — le texte par défaut retire le réglage (clés `ia.prompt.*`, réservées dans les Paramètres) ; consignes en vigueur d'une analyse, lues à chaque appel. Une analyse qui ajoute des textes s'y inscrit. | ADM-04, §15.42 |
| `integrations/drive.py` | `ClientGoogle`, socle des trois API Google : service `googleapiclient` **par thread et par délai**, construit dans la fonction exécutée, jamais sur la boucle ; exécuteur réservé ; pannes traduites en `IntegrationError(service=drive)`. `DriveClient` : dossiers d'étude et d'intervenant (cahier §5.1.1), dépôt, renommage, corbeille, lecture, copie et export PDF. **`files.copy` et `files.export` ne sont jamais rejoués** ; une copie porte une marque aléatoire, et un échec qui ne dit pas si elle a eu lieu la fait chercher et mettre à la corbeille. Toute suppression passe par la **corbeille**, jamais `files.delete` (GEN-06, NFR-06). Compte de service, Drive partagé uniquement. | INT-03, INT-04, INT-05, GEN-03, GEN-05, GEN-06 |
| `integrations/docs_slides.py` | `DocsSlidesClient` : texte d'un template avec les **fragments d'un même paragraphe recollés** — une balise coupée par la mise en forme est relevée, ce qui permet le refus de GEN-04 **avant** la copie ; `lire_entier`, **un** `get` sans masque dont on tire texte et structure (la lecture unique du template) ; `revision`, sous masque (clé du cache d'analyse des templates, `INTEGRATIONS.md` §3.3) ; `lire_structure` (la copie à composer) ; `appliquer`, un lot en **un** `batchUpdate`, jamais rejoué. Le client compte les occurrences remplacées sans juger un `0` : c'est la génération qui en fait un refus. La convention `{{cle}}` vit dans `services/resolution_balises.py`, pas ici. Aucun scope supplémentaire (`INTEGRATIONS.md` §3.2). | GEN-02, GEN-03, GEN-09, INT-05 |
| `integrations/docs_slides_structure.py` | Modèle figé de la lecture structurée (Slides en **EMU**, Docs en indices UTF-16) et masques de lecture. | GEN-09 à GEN-15 |
| `integrations/docs_slides_requetes.py` | Constructeurs **purs** des requêtes `batchUpdate`, un par opération (référence : `INTEGRATIONS.md` §3.1) ; `ValueError` sur ce que l'API refuserait et qu'un appelant ne verrait qu'au `400`. | GEN-09 à GEN-15 |
| `integrations/annuaire.py` | `AnnuaireClient` : officiers (cache court), recherche par `hubspot_id` (rapprochement AUTH-04, seul critère ; contacts ETIC de GEN-19), nom d'un membre par son identifiant (auteur d'un document, acteur d'une entrée d'audit, nommé et mis en cache par `services/noms_membres.py`). Champs demandés au minimum via `fields=` ; les champs de contact ne sont demandés que pour le président (NFR-05) ; un siège non demandé se distingue d'un siège vacant. | AUTH-07, AUTH-04, GEN-19 |
| `integrations/signature/base.py` | Interface **neutre** du fournisseur de signature (§13.1) : `FournisseurSignature` (envoyer, retrouver par la référence — pour lever le doute d'un envoi incertain —, statut, annuler, relancer, télécharger le signé), statuts, signataires par **rôle métier**, emplacements en points PDF, suivi sans e-mail (MET-18). | INT-06 |
| `integrations/signature/__init__.py` | `fournisseur_signature()` : **fabrique unique** selon `SIGNATURE_FOURNISSEUR` ; refuse le double hors dev. | INT-06 |
| `integrations/signature/factice.py` | Double testé, qui prouve que l'abstraction tient et se comporte comme le prestataire réel sur les cas limites (dossier qui n'est plus en cours, recherche par référence, échéance repoussée par une relance). | INT-06 |
| `integrations/signature/liveconsent.py` | `FournisseurSignatureLiveConsent` (contrat : `INTEGRATIONS.md` §4 ; authentification et rejeu sur `401` : §4.2) ; **écritures jamais rejouées** ; décodage et décompression des fichiers signés hors de la boucle, taille bornée. Seul module, avec la configuration et la fabrique, à nommer le prestataire ; aucun service ne l'importe. | INT-06 |
| `integrations/ia/base.py` | `FournisseurIA` (Protocol neutre), demande d'analyse (PDF et sa nature, schéma attendu, contexte de l'étude, fiche de l'étude d'une nouvelle analyse ou fiche de base de « compléter », `Consignes` en vigueur — le seul prompt système —, obligatoires), résultat et manques, réponse rejetée (facturée, porte la consommation). Ni « prompt » ni « jeton » dans l'interface : un second fournisseur s'y branche sans toucher à l'appelant. | INT-08, PHA-08, PHA-09 |
| `integrations/ia/prompt.py` | Consignes données au modèle — c'est là que se joue l'anti-invention (PHA-02). Relu comme du code. Seul le prompt système se règle (son texte ici est le défaut ; un par analyse : phasage et documents commerciaux, convention cadre) ; la consigne d'analyse propre à la nature du document, les introductions du contexte, de la fiche de l'étude (priorité au document, conservation du reste ; celle d'une CC sans listes) et de la fiche de base, et leurs marqueurs, restent ici, hors réglage. | PHA-02, PHA-09, §15.42 |
| `integrations/ia/claude.py` | `FournisseurIAClaude` : clé, modèle et effort lus dans les Paramètres ; sortie structurée dérivée du schéma Pydantic et **revalidée** côté backend ; appel streamé sous une échéance globale (les 120 s de NFR-10 sont une cible mesurée, pas une coupure) ; pas de rejeu sur délai dépassé ; modèle, consommation et durée journalisés, échecs compris. Catalogue des modèles réduit à ceux qu'ETIC Docs sait employer (ADM-04). | INT-08, INT-09, PHA-07, ADM-04 |
| `integrations/ia/factice.py` | Double à réponses programmées (résultats, pannes, réponses rejetées), sans réseau — la suite de tests tourne dessus. Une demande qui porte une fiche de l'étude rend le résultat programmé complété de la fiche, de façon déterministe (`fusion_avec_fiche`, `fusion_avec_fiche_cc` pour une convention cadre). | INT-08, PHA-09 |
| `integrations/slack.py` | `SlackClient`, jeton de bot porté par chaque appel ; `client_slack()`, **fabrique unique** (`SlackDesactiveError` sans jeton). Canal : lire, rejoindre, créer (public, **jamais rejoué**), chercher un canal public par son nom (paginé, borné) ; membres : retrouver par e-mail, inviter (`already_in_channel` n'est pas une erreur) ; message : poster (**jamais rejoué**). `{"ok": false}` devient une `IntegrationError(service=slack)` de son code ; jeton refusé ou droit manquant : refus rédigé. Contrat : `INTEGRATIONS.md` §8. | INT-10, INT-12, HUB-14 |

Les scopes HubSpot demandés sont **de lecture**, plus l'écriture des seuls montants de la
transaction et de l'identifiant du canal Slack des intervenants, `crm.objects.deals.write`
(`INTEGRATIONS.md` §1.2, INT-02) ; le
compte de service Google n'a accès qu'au Drive partagé « ETIC Docs » (§3.2, INT-05, NFR-03).

**Aucun appel à Anthropic n'est fait hors de `integrations/ia/claude.py`**, et rien d'autre que le
PDF analysé (phasage, PC, CE ou BC), le contexte complémentaire, la fiche de l'étude ou le résultat
précédent n'y entre (INT-09, NFR-05, `INTEGRATIONS.md` §6.4) ; la lecture du catalogue des modèles
n'envoie que la clé.

Les API Google Docs et Slides sont **un module de plus, pas un second dispositif** : même compte
de service, mêmes scopes et API à activer (`INTEGRATIONS.md` §3.2), même nom de service dans les
erreurs — les trois API parlent du même Drive partagé, et annoncer « Google Docs indisponible »
plutôt que « Google Drive » n'apprendrait rien à personne.

Le SDK Anthropic n'utilise pas `httpx` mais `httpx2` : le filet `respx` du `conftest`, qui garantit
qu'aucun test ne sort sur le réseau, **ne le couvre pas**. La simulation se fait donc au niveau du
client du SDK (`FournisseurIAClaude._client`), comme celle de Drive au niveau de son `service`.

---

## 7. API — routes

Tout ce que l'API sert publiquement est sous `/api`, seul préfixe routé vers elle
(`EXPLOITATION.md` §1). Tous les endpoints métier sous `/api/v1`,
agrégés par `api/v1/__init__.py` dans un unique `api_v1 = APIRouter(prefix="/api/v1")` monté par
`main.py`. Un routeur par feature, avec son `prefix`/`tags`. Corps et réponses exacts : l'OpenAPI.

| Route | Garde | Exigence et règles |
|---|---|---|
| `GET /api/health` | — | DEP-01 — hors de `/api/v1` : la sonde ignore la version. Seul chemin de santé, lu par la supervision (`EXPLOITATION.md` §1) et la sonde Docker |
| `GET /api/v1/auth/login?suivant` → 302 · `GET /api/v1/auth/callback` → 302 (échec : `/login?erreur=<code>`) · `GET /api/v1/auth/me` · `PATCH /api/v1/auth/preferences` · `POST /api/v1/auth/logout` | session (`etic_auth`, §5.1 ; `logout` sans garde) | AUTH-01 — routes de la bibliothèque, hors du routeur `api_v1` : sans l'enveloppe d'erreur déclarée dans l'OpenAPI |
| `GET /api/v1/auth/liage?jeton` → 302 vers `/auth/login` · `GET /api/v1/auth/liage/confirmation` · `POST /api/v1/auth/liage/confirmer` · `POST /api/v1/auth/liage/annuler` (pages HTML, seuls écrans servis par l'API) | `liage` : jeton du lien · `confirmation` : session · `confirmer` : session + jeton de confirmation de la page · `annuler` : aucune (oublie la demande, ne donne rien) | AUTH-05 — seul « confirmer » écrit la liaison |
| `GET /api/v1/etudes` · `GET /api/v1/etudes/{id}` | `manage` | AUTH-08 |
| `GET /api/v1/etudes/intervenants` | `manage` | ADM-01, MET-16 — options du filtre `intervenant` ; noms lus dans HubSpot sans stockage, servie sans eux si HubSpot est indisponible. Déclarée **avant** `/{etude_id}` |
| `POST /api/v1/etudes` | `manage` | §5.1.1 — création depuis l'identifiant de transaction |
| `DELETE /api/v1/etudes/{id}?confirmation&corbeille_drive` → `204` | `manage` | §5.1.1 — documents référencés : `422 confirmation_requise` tant que `confirmation=true` manque ; CC encadrant des BC : `409`, sans forçage ; `corbeille_drive=true` met le dossier Drive à la corbeille (Drive indisponible : `502`, rien de supprimé) |
| `GET /api/v1/incoherences` | `manage` | §5.1.1 — lecture seule ; la correction se fait depuis l'étude (`/etudes/{id}/corriger`). `tri=priorite` (croissant) : l'ordre où les traiter, celle qui bloque le plus d'abord (`incoherences.ORDRE_DE_TRAITEMENT`), celui du bandeau de la carte et de « À traiter ». `reparation_contenu`, comme sur la carte : le bouton d'un contenu incohérent qui se répare dans le contenu (répartition des JEH, éléments sans phase, GEN-16) ou d'un montant incohérent sur une étude à phases, son libellé rédigé, les éléments qu'il ouvre en `{type, rang}` et les phases à reprendre ; la fiche l'ouvre dans la correction du contenu. `destination` : l'onglet où elle se corrige ailleurs (un document à rattacher : « Documents ») et le libellé de son bouton, que la fiche ouvre quand elle a l'onglet. `resynchronisable` : la ligne propose « Synchroniser » ; `contacts_a_associer` : identifiants des contacts cités non associés, que la fiche nomme |
| `POST /api/v1/incoherences/verifier` | `manage` | §5.1.1 — relit la transaction de chaque étude : ouvre ou lève `transaction_introuvable` |
| `GET /api/v1/etudes/{id}/json` · `PUT /api/v1/etudes/{id}/json` | `manage` | ADM-05, MET-06/07, MET-17 — `confirmation: true` exigé, sinon `422 confirmation_requise`, rien d'écrit ; la réponse porte `verification_montants` (§15.37) et `contexte_manquant`, comme le contexte de la carte |
| `GET /api/v1/etudes/{id}/clients` | `manage` | ADM-05, MET-18 — clients du JSON d'étude (`404` sans JSON, comme `/json`), dans son ordre ; noms lus dans HubSpot sans stockage, servis sans eux si HubSpot est indisponible (`sources_indisponibles`) |
| `POST /api/v1/etudes/{id}/json/simulation` | `manage` | MET-17 — simule l'édition **sans écrire** et annonce les incohérences qu'elle créerait, pas celles que le JSON enregistré porte déjà |
| `POST /api/v1/etudes/{id}/resynchroniser` | `manage` | MET-09, MET-08, MET-15 |
| `GET /api/v1/etudes/{id}/corrections` · `POST /api/v1/etudes/{id}/corriger` | `manage` | §5.1.1, ADM-06 — les corrections que la carte de chaque transaction concernée proposerait pour l'étude : la sienne (aligner l'étude, ses montants, écrire son type ou ses dates dans HubSpot — plusieurs à la fois, une par sens) et chaque transaction sans étude qui revendique son identifiant (rattacher) ; lues dans les incohérences consignées, sans appel à HubSpot. Chacune nomme sa sorte (`action`, et le nom de son bouton `action_libelle`) et les incohérences qu'elle lève (`incoherences_levees`) : l'admin met ses boutons sur la première affichée, sans règle à lui. `POST` reçoit la transaction et la correction choisie (`hubspot_deal_id`, `action`), recalcule les corrections et applique celle-là par les services de `POST /carte/corriger` ; rend l'étude. `409 conflict` si cette correction n'est pas proposée pour l'étude et cette transaction, ou si la transaction relue dérive l'identifiant d'une autre étude |
| `GET /api/v1/etudes/{id}/contenu/correction` · `POST /api/v1/etudes/{id}/contenu/correction` | `manage` | GEN-17 hors génération, ADM-06 — depuis la fiche de l'étude, les listes à corriger (`corrections`, `null` sans phase), lues comme celles de `GET /carte/contenu` (`services/generation/correction.py::contenu_en_vigueur`), et l'écriture de `POST /carte/contenu/correction`, synthèse comprise, mêmes règles et mêmes refus ; rend les listes relues et les incohérences créées |
| `POST /api/v1/etudes/{id}/frais/lecture` · `PUT /api/v1/etudes/{id}/frais` | `manage` | HUB-11, ADM-06 — service, refus et audit de `/carte/frais` ; la lecture est un `POST` : elle resynchronise (MET-10) |
| `POST /api/v1/etudes/{id}/retribution/lecture` · `PUT /api/v1/etudes/{id}/retribution` | `manage` | GEN-08, HUB-12, ADM-06 — service, refus et audit de `/carte/retribution` ; la lecture est un `POST` : elle resynchronise (MET-10) |
| `GET /api/v1/etudes/{id}/dossier-drive` | `manage` | INT-03, ADM-06 — comme `/carte/dossier-drive` : dossier cherché, jamais créé |
| `GET /api/v1/etudes/export` | `manage` | MET-12 |
| `GET /api/v1/documents?etude&etude_numero&type&statut&intervenant&recherche` | `manage` | ADM-01 — chaque document porte son auteur (`cree_par`) et son nom lu dans l'annuaire (`cree_par_nom`, nul si l'annuaire ne répond pas) ; la réponse d'une écriture sur un document ne prend ce nom que dans le cache, sans appel |
| `POST /api/v1/documents` (multipart ; `document_parent_id` pour un avenant, `signe_le` pour un document signé, `nom` facultatif) | `manage` | ADM-02, INT-03, INT-04, §15.14, §15.16, §15.29 — fichier nommé comme un document généré du même type, ou du `nom` saisi, avec l'extension du fichier déposé ; numéro d'intervenant d'un premier RM recontrôlé au référencement (`409 numero_intervenant_concurrent`, fichier déposé journalisé orphelin) ; date de signature absente d'un document signé, posée sur un autre statut ou future : `422` sur `signe_le`, avant le dépôt ; rupture envoyée ou signée recontrôlée au référencement sous verrou du document d'origine (`409 rupture_deja_engagee`, fichier déposé journalisé orphelin) ; document de livrable sur un livrable déjà documenté pour ce type : `409 livrable_deja_documente`, avant le dépôt puis sous verrou au référencement |
| `PATCH /api/v1/documents/{id}/statut` | `manage` | DATA-03 — `409 rupture_deja_engagee` (§15.29) ; `409 signature_en_cours` si un dossier de signature est ouvert sur le document |
| `PATCH /api/v1/documents/{id}/nom` | `manage` | ADM-02 — renomme le fichier Drive, puis son PDF exporté (au mieux : un échec est journalisé), puis le document ; extension d'un fichier importé ajoutée, celle saisie pour un document généré retirée ; nom vide : `422` sur `nom` ; fichier absent du Drive, à la corbeille ou hors du Drive partagé : `409 document_absent_du_drive` ; document régénéré ou renommé pendant l'appel Drive : `409 document_modifie` ; Drive indisponible : `502`, rien d'écrit. Chaque document servi porte `nom_standard` (`services/nommage.py::nom_standard`) |
| `PATCH /api/v1/documents/{id}/livrable` | `manage` | MET-20 — rattache un PVFR à un autre livrable de son étude, lève le signalement d'un orphelin ; `409 livrable_deja_documente` (le statut du document déplacé n'est pas contrôlé : un PVFR signé orphelin se rattache) |
| `DELETE /api/v1/documents/{id}?confirmation` → `204` | `manage` | DATA-04 — numéro en jeu (avenant ou RM envoyé, avenant qui n'est pas le dernier de son type) : `422 confirmation_requise` tant que `confirmation=true` manque (§15.38), refusé par la carte (`409 numero_en_circulation`) ; document non signé : référence supprimée, fichier et PDF mis à la corbeille du Drive avant la base (Drive indisponible : `502`, rien de supprimé ; fichier déjà absent : supprimé quand même) ; `409 document_signe`, `409 signature_en_cours`, refus rejoués avant d'écrire ; document changé pendant l'appel Drive : `409 document_modifie`, rien de supprimé |
| `POST /api/v1/documents/{id}/pdf` | `manage` | GEN-05, ADM-06 — `409 balises_non_remplacees` avant tout export si le texte du document porte encore une balise en clair (GEN-21, `export_pdf.balises_restantes`) ; un second export met le PDF précédent à la corbeille ; rattachement par `UPDATE` conditionnel : régénération ou export concurrent → `409 pdf_concurrent`, PDF produit à la corbeille |
| `GET /api/v1/documents/{id}/signature/apercu` | `manage` | SIG-02, SIG-04 — signataires lus à l'instant (MET-18 : servis, jamais persistés), sans écriture ni resynchronisation ; `409 signature_desactivee` / `document_non_signable` / `signature_en_cours`, `502` |
| `POST /api/v1/documents/{id}/signature` · `…/signature/annulation` · `…/signature/relance` | `manage` | SIG-04, SIG-08 — refus de l'aperçu, de MET-10 et de l'export PDF, plus `409 signataire_manquant`, `emplacement_signature_absent`, `pdf_illisible`, `balises_non_remplacees` (refus de l'export, GEN-21), `credits_insuffisants`, `demande_refusee` (motif du prestataire en `details`, `INTEGRATIONS.md` §4.6), `502` (dont un envoi incertain non vérifié, laissé au balayage) ; annulation et relance : `409 aucun_envoi_en_cours`, `signature_terminee` ; relance d'un dossier d'un autre fournisseur : `409 fournisseur_change` |
| `GET /api/v1/photos/{jeton}` → `image/jpeg` | **aucune** — jeton chiffré de l'adresse (membre et échéance de 10 min) ; débit limité (§3.3) | GEN-19 — photo d'un membre que Google télécharge pendant une génération (`services/generation/photos.py`) : relue dans l'annuaire, réencodée en JPEG, `no-store` ; `404` sans dire pourquoi (jeton illisible ou échu, membre sans photo) |
| `GET /api/v1/signature/retour/{jeton}` → `OK` (`text/plain`) | **aucune** — jeton de l'adresse, comparé par son empreinte ; débit limité (§3.3) | SIG-05 — rappel du prestataire : répond `OK` quel que soit le jeton, puis relit le dossier **chez le prestataire** en tâche de fond ; un jeton inconnu est ignoré. `GET` : hors du contrôle d'origine |
| `GET/POST/PATCH /api/v1/types-document…` | `manage` | ADM-03, MET-04, MET-05 — archivage par `PATCH {"archive": true}` ; un avenant peut naître lié à ses types d'origine (mêmes refus que `PUT …/avenants`) ; code d'une nature refusé à un type libre (`409 code_reserve`) ; famille d'un type de référence figée (`409 famille_type_reference`) ; templates par type de contrat vérifiés dans Drive. `TypeDocumentOut` porte `generable` et `contrats_generables`, sur lesquels l'écran de génération filtre |
| `DELETE /api/v1/types-document/{id}` → `204` | `manage` | ADM-03 — rattachements de balises supprimés (les balises restent), templates laissés sur le Drive ; type de référence (`409 type_reference`) ou utilisé par un document (`409`, `type_utilise`) : l'archivage est proposé ; `409 balises_hors_avenant` si un de ses avenants cesserait d'en être un avec des balises d'avenant |
| `PUT /api/v1/types-document/{id}/avenants` | `manage` | §5.3, §15.14, §15.15 — place du type parmi les avenants, réglée en une fois depuis l'un ou l'autre type du lien ; `409 lien_utilise` si un lien retiré sert à un document, `409 balises_hors_avenant` |
| `GET /api/v1/types-document/{id}/balises` · `PUT …/balises` | `manage` | ADM-03, §15.15 — le `PUT` remplace la sélection ; `422` sur `balise_ids` pour une balise inconnue ou hors cible (`balises_hors_famille`, `balises_hors_avenant`, hors livrable) ; `409 balises_ecrites_dans_template` (`details.balises` : clé → templates) si une balise retirée est encore écrite dans un template du type — lus seulement quand la sélection perd une balise, après les `422`, `502` si Google ne répond pas ; `409 selection_changee` si le type a gagné entre-temps une balise que la demande retirerait sans contrôle |
| `GET /api/v1/types-document/{id}/balises-template?type_contrat=` | `manage` | ADM-03, §15.15 — clés ordinaires du template retenu, dans l'ordre du texte, chacune avec la balise qui la porte ; `constats` (marqueurs de rendu mal formés, GEN-09) et `constats_signature` (directives de signature manquantes, SIG-03), sans rien refuser ni écrire ; `409 template_absent` / `template_introuvable` / `template_non_remplissable`, `502` |
| `GET /api/v1/types-document/templates` | `manage` | ADM-03 — templates du dossier `ETIC Docs/Templates` (le **Drive** fait autorité, aucun accès base), chacun avec son `lien_drive`. Déclarée **avant** `/{type_document_id}` |
| `GET /api/v1/types-document/templates/dossier` | `manage` | ADM-03 — identifiant et `lien_drive` du dossier `ETIC Docs/Templates`, créé au besoin ; `502` sans Drive |
| `GET /api/v1/balises` · `POST /api/v1/balises` → `201` · `PUT /api/v1/balises/{id}` · `DELETE /api/v1/balises/{id}` → `204` | `manage` | ADM-03, GEN-02, §15.15 — `422` sur le champ fautif ; HubSpot injoignable à la vérification : enregistrée sur la forme du nom ; `409 balise_employee_hors_famille` / `_hors_avenant` / `_hors_livrable` ; suppression : retirée des types qui l'emploient, refusée (`409 balise_ecrite_dans_template`, `details.types` : code → templates ; `502` si Google ne répond pas) tant qu'un de leurs templates l'écrit ; `409 selection_changee` si un type s'est mis à l'employer pendant ce contrôle |
| `GET /api/v1/balises/sources` · `GET /api/v1/balises/proprietes-hubspot/{provenance}` | `manage` | ADM-03, §15.15 — catalogue du code (aucun accès base) ; propriétés du portail lues à chaque appel (`502` si HubSpot ne répond pas). Déclarées **avant** `/{balise_id}` |
| `GET /api/v1/parametres` (les clés du registre enregistrées) · `PUT /api/v1/parametres/{cle}` (clé hors registre : `400` ; le défaut la supprime : réponse `null`) · `GET /api/v1/parametres/reglages` (chaque clé du registre : défaut, bornes, refus) · `GET /api/v1/parametres/ia/modeles` (`404` sans clé, `502` clé refusée) · `POST /api/v1/parametres/slack/essai-alertes` (message d'essai dans le canal saisi, `204` ; identifiant mal formé : `422` ; `409` sans app ou canal inaccessible, `502` Slack en panne — `INTEGRATIONS.md` §8.3) | `manage` | ADM-04 — ni liste ni écriture des clés `hubspot.*` (`400`) |
| `GET /api/v1/correspondance-hubspot` · `PUT /api/v1/correspondance-hubspot` | `manage` | ADM-04, §15.12 — noms modifiés vérifiés sur le portail : `422` par champ ; accès refusé à la vérification : enregistré avec `avertissements` ; HubSpot injoignable : `502` |
| `POST /api/v1/correspondance-hubspot/verification` | `manage` | ADM-04, §15.12 — toutes les valeurs en vigueur vérifiées sur le portail, rien d'écrit : `ecarts` par clé, `avertissements` sur un accès refusé ; HubSpot injoignable : `502` |
| `GET /api/v1/correspondance-hubspot/options` | `manage` | ADM-04, §15.12 — options du portail (valeur, libellé) de chaque liste de choix réglable, par clé de l'entrée de sa propriété, lues sous le nom en vigueur et servies avec ce nom ; propriété inconnue ou sans options : absente ; accès refusé : `avertissements` qui nomment les listes manquantes ; HubSpot injoignable : `502` |
| `GET /api/v1/prompts-ia` · `PUT /api/v1/prompts-ia/{cle}` | `manage` | ADM-04, §15.42 — le texte par défaut rétablit le défaut (la clé est supprimée) ; texte vide ou trop long : `422` sur `texte` ; clé hors du registre : `404` |
| `GET /api/v1/audit` | `manage` | NFR-04 — lecture seule, **aucun** endpoint de modification. Chaque événement porte `action_libelle`, `cible_libelle` et `acteur_nom` (lu dans l'annuaire à la lecture, `services/noms_membres.py` ; `null` pour une action système ou un annuaire muet) ; les options des filtres « Action » et « Type de cible » sont une copie de l'admin (§3.6) ; `acteur_type=systeme` filtre les actions automatiques |
| `GET /api/v1/audit/acteurs` | `manage` | NFR-04 — options du filtre « Auteur » : chaque membre présent au journal, nommé par l'annuaire comme ci-dessus (les nommés par ordre alphabétique, puis les autres), puis l'acteur système s'il a une entrée ; liste complète, recherchée à l'écran |
| `GET /api/v1/erreurs?traitee&niveau&domaine&service&recherche` · `POST /api/v1/erreurs/traitement` | `manage` | ADM-07 — marque traitées les erreurs ouvertes de `ids`, ou toutes celles des filtres (`422` pour les deux ensemble) ; aucune suppression (purge automatique, `DATABASE.md` §4.21) |
| `GET /api/v1/carte/contexte?hubspot_deal_id=[&verifier=false]` | signature HubSpot + `read` | HUB-01 à HUB-03, HUB-05, HUB-06 — documents embarqués : tout ce que la carte affiche tient en **un** aller-retour ; `verifier=false` sert le même contexte lu en base seule (`verifie: false` : incohérences connues, ni correction ni noms, rien d'écrit), que la carte demande en parallèle pour s'afficher avant la vérification de cohérence, écritures masquées jusqu'au contexte vérifié ; rangés sous leur intervenant ou leur livrable selon la cible du type, les autres par famille ; transaction, noms et validité des intervenants relus dans HubSpot en parallèle, après la lecture en base ; `verification_montants` : ce qui manque dans HubSpot aux contrôles des montants (`coherence_json.montants_non_renseignes`, §15.37), un avertissement et non une incohérence ; `contexte_manquant` : aucune analyse encore appliquée à l'étude (bloc `phasage` du JSON non daté, `etudes_json.contexte_manquant`), un avertissement aussi |
| `GET /api/v1/carte/resume?hubspot_deal_id=` | signature HubSpot + `read` | §7.1, §15.31, §15.40 — aperçu de la barre latérale : documents à plat, plus récents d'abord, trésorerie exclue, avec le nom de leur auteur (annuaire, jamais levant), et `lien_phasage` (PDF de l'unique analyse de phasage) ; aucun appel à HubSpot |
| `GET /api/v1/carte/dossier-drive?hubspot_deal_id=` | signature HubSpot + `read` | INT-03 — lien du dossier Drive de l'étude, pour l'onglet Documents ; dossier **cherché par son nom, jamais créé** (`null` avant le premier dépôt) ; hors de `/contexte`, que cette recherche Drive ne doit ni retarder ni faire échouer |
| `POST /api/v1/carte/resynchroniser` · `POST /api/v1/carte/etudes` · `POST /api/v1/carte/corriger` | signature HubSpot + `write` | HUB-04, §5.1.1, §15.60 — le contexte sert la liste `corrections` ; `/corriger` reçoit l'`action` choisie, recalcule les corrections et applique celle-là (`409` si elle n'est plus proposée). Dans le sens de HubSpot : aligner l'étude, la rattacher. Vers HubSpot : **aligner les montants** (`aligner_montants`, `montants_hubspot.py`, proposée quand l'identité concorde), **écrire le type** (`ecrire_type_hubspot`, si le nom de la transaction le permet), **écrire les dates** (`ecrire_dates_hubspot`, dates et garantie corrigées dans le JSON, sans resynchronisation avant) ; `502` si HubSpot refuse l'écriture, défaite ; `409` qui la nomme si une propriété manque au portail ; chacune rend le contexte complet |
| `POST /api/v1/phasage` (multipart : `fichier`, `etude_id`, `nature` **obligatoire**, `reprise`, `contexte`) · `GET /api/v1/phasage/{etude_id}` · `POST /api/v1/phasage/{etude_id}/reverifier` · `…/repartir` · `…/corriger` · `…/completer` · `…/appliquer` · `…/abandonner` | `manage` | ADM-06, PHA-01 à PHA-10 — `nature` (`phasage`, `PC`, `CE`, `CC`, `BC`) sans défaut, `422` sur `nature` si l'étude ne l'admet pas (une étude CC n'admet que `CC`, §5.6) ; `…/corriger` d'une analyse de CC prend `convention_cadre` (description, objectifs, type de client) et elle seule — `409 analyse_sans_phases` pour des phases, `422` sur `synthese`, et sur `convention_cadre` ailleurs —, `…/repartir` y répond `409 analyse_sans_phases`, et `…/appliquer` n'y écrit dans HubSpot que les deux dates (§15.55) ; l'état sert la source de l'analyse, ses manques classés (`bloquant`, `element_libelle`, `cible`), le `resultat` d'une analyse incomplète, `documents_analysables`, les `natures` que l'étude admet au dépôt (celles de la page de dépôt), et dans l'aperçu `changements` (différences par bloc, propriétés HubSpot mises à jour, montant imprimé) ; `…/corriger` admis sur une analyse `incomplete` (PHA-10), et seul à corriger la `synthese` (`convention_cadre` pour une CC) ; `…/appliquer` écrit les lignes, les montants et les dates du document dans HubSpot avant de valider (§15.39, §15.46) : un refus de HubSpot répond `502` (`409` qui nomme une propriété absente du portail), rien d'appliqué, l'analyse reste `prete` ; `avertissement` dit une resynchronisation en échec après l'écriture |
| `POST /api/v1/phasage/{etude_id}/document` (JSON : `document_id`, `contexte`, `reprise`) | `manage` | PHA-08 — analyse une PC, une CE ou un BC de l'étude : Docs et Slides exportés en PDF **en mémoire**, sans fichier déposé, PDF importé lu tel quel ; le document n'est jamais touché. Refus : `404`, `409 document_non_analysable`, `409 format_non_analysable`, `409 document_absent_du_drive`, `400 export_trop_volumineux`, `400 fichier_trop_volumineux`, plus ceux du dépôt |
| `POST /api/v1/phasage/depot` (multipart : `fichier`, `jeton`, `nature` **obligatoire**, `contexte` facultatif) | **jeton de dépôt** — ni session, ni signature — puis droits du membre **relus** dans ETIC Members (`write`, statut actif) | AUTH-09 — le jeton fixe l'étude et le membre, et n'ouvre rien d'autre. Il est consommé avant la relecture des droits : un droit retiré refuse le dépôt (`403`) et brûle le lien ; une panne d'ETIC Members rend `502`. Le `contexte` remplace celui de l'étude (vide : supprimé) ; il est contrôlé **avant** le jeton : trop long, `422` sans consommer le lien |
| `POST /api/v1/phasage/depot/contexte` (JSON : `jeton`) | **jeton de dépôt**, vérifié **sans être consommé**, puis droits relus comme au dépôt | AUTH-09, PHA-01, PHA-08 — rend le contexte de l'étude du lien (`contexte`, `null` sans), pour pré-remplir la page de dépôt, et les natures que l'étude admet (`natures`), seules proposées — une nature refusée consommerait le lien ; mêmes refus que le dépôt (`401`, `403`, `502`) |
| `GET /api/v1/carte/contenu?hubspot_deal_id=` | signature HubSpot + `read` | §7.1 — onglet Contenu : synthèse, phases, livrables, éléments client et totaux **en vigueur** dans le JSON d'étude, sous la forme de l'aperçu d'une analyse (sans `montants_hubspot`) ; `contenu: null` sans JSON ; `corrections` : les trois listes pré-remplies pour « Corriger » (formes de la fenêtre de génération, identifiants de livrable compris), `null` sans phase ou pour une CC ; **lu en base seule**, à chaque affichage de l'onglet |
| `POST /api/v1/carte/contenu/correction` | signature HubSpot + `write` | GEN-17 hors génération — la correction de la fenêtre, celle de la synthèse (`synthese`, sans écriture dans HubSpot), et, les trois listes envoyées avec l'`origine` de chaque phase, l'ajout, le retrait et le prix des phases (`etudes_json.payload_avec_correction`) (`services/generation/correction.py::enregistrer_contenu`, mêmes MET-10, écriture du JSON et de HubSpot, audit `json.correction` avec `origine: contenu`), sans type de document ; rend le contenu relu et les incohérences créées. `422` sur `confirmation`, `liste_non_corrigee` (aucune liste, étude sans phase), `nombre_de_phases`, `json_schema_invalid` ; `409 correction_incoherente` |
| `GET /api/v1/carte/phasage?hubspot_deal_id=` | signature HubSpot + `read` | HUB-07 — lu au premier affichage de l'onglet Phasage ; un `read` voit l'état sans aucune action |
| `POST /api/v1/carte/phasage/lien-depot` · `…/document` · `…/reverifier` · `…/repartir` · `…/corriger` · `…/completer` · `…/appliquer` · `…/abandonner` | signature HubSpot + `write` | AUTH-09, HUB-07, PHA-05, PHA-06, PHA-08 — `…/document` comme côté admin (corps : `hubspot_deal_id`, `document_id`, `contexte`, `reprise`) ; l'aperçu annonce les montants que l'application écrira dans HubSpot (`apercu.montants_hubspot`, dont `message` rédige ce qui y change) et ce qui change (`apercu.changements`, forme de l'admin), et le type de client que la confirmation écrirait (`apercu.type_client`, que l'éditeur d'une CC pré-remplit) ; `…/corriger` et `…/appliquer` comme côté admin, `avertissement` compris |
| `POST /api/v1/generation/simulation` | `manage` | GEN-04, GEN-06, ADM-06, §5.7 — aperçu : `demandes` (ce que la fenêtre demande, décidé par le serveur ; une désignation manquante y est demandée, pas refusée), données manquantes, régénération ; **rien n'est créé**, mais la resynchronisation a lieu (MET-10). Un contenu incohérent seul n'y est pas refusé : il est rendu dans `incoherences_ouvertes`, `generation_possible` faux. La `cible` servie est renvoyée telle quelle par l'admin et la carte |
| `POST /api/v1/generation/acompte` | `manage` | GEN-18, §5.7 — écrit le bloc `acompte` du JSON (PC, CE, BC), précédé de MET-10 ; rend l'**aperçu recalculé** de la même cible. `422 pourcentage_hors_plage`, `pourcentage_au_centieme`, `acompte_non_attendu` ; type et document d'origine contrôlés avant MET-10 |
| `POST /api/v1/generation/type-client` | `manage` | GEN-14, §5.7 — écrit le champ `type_client` du JSON, précédé de MET-10 ; rend l'aperçu recalculé. `422 type_client_non_attendu` avant MET-10 |
| `POST /api/v1/generation/recettes` | `manage` | GEN-13, §5.7 — écrit `etudes.recettes_echeancier` (lignes de recette de l'échéancier, choix de l'étude), précédé de MET-10 ; rend l'aperçu recalculé. `422 recettes_non_attendues` (template sans échéancier) avant MET-10 |
| `POST /api/v1/generation/synthese-cc` | `manage` | GEN-20, §5.7 — écrit `synthese.description` et `synthese.objectifs` (un par ligne) d'une CC, précédé de MET-10 ; rend l'aperçu recalculé. `422 synthese_cc_non_attendue` avant MET-10 |
| `POST /api/v1/generation/correction` | `manage` | GEN-17, GEN-16, MET-20, §5.7 — écrit phases, livrables ou éléments client du JSON, recalculés (MET-06), précédé de MET-10 ; rend l'aperçu recalculé et les incohérences créées : la correction est enregistrée, et un contenu incohérent rend l'aperçu non générable jusqu'à concordance. Seule exception : à plusieurs intervenants, une répartition qui en omet un est refusée avant d'écrire (`409 correction_incoherente`), et l'aperçu relancé ajoute l'intervenant à l'éditeur. `422` sur `confirmation`, `liste_non_corrigee` (liste que l'aperçu ne demande pas : hors de la nature du type, ou sur une étude sans phase — refusée avant HubSpot), document d'origine, `nombre_de_phases`, `json_schema_invalid` |
| `POST /api/v1/generation` | `manage` | GEN-03 à GEN-07, GEN-19, ADM-06 — `confirmation: true` exigé pour régénérer un document `envoye` ou `signe`, sinon `422 confirmation_requise` ; `sans_photo: true` exigé quand l'aperçu porte la demande `sans_photo`, sinon `422 confirmation_requise` sur ce champ ; rend le document et ses `avertissements` (GEN-12, `photo_non_posee`) ; `forcer: true` (GEN-21, `manage`) passe outre `409 donnees_manquantes` — sauf l'intervenant sans nom (`preparation.CLES_NON_FORCABLES`) —, la composition tolérante (fournisseur `resolution_balises.ElementsTolerants`, que les exécuteurs lisent par `tolerant`) laissant les balises en clair, rendues dans `balises_non_remplacees` ; l'aperçu dit `generation_forcable` ; `409 signature_en_cours` avant la copie si un document de la même cible a un dossier de signature ouvert |
| `POST /api/v1/carte/generation/simulation` · `…/acompte` · `…/type-client` · `…/recettes` · `…/synthese-cc` · `…/correction` · `POST /api/v1/carte/generation` · `POST /api/v1/carte/documents/pdf` · `POST /api/v1/carte/documents/suppression` | signature HubSpot + `write` | HUB-08 à HUB-10, HUB-13 (DATA-04), GEN-03 à GEN-07, GEN-13, GEN-17, GEN-18, GEN-21 — mêmes services que l'admin ; la génération et l'export rendent le contexte complet, les fenêtres l'aperçu ; `forcer` demande `manage` (`403` sinon), le contexte rendu porte alors `balises_non_remplacees` |
| `POST /api/v1/carte/retribution/lecture` · `POST /api/v1/carte/retribution` | signature HubSpot + `write` | GEN-08 — un taux par intervenant ; un taux hors de la plage usuelle est **accepté** et signalé `inhabituel`, jamais refusé. Seule voie d'écriture du taux, avec sa route d'admin, hors de l'édition libre du JSON (MET-17) |
| `POST /api/v1/carte/documents/livrable` | signature HubSpot + `write` | MET-20 — service, refus et audit de `PATCH /documents/{id}/livrable` (`manage` dans l'admin), pour tous les documents d'un livrable orphelin en une transaction (tout ou rien) ; rend le contexte complet |
| `POST /api/v1/carte/acompte-client/lecture` · `POST /api/v1/carte/acompte` · `POST /api/v1/carte/type-client` | signature HubSpot + `write` | GEN-18, GEN-14, HUB-11 — l'acompte et le type de client de l'onglet Trésorerie, sans type de document (`services/acompte_client.py`) : la lecture en base propose ce que la fenêtre de génération proposerait ; les écritures passent par MET-10 et les écritures journalisées des fenêtres (`type_code` nul dans l'audit) |
| `POST /api/v1/carte/frais/lecture` · `POST /api/v1/carte/frais` | signature HubSpot + `write` | HUB-11, §5.4.4 — la saisie de chaque frais (% du montant total ou euros) devient sa **règle** (bloc `regles_frais`, §15.39), puis les montants qu'elle donne sont **écrits dans HubSpot** (`services/montants_hubspot.py`, §15.39) ; la lecture rend les frais de la transaction, leur règle effective et sa provenance (enregistrée, HubSpot ou défaut), la base du calcul et sa provenance (phasage ou HubSpot) ; `422 pourcentages_excessifs` / `prix_inconnu`, `502` si HubSpot refuse l'écriture (défaite, règle non enregistrée) |
| `GET /api/v1/carte/canal-slack?hubspot_deal_id=` | signature HubSpot + `read` | HUB-14 — lien du canal Slack des intervenants que désigne la transaction (`slack_intervenant_id`), **lu dans HubSpot sans appel à Slack**, à l'affichage de l'onglet Intervenants si le contexte dit l'app configurée (`canal_slack_disponible`) ; `409 slack_desactive` sans jeton |
| `POST /api/v1/carte/canal-slack` | signature HubSpot + `write` | HUB-14, INT-10 — crée ou reprend le canal et invite qui manque (`services/canal_intervenants.py`) ; rend le canal, créé ou repris, le nombre d'invités et de membres déjà présents, et **par nom** les introuvables et les invitations refusées ; `409 slack_desactive`, `409` de MET-10, `409 canal_slack_inaccessible` / `canal_slack_archive` / `nom_canal_slack_indisponible`, `502` si Slack ou HubSpot échoue |
| `POST /api/v1/carte/documents/signature/apercu` · `…/signature` · `…/signature/annulation` · `…/signature/relance` | signature HubSpot + `write` | SIG-02, SIG-04, SIG-08 — mêmes services et refus que l'admin ; document d'une autre étude : `404`. Chaque document servi (carte et admin) porte `signature` : statut, suivi des signataires, motif de fin, lien du PDF signé, `actions` proposées selon l'état seul ; la carte ne les montre qu'avec `write`. `transitions_possibles` est vide pendant un envoi ouvert |

Une transaction sans étude renvoie un **état vide explicite** (`etude: null`), pas une erreur (HUB-06).

Middlewares (`main.py`, du plus interne au plus externe) :

- retenue des réponses en échec des actions de la carte (`auth/reponses_carte.py`, §5.2), juste
  autour du filet d'exceptions pour en voir aussi le `500` ;
- **limite de taille du corps** (`413`) : 1 Mo, sauf sur les routes de fichier (`ROUTES_IMPORT`) —
  la taille du fichier admis plus une enveloppe multipart. Un phasage technique dépasse couramment le
  mégaoctet, ce qui est précisément pourquoi il ne passe pas par `hubspot.fetch()` (cahier §4.5) ;
  les deux routes de dépôt ont donc un chemin **statique**, l'étude voyageant dans le formulaire ou
  le jeton, les plafonds étant indexés par `(méthode, chemin)` exact ;
- limitation de débit (`429`, §3.3) ;
- contrôle d'origine des écritures par cookie (`403`, `etic_auth`, §5.1) — `SameSite=Lax`
  laisse partir le cookie depuis tout sous-domaine d'`etic-insa.com`, et un multipart n'a pas de
  preflight ;
- cookie de session (`SessionMiddleware`, posé par `etic_auth` avec le contrôle d'origine) ;
- chronométrage de la carte (`core/chronometrage.py`, `/api/v1/carte/*` seules) : relevé par
  étape de **toute** réponse, refus compris, publié en log `carte.chronometrage`, en
  `Server-Timing` et dans le champ `chronometrage` du corps JSON (`etapes`, `total_ms`,
  `requete`, `seuil_lent_ms`) — le relais de HubSpot ne rend pas les en-têtes à la carte. Champ
  de transport, hors des schémas : la carte le retire avant d'utiliser la réponse.
  `CARTE_SEUIL_LENT_MS` (1 500 ms) dit à partir de quand la carte journalise un appel ;
- `CorrelationIdMiddleware` — le `403` d'origine porte donc un `X-Request-ID` —, CORS
  **restreint** aux origines du front ;
- en-têtes de sécurité (`Strict-Transport-Security`, `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, CSP). HSTS est posé par l'application :
  le Traefik de Dokploy redirige HTTP → HTTPS mais n'envoie pas cet en-tête.

`/docs`, `/redoc`, `/openapi.json` **désactivés si `APP_ENV=prod`**.

---

## 8. Frontend admin (`docs.etic-insa.com`)

React 19 + TypeScript + **Vite**, **Tailwind CSS 4**, **TanStack Query v5**, `react-router-dom` v7
en **data router** (`createBrowserRouter`). L'interface est faite d'**`@etic-insa/ui`** (shadcn sur
Base UI, icônes `lucide-react`, police Geist) et la session tenue par **`@etic-insa/auth`** : les
bibliothèques communes des admins ETIC (dépôt `etic-packages`), en **version exacte** dans
`frontend/package.json`, comme `etic-insa-auth` côté serveur (§5.1), dont `@etic-insa/auth` suit
le contrat. Une montée de version est une modification relue. Lancement, tests et **principes
d'interface** (R1 à R20, que suit toute page) : `frontend/README.md`.

- **La bibliothèque d'abord.** Tout ce qui est générique vient d'`@etic-insa/ui` ; le métier reste
  dans `src/components/`. Un composant générique qui manque, ou un défaut de la bibliothèque, se
  règle dans `etic-packages` (dépôt public : ni code métier, ni nom de client, ni URL interne, ni
  secret), jamais par une surcharge ici ; il n'est utilisable qu'une fois publié, car build, tests
  et CI installent le paquet npm. En `npm run dev` seulement, le plugin `eticPackagesSources`
  d'`@etic-insa/ui/vite` (`vite.config.ts`) sert à la place les sources du checkout local
  d'`etic-packages`, `@etic-insa/auth` compris (`frontend/README.md` § « Développement »).
- Arborescence de routes : `Root` (providers) → route publique `/login` (un échec du SSO y
  revient avec `?erreur=<code>`) →
  `ProtectedRoute` → `AccesAdmin` → `Layout` (coquille `AppShell` d'`@etic-insa/ui` et son
  `ErrorBoundary`, réinitialisé à chaque changement de route : une page qui plante garde la
  navigation) → pages ; l'adresse inconnue sous `AccesAdmin`, hors de la coquille. Connexion,
  profil, introuvable et attente de la session sont des écrans centrés de la bibliothèque, sans
  coquille.
- Pages : `/` mène à `/etudes` ; `/etudes/:id` (**lien profond de HUB-05**, ADM-05, ADM-06),
  dont les onglets ont chacun leur adresse (`/etudes/:id/documents`, `/phasage`, `/json` ;
  sans segment, l'aperçu), et `/etudes/:id/documents/nouveau` (génération, en étapes) ;
  `/documents` (explorateur ADM-01), `/incoherences` (§5.1.1), `/types-document` (ADM-03) et
  `/types-document/:id` (une page, un enregistrement : propriétés, template, avenants, balises),
  `/balises` (ADM-03, §15.15), `/parametres` (ADM-04) et ses sous-pages
  `/parametres/correspondance-hubspot` (§15.12 ; l'ancienne adresse `/correspondance-hubspot` y
  redirige) et `/parametres/prompts-ia` (§15.42), `/audit` (NFR-04), `/erreurs` (ADM-07 ; la
  navigation affiche le nombre d'erreurs ouvertes). Plus `/phasage/depot` (AUTH-09), **hors**
  `ProtectedRoute` : la page de dépôt n'a pas de session, son jeton fixe à lui seul l'étude et le
  membre ; elle lit d'abord le contexte de l'étude pour pré-remplir son champ, sans consommer le
  lien. Seule page embarquable, dans une fenêtre HubSpot (§5.2).
- **Coquille** (`app/Layout.tsx`) : `AppShell` en trois sections de navigation (travail courant,
  configuration, suivi), menu du compte (thème, déconnexion confirmée). Dans `Root`,
  `LienProvider` donne le lien du routeur aux composants de la bibliothèque (ils naviguent sans
  recharger la page) et `PorteeStockageLocal` range le stockage local (préférences de colonnes)
  par membre.
- **Thème** : celui du compte ETIC Members (`preferences.theme` : clair, sombre ou système),
  commun à toute la suite. `useThemeApplique` (`Root`) l'applique et le mémorise ;
  `theme-boot.js` d'`@etic-insa/ui`, copié dans `public/` par `npm run theme-boot` (avant `dev` et
  `build`, ignoré par git) et chargé par `index.html` avant le bundle, le peint dès la première
  image. La page de dépôt reste en clair, comme la fenêtre HubSpot qui l'affiche
  (`public/theme-depot.js`, `RacineDepot`).
- **Session côté navigateur : `@etic-insa/auth`**. `AuthProvider` (dans `Root`, sous
  le routeur) constate la session par `GET /api/v1/auth/me` et l'efface sur un 401 signalé ;
  `ProtectedRoute` est un `SessionRequise` à trois états (chargement, panne avec
  « Réessayer », absence de session → `/login` en mémorisant la page) ; `useAuth` donne `me`,
  `aPermission`, `estSuperadmin`, `seConnecter`, `changerDeCompte` (menu du compte : le choix se
  fait dans ETIC Members et ne vaut que pour ETIC Docs), `deconnecter`, `theme` et `changerTheme`
  (`PATCH /api/v1/auth/preferences`) ; `LoginPage` rédige l'échec du SSO par
  `lireErreurConnexion`.
- **Client HTTP unique** `api/client.ts` : `creerClientHttp` de la bibliothèque,
  `credentials: "include"` ; toute requête qui n'aboutit pas lève `ErreurApi { status, code,
  message, details }`, et un 401 est signalé à l'`AuthProvider` (`signalerNonAuthentifie`).
- Un hook TanStack Query par ressource (`useEtudes`, `useDocuments`…) au-dessus d'un module
  `api/*.ts`, servi par le `QueryClient` commun aux applications ETIC (`creerQueryClient`
  d'`@etic-insa/auth` : une nouvelle tentative, jamais sur un refus 4xx ; pas de relecture au
  retour sur l'onglet ; données fraîches 30 s ; mutations jamais rejouées).
- `AccesAdmin` (`SiPermission`) rend la page de profil (`ProfilPage` : identité, droits,
  déconnexion) à tout membre sans `eticdocs.manage`, quelle que soit l'URL (AUTH-08) : les pages
  n'ont **aucune** variante lecture seule ni garde de droit. **Cosmétique** : le serveur fait
  autorité.
- **Types dérivés de l'OpenAPI** : `npm run gen:api` interroge `create_app().openapi()` *sans
  démarrer de serveur* et produit `src/types/openapi.gen.ts`, **commité** ; `src/types/api.ts` est
  une façade qui ré-exporte sous des noms métier. La CI régénère et exige `git diff --exit-code`,
  puis le build du front (`tsc -b`) compile contre ce fichier — un champ Pydantic renommé devient
  une erreur de compilation, pas un `undefined` au runtime.
- **Listes paginées portées par l'URL** : page, taille, tri, filtres et recherche sont des
  paramètres d'adresse (`hooks/useParametresListe.ts`), si bien qu'une vue se partage, se
  recharge et survit au retour arrière. Tout changement autre que la page ramène en première
  page ; un tri inconnu de l'URL retombe sur le défaut au lieu de partir vers le serveur ; la
  recherche n'est recopiée dans l'URL qu'après une pause de frappe. La page précédente reste
  affichée jusqu'à l'arrivée de la suivante (`useListePaginee`).
- **Tiroirs pilotés par l'URL** : le détail d'un objet secondaire s'ouvre dans un tiroir à droite
  (`DetailSheet` de `@etic-insa/ui`), adressé par un paramètre (`?document=12`, `useDetailSheet`) ;
  un lien rouvre la même vue, et un objet introuvable ouvre le tiroir sur cet état au lieu d'être
  ignoré. Sur une liste paginée, le paramètre se déclare dans `useParametresListe` et
  `useTiroirListe` l'ouvre : « Réinitialiser les filtres » ne ferme pas le tiroir. Exception, le
  journal des erreurs, sur le modèle de celui d'ETIC Members : une erreur se déplie sous sa ligne
  (`dataTableExpandColumn`), sans paramètre d'URL, et les erreurs cochées se traitent ensemble.
- **Garde de saisie** : une page dont le formulaire est modifié retient la navigation qui le
  quitterait (`useUnsavedChangesGuard` d'`@etic-insa/ui` passé à `useBlocker`, qui n'existe que
  dans le data router, et `UnsavedChangesDialog`) et la fermeture de l'onglet ; tiroirs et
  dialogues retiennent aussi leur fermeture.
- État dégradé lisible partout (NFR-06) : `EmptyState`, `ErrorBanner` et `QueryBoundary` de
  `@etic-insa/ui`, sous un `ErrorBannerProvider masquerCode` à la racine (`Root`, `RacineDepot`)
  qui masque le code technique des erreurs (`decrireErreurDocs`, `src/lib/erreurs.ts`) — jamais
  d'écran vide, jamais de spinner infini.
- **Charte (CHA-01)** : thèmes clair et sombre d'`@etic-insa/ui`, neutres de la bibliothèque, un
  seul accent, l'orange HubSpot, posé en **un point unique** : `src/index.css`, seule feuille de
  l'application, par le contrat d'accent de la bibliothèque (`--primary`,
  `--primary-foreground`, `--primary-text`, `--ring`, en clair et en sombre). Les pages n'ont
  aucune couleur en dur : jetons de la bibliothèque seulement. Les **logos** (`src/assets/*.svg`)
  font exception : l'orange appartient à leur dessin, pas au thème. Critère vérifiable :
  `frontend/README.md` § « Charte ».
- **Marque** : `components/Logo.tsx` est le point unique d'emploi des logos. L'écran de connexion
  porte celui de l'association (`LogoEtic`, comme celui d'ETIC Members) ; partout ailleurs, c'est
  ETIC Docs qui parle (`LogoEticDocs` : colonne de navigation, page de profil).
  L'onglet du navigateur porte le logo d'ETIC Docs : `public/favicon.svg` est une copie à
  l'identique d'`assets/etic-docs.svg` — `index.html` le référence en dur avant le bundle, hors de
  portée d'un import. Le logo de l'app HubSpot,
  `hubspot-card/src/app/logo-etic-docs.png`, en est le rendu 512 × 512 (HubSpot refuse le SVG).
  Retoucher le logo, c'est donc toucher aux **trois** fichiers.
- **Cadrage : aucune marge dans le fichier.** Un `viewBox` épouse son dessin, la taille se règle
  en CSS. Les logos ETIC Docs sont mis au carré (l'onglet, les favoris et les tuiles d'écran
  d'accueil en ont besoin). Les dimensions
  intrinsèques passées à `<img>` dans `Logo.tsx` suivent ces `viewBox` : changer l'un sans l'autre
  déforme le logo.

## 9. Carte HubSpot (`hubspot-card/`)

Projet développeur HubSpot : `hsproject.json`, app privée (`src/app/app-hsmeta.json`, scopes de
**lecture**, et d'écriture des seuls montants, INT-02), UI Extension React sur la fiche **Transaction**, en **deux cartes**
(§6.1, §15.31) :

| Carte | `uid`, emplacement | Point d'entrée | Rôle |
|---|---|---|---|
| Carte d'étude | `etic_docs_carte_etude`, colonne du milieu (`crm.record.tab`) | `CarteEtude.tsx`, `milieu/` | Toutes les actions, en onglets |
| Aperçu des documents | `etic_docs_carte_transaction`, barre latérale droite (`crm.record.sidebar`) | `CarteResume.tsx`, `resume/` | Liste des documents, sans action (`GET /carte/resume`) |

L'aperçu garde l'`uid` de l'ancienne carte unique : il conserve son placement sur les fiches. Deux
cartes HubSpot ne communiquent pas : l'aperçu se lit à son ouverture, et n'affiche rien qui ne
vaudrait qu'après une action au milieu (ni incohérences, ni phasage). Une règle
`no-restricted-imports` d'`eslint.config.js` lui interdit d'importer le code des actions. Le code
partagé (`api/`, `hooks/`, `components/`) reste à la racine de `src/app/cards/`, avec un seul
`package.json` ; `contexte/` ne sert que la carte d'étude.

**Référence d'implémentation** : les exemples officiels HubSpot,
[github.com/HubSpot/ui-extensions-examples](https://github.com/HubSpot/ui-extensions-examples).
C'est la source à consulter **avant** d'inventer un motif. La correspondance exigence par exigence
est tenue dans `hubspot-card/README.md`. Les fichiers de configuration s'appellent `*-hsmeta.json` :
sur la plateforme 2026.03, un fichier dont le nom ne se termine pas ainsi n'est pas lu comme une
configuration de composant.

La carte d'étude a cinq onglets (§7.1) : **Documents**, **Intervenants**, **Contenu** (lecture
seule), **Phasage**, **Trésorerie**, sous un en-tête qui porte **« Rafraîchir la synchro »** (HUB-04), **« Ouvrir
l'admin »** (HUB-05, lien profond `ADMIN_BASE_URL/etudes/{id}`) et le bandeau des incohérences.
Chaque onglet a un emplacement d'actions, où chaque lot ajoute les siennes sans refonte (cahier
§7.3, §7.4). L'envoi en signature, sa relance et son annulation sont dans le menu « … » d'un
document, confirmés par une fenêtre, avec le suivi des signataires sous son statut (SIG-04, SIG-08,
SIG-09) ; l'admin porte les mêmes actions sur la ligne d'un document. Côté carte, un seul appel,
`api/client.ts::agirSignature(action, …)`.

Tous les appels passent par **`hubspot.fetch()`** vers `/api/v1/carte/*` (AUTH-03). **CHA-02** : la
carte n'utilise **que** des composants du SDK `@hubspot/ui-extensions` — pas de CSS maison, pas de
composant hors SDK.

Les réponses de la carte ont des schémas **propres** (`schemas/carte.py`), qui ne portent que ce
qu'elle lit : un JSON d'étude non conforme ne la fait donc pas échouer (seuls ses intervenants
lisibles sont servis). Chaque écriture rend le contexte complet, que la carte applique sans le
relire.

**Types dérivés de l'OpenAPI**, comme l'admin (§8) : `npm run gen:api` (depuis
`hubspot-card/src/app/cards/`) appelle `frontend/scripts/gen-api.mjs --carte`, qui restreint le
document aux routes `/api/v1/carte/*` et aux schémas qu'elles atteignent, puis écrit
`api/openapi.gen.ts` avec l'`openapi-typescript` de l'admin. Le fichier est **commité**, fait de
types seuls (effacés au build HubSpot), ignoré par eslint et prettier ; le job 2 de la CI le
régénère et refuse tout écart, `scripts/verifier.sh contrat` le régénère en local. `api/types.ts`
n'en donne que des alias, sous les noms qu'emploie la carte ; n'y sont écrits à la main que les
codes que l'OpenAPI ne décrit pas (`CODE_*`, `details.raison`, cibles, états d'analyse) et la
lecture défensive de l'enveloppe d'erreur. `tsc` vérifie donc chaque champ lu ;
`tests/test_contrat_carte.py` garde le reste : routes, paramètres et corps de `api/client.ts`
confrontés aux routes servies (et chaque route de carte servie appelée), type attendu par chaque
appel = schéma servi par sa route, fichier généré conforme aux routes et schémas servis, champ
servi lu par la carte, codes recopiés égaux à ceux du backend.

**Modules communs à la carte et à l'admin** : `src/app/cards/commun/`. Seul `src/` part chez
HubSpot, donc le code pur que les deux clients partagent vit dans la carte, et l'admin l'importe
par son chemin (`../../../hubspot-card/src/app/cards/commun/…`), sans copie. Un module de
`commun/` est du TypeScript pur, sans aucun import hors de `commun/` (règle d'`eslint.config.js`) :
ni React, ni SDK HubSpot, ni `@etic-insa/*`. Côté admin, Vite sert ce dossier
(`server.fs.allow`), son image le reçoit par le contexte de build nommé `carte-commun`
(`additional_contexts` de `docker-compose.yml`), et `scripts/verifier.sh` rejoue les tests et le
build de l'admin quand il change. Ses tests tournent avec ceux de la carte. Ce qui y vit est le
modèle, jamais l'écran : chaque client garde ses composants, et un adaptateur qui lit ses champs.

---

## 10. Audit, RGPD

```python
# services/audit.py
def enregistrer(db, *, acteur_type: str, acteur_id: str | None, action: str,
                cible_type: str, cible_id: str, details: dict | None = None,
                request: Request | None = None) -> None:
    """Append-only. flush sans commit : rejoint la transaction de l'appelant, donc une mutation
    annulée n'écrit pas d'entrée d'audit mensongère. Valeurs rédigées (secrets/jetons masqués),
    correlation_id capturé (NFR-08)."""
```

Vocabulaire d'action stable, **contraint** à l'écriture : `services/audit.py::ACTIONS_CONNUES`
fait foi, et `DATABASE.md` §4.7 l'énumère. Il n'est **pas recopié ici** : une liste recopiée à la
main est précisément ce que §13.1 met en garde de faire.
Le journal est **consultable** par un `manage` et **non modifiable via l'API** — garanti aussi au
niveau des droits PostgreSQL (`eticdocs_app` : `INSERT`/`SELECT` seuls sur `evenements_audit`,
`DATABASE.md` §9).

**RGPD (NFR-05)** : minimisation stricte. L'email de rapprochement n'est **ni persisté ni
journalisé** (query strings masquées, §3.4) ; les permissions ne sont pas stockées. Procédure
d'effacement — qui commence dans HubSpot, source du bloc Personnes — et données conservées malgré
elle (journal d'audit, journaux, dumps) : `DATABASE.md` §10.

---

## 11. Tests et CI

**Backend** — `pytest`, `TestClient`, **SQLite en mémoire** + `AUTH_MODE=mock` : aucun Postgres
nécessaire. `tests/__init__.py` pose l'environnement **avant** tout import de `app.*` (moteur et
singleton de settings capturés à l'import ; un paquet s'initialise avant ses modules, ce que ruff ne
peut pas réordonner). `conftest.py` construit l'app et ouvre son `TestClient` (donc son `lifespan`)
**une fois par session** ; la fixture `client` rejoue `check_startup_configuration` à chaque test,
vide les cookies et ferme les pools HTTP sortants. **Identité de l'admin** : `etic_auth` n'a aucun
mode « mock » ; le `conftest` pose, par `dependency_overrides` seulement, une dérogation sur
`get_principal` qui lit les en-têtes `X-Mock-*` de la requête (`entetes_manage`…), sinon la vraie
session. Les tests de la session elle-même (`/auth/*`, liage) passent par un ETIC Members simulé
au niveau HTTP (fixture `sso`) : connexion, callback, introspection, rafraîchissement réels.
Entre chaque test, il vide les tables et purge les
**états globaux** (cache de settings, caches d'introspection, de droits et des intégrations,
compteurs de la limitation de débit, doubles des fournisseurs) : tout état global d'un module a sa
fonction de purge, appelée là. Les tests qui lisent les sources du front ou de la carte portent le
marqueur `croise` (`tests/test_marqueur_croise.py`) : `scripts/verifier.sh` ne rejoue qu'eux quand
seuls le front ou la carte changent.

Des **fabriques** en fixtures (`make_etude`, `make_document`, `make_type_document` — types libres
seulement, il refuse un code de nature —, `type_reference` — un type de référence semé, modifié par
attribut —, `principal_manage`, `principal_write`, `principal_read`, `entetes_carte`) : un test
lisible ne construit pas ses lignes à la main. La suite, sans seed (`create_all`), sème les types
de référence par la fixture `types_reference`. L'étude et le CRM de test communs (`etude`,
`hubspot`) sont des fixtures de `conftest.py` qu'un module redéclare s'il lui en faut d'autres.
Une aide utile à plusieurs modules vit dans `tests/aides.py` (ou `tests/aides_generation.py` pour
les suites de génération), jamais recopiée d'un module à l'autre.

Les appels externes sont mockés avec `respx` — **aucun test ne sort sur le réseau** ; le SDK
Anthropic, hors de ce filet, est simulé au niveau de son client (§6). Les routes HubSpot simulées
n'acceptent que leur chemin exact (celui des associations prolonge celui de la transaction). Les
planificateurs de `services/rendus/` ont leurs suites, `tests/test_rendus_*.py`, nommées par
exigence (`test_gen11_…`) : fonctions pures, ni fixture, ni mock — sauf les exécuteurs Docs et
Slides, joués sur le modèle en mémoire du faux service et relus structurés ; la génération composée
se joue aussi de bout en bout (`tests/test_generation_composee*.py`). Les tests visent la **couche
service et l'API**, pas les détails d'implémentation.

Couverture minimale exigée : MET-13/14 (extraction du numéro), MET-03 (mapping des rôles),
MET-06/07 (validation et recalcul du JSON), DATA-03 (transitions de statut), AUTH-01/02/08
(401 sans session, 403 en `read` sur toute route de l'admin), AUTH-03 (signature altérée → 401,
valide → traitement), AUTH-04 (rapprochement à la première requête), NFR-04 (une entrée d'audit
exacte par action), NFR-06 (service externe indisponible → état dégradé, aucune écriture partielle),
INT-06 (abstraction signature avec l'implémentation factice), INT-08 (abstraction IA avec
l'implémentation factice) et PHA-02 (extraction complète sans manque, extraction lacunaire sans
valeur inventée, résultat hors schéma rejeté), `/api/health` à son chemin public.

**Frontend** — `vitest` sur les utilitaires, hooks et composants — environnement `node` pour la
logique pure (`*.test.ts`), `happy-dom` pour les composants et les rares utilitaires qui lisent le
navigateur, avec les aides de test d'`@etic-insa/ui/test` (`src/test/setup.ts`) —, `oxlint`,
`tsc -b`. Harnais et conventions : `frontend/README.md` § « Tests ».

**Parité des copies d'une formule** — la formule des frais, recopiée pour l'aperçu par l'admin et
la carte, se rejoue sur un seul jeu de cas aux attendus du serveur, `backend/tests/parite_frais.json`
(pytest, `frontend/src/lib/frais.test.ts`, `hooks/useFrais.test.ts` de la carte), arrondi au
centime compris (`core/typographie.au_centime` et ses deux copies).

**Carte HubSpot** — `vitest` et l'exécuteur du SDK : `hubspot-card/README.md` § « Tests de la
carte ».

**CI (GitHub Actions)** — sept jobs dont tout échec rend le run rouge (DEP-02 ; liste en tête de
`.github/workflows/ci.yml`). Le backend s'y installe par l'action composite
`.github/actions/installer-backend` (`uv sync --locked`, uv à la version de `backend/Dockerfile`) :
1. `ruff check` + `ruff format --check` + `pytest -n auto` ;
2. **contrat d'API** : régénération de `openapi.gen.ts` + `git diff --exit-code` — la compilation
   contre ce fichier est celle du build du job 4 (`tsc -b`) ;
3. **vulnérabilités**, une étape par arbre, chacune jouée même si une autre échoue — `npm audit
   --audit-level=high` du front et de la carte, `pip-audit --strict` de `backend/uv.lock` exporté
   sans le paquet local (absent de PyPI) ; job joué aussi chaque matin sur `main`, avec le
   job 6 — toute exception documentée en commentaire avec sa justification d'atteignabilité ;
   3 bis. **carte HubSpot** : `npm ci`, `lint`, `typecheck`, `format:check`, `vitest` ;
4. **front admin** : `oxlint`, `vitest`, puis `npm run build` (`tsc -b` + `vite build`, la commande
   même du `Dockerfile`) ;
5. **migrations** : sur un service `postgres:18` (majeure d'ETIC Data) provisionné comme ETIC Data
   (propriétaire non superutilisateur, rôle `eticdocs_app` créé d'avance), `alembic upgrade head`,
   comparaison du catalogue aux modèles dans les deux sens, index en SQL brut, tentative réelle
   d'`UPDATE`/`DELETE`/`TRUNCATE` sur `evenements_audit` avec le rôle applicatif (doit échouer),
   seed deux fois, `alembic downgrade base` (schéma vide exigé), puis `upgrade head` et contrôles
   rejoués (`.github/scripts/migrations_postgres.py`) ;
6. **images Docker** : build des deux images aux contextes de `docker-compose.yml`, sans cache ni
   publication, **scan Trivy** (failles HIGH et CRITICAL qui ont un correctif, Trivy épinglé par
   digest) et **cycles de vie** des images de base (pourquoi : `EXPLOITATION.md` §5), puis
   démarrage des deux conteneurs — le backend contre un `postgres:18` provisionné comme au job 5
   (son entrypoint migre et seede, le lifespan contrôle la configuration) et sonde de `/api/health`,
   le frontend, sonde de `/healthz`, refus de `/api/…` et de `/health` (`404` JSON de codes
   distincts, `EXPLOITATION.md` §1, pas l'admin) et repli SPA. Seul job qui exerce les images : une montée d'image de base
   échappe aux autres. Joué aussi chaque matin sur `main`, sur les images de base du jour.

Chaque job a un `timeout-minutes` ; dans un job à plusieurs contrôles, chacun tourne dès que
l'installation a réussi. Sur `main`, un groupe de concurrence par commit : aucun run n'en annule un
autre. Aucune règle GitHub n'impose le verdict, et aucune n'est prévue : il ne conditionne pas
le déploiement, par choix (`EXPLOITATION.md` §4, action 12).

## 12. Déploiement

Stack Compose en projet Dokploy, base sur **ETIC Data** (instance PostgreSQL mutualisée du VPS,
`docs/etic-data/README.md`, cahier §10.1), réseau, routage par le Traefik de Dokploy (la stack
n'embarque pas son propre reverse proxy, DEP-01), migrations et seed au démarrage d'`api`, limites
de ressources (risque 14.5) : `EXPLOITATION.md` §1 ; images construites sans cache sur les bases
du jour : §5. Mutualiser l'instance, c'est aussi mutualiser les sauvegardes — ne pas maintenir un
dispositif parallèle est une exigence, pas un raccourci ; la restauration est **testée avant mise
en production** (DEP-03, `EXPLOITATION.md` §3).

Ce que le code en attend :

- **Traefik écrase `X-Forwarded-Proto` et `X-Forwarded-Host`** : la signature HubSpot v3 porte
  sur l'URL publique, et des en-têtes simplement relayés seraient forgeables, donc la vérification
  contournable (AUTH-03, NFR-01).
- Configuration du front à l'exécution via `window.__ENV__`, écrit par l'entrypoint nginx : la
  **même image** sert dev, staging et prod.

**Contrainte : un seul worker uvicorn** (`backend/Dockerfile`, sans `--workers`). Plusieurs états
vivent en mémoire du processus et ne sont justes que s'il est unique :

- les verrous de rafraîchissement de session (`etic_auth`) — sans eux, deux workers rejouent le
  même jeton de rotation, à usage unique, et ETIC Members révoque toute la chaîne ;
- les caches d'introspection et de droits, avec leurs appels en vol (`etic_auth`), et le cache des
  officiers (`integrations/annuaire.py`) — dupliqués, ils
  multiplient les appels amont sans rien casser ;
- les compteurs de la limitation de débit — répartis sur N workers, chaque plafond est multiplié
  par N ;
- les analyses de phasage `en_cours` (`services/analyse_phasage.py`) : leur tâche de fond vit dans
  le processus, et le `lifespan` ferme au démarrage **toutes** les lignes `en_cours`, tenues pour
  orphelines. Un second worker, ou un déploiement qui démarre le nouveau conteneur avant d'arrêter
  l'ancien, ferait échouer les analyses en vol de l'autre processus. Une ligne `en_cours` restée
  sans tâche hors redémarrage est fermée à la lecture de l'état au-delà de `DUREE_MAX_EN_COURS`
  (échéance de l'appel au fournisseur d'IA plus une marge pour le Drive et HubSpot) ;
- le balayage des envois en signature (`services/signature/suivi.py`) : une seule boucle.

Passer à plusieurs workers ou réplicas exige d'abord de déplacer ces états dans un stockage partagé
(PostgreSQL, ou un Redis à ajouter) — à défaut, une affinité de session ne couvre que les verrous,
pas les plafonds.

---

## 13. Règles de maintenance de ce document

- Un module, une convention ou une route décrits ici qui changent mettent à jour ce document dans
  le même commit.
- Une migration qui change le schéma met à jour `DATABASE.md` dans le même commit.
- Un changement de contrat externe met à jour `INTEGRATIONS.md` dans le même commit.
- Les commentaires du code expliquent le **pourquoi**, surtout devant un contournement ou un
  compromis assumé — le **quoi** se lit dans le code.

Ces règles valent pour `ARCHITECTURE.md`, `DATABASE.md`, `INTEGRATIONS.md`, `EXPLOITATION.md`,
`README.md` et `hubspot-card/README.md`. Elles disent ce qu'on **n'y écrit pas** :

- **Ni date ni historique.** Le document décrit l'état présent. « Livré le », « depuis le »,
  « ajouté au Lot 2 », une section « Historique » : c'est le rôle de `git log` et des docstrings de
  migration. Le cahier non plus, décisions comprises : une décision qui change est réécrite.
- **Ni inventaire de symboles, ni paraphrase du code.** Un module se décrit par son rôle, ses
  points d'entrée et ses règles non évidentes ; la liste de ses fonctions, constantes et
  paramètres se lit dans le code. On garde le **pourquoi**, les invariants et les pièges qu'une
  lecture du code ne révèle pas.
- **Une seule source par fait.** Chaque sujet a un document propriétaire : exigences et décisions,
  le cahier ; code, couches et routes, ce document ; tables et migrations, `DATABASE.md` ; contrats
  externes, `INTEGRATIONS.md` ; déploiement et exploitation, `EXPLOITATION.md` ; carte,
  `hubspot-card/README.md`. Ailleurs, une phrase de contexte au plus et un renvoi `fichier §x.y`.
- **Numérotation stable.** Une section renvoyée depuis un autre document ou le code n'est ni
  renumérotée ni supprimée sans mettre à jour ses renvois.

### 13.1 Invariants — à ne pas casser

Vérifiés dans le code par l'audit du socle et son contre-audit. Un changement qui en dégrade un est
une régression, même s'il ferme un autre point.

- **Signature HubSpot** : HMAC-SHA256 sur `méthode + URI + corps + horodatage`, comparaison à temps
  constant, fenêtre symétrique de 300 s, vérifiée **avant** tout traitement métier, sans variable
  de contournement, et non court-circuitée par `AUTH_MODE=mock`.
- **RBAC de l'admin** : toute écriture porte `require_permission("eticdocs.manage")`, jamais de
  contrôle « à la main » dans un handler ; l'UI masque les actions d'écriture page par page.
- **JSON d'étude** : schéma Pydantic versionné (payload et colonne), recalcul des champs calculés
  dans un `model_validator` que rien ne contourne, `extra="forbid"` sur les personnes.
- **Numéro d'étude** : dérivé par une **fonction unique**, prouvé par un test AST.
- **Mapping des rôles HubSpot** : un seul module, sur les libellés **affichés** que l'API sert ;
  test AST contre tout libellé comparé ailleurs et contre tout nom interne, partout.
- **Journal d'audit** : immuable deux fois (aucune route non-`GET` + `REVOKE` PostgreSQL), secrets
  rédigés récursivement, `flush` sans `commit`, vocabulaire d'action contraint.
- **Intégrations** : aucun client HTTP créé hors de `integrations/base.py` ; timeout non
  désactivable, retries bornés (backoff, jitter, `Retry-After`), jamais sur 4xx.
- **Signature électronique** : le métier ne connaît que l'interface neutre
  (`integrations/signature/base.py`) ; le client LiveConsent n'est choisi que par la fabrique du
  paquet, selon `SIGNATURE_FOURNISSEUR`, et aucun service ne l'importe.
- **Anti-rejeu de la carte (NFR-09)** : toute route d'écriture de la carte passe par
  `get_principal_carte_action`, qui consomme l'empreinte de la signature avant tout traitement
  métier ; un contrôle structurel vérifie qu'aucune n'y échappe.
- **Fournisseur d'IA** : aucun appel à Anthropic hors de `integrations/ia/claude.py` ; rien que le
  PDF, le contexte complémentaire et le résultat précédent n'entre dans la requête (INT-09, NFR-05).
- **Contrat d'API** : `openapi.gen.ts` dérivé de l'OpenAPI et vérifié par la CI.
- **UI** : aucun code d'exigence (`AUTH-03`, `§5.2`…) affiché, ni dans l'admin ni dans la carte.
- **Leçon de méthode** : des suites vertes ont coexisté avec des fonctionnalités inopérantes. Un
  test de contrat ou de site d'appel lit la **source réelle** (types de la carte, constantes
  d'action), jamais une liste recopiée à la main.
