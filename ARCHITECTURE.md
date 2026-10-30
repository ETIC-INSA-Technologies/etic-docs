# ARCHITECTURE.md — Contrat d'implémentation ETIC Docs

> **Document vivant et contraignant.** Il fixe le **comment** : couches, conventions, noms de
> modules et signatures des seams partagés. Le **quoi** et le **pourquoi** sont dans
> `CAHIER_DES_CHARGES.md` (source de vérité fonctionnelle, numérotation `§X.Y` stable) ; le schéma
> de la base est dans `DATABASE.md` ; les contrats des services externes dans `INTEGRATIONS.md`.
>
> Ce document est le **contrat que tous les contributeurs — agents comme humains — respectent**.
> Un module qui expose un symbole listé ici ne le renomme pas sans mettre à jour ce document dans
> le même commit.

| Question | Source de vérité |
|---|---|
| Besoins, règles métier, critères d'acceptation | `CAHIER_DES_CHARGES.md` |
| Schéma de la base (colonnes, index, ERD) | `DATABASE.md` |
| Contrat exact de l'API | OpenAPI — `/docs` (hors production) |
| Intégrations externes (HubSpot, Drive, ETIC Members, Anthropic, LiveConsent) | `INTEGRATIONS.md` |
| Variables d'environnement | `.env.example` |
| Installation, développement | `README.md` |
| Déploiement, sauvegarde, restauration, configuration hors dépôt | `EXPLOITATION.md` |

Référence d'inspiration : `docs/etic-members/ARCHITECTURE_REFERENCE.md`. **Règle d'or** : reprendre
l'architecture, **ne jamais dupliquer le domaine d'ETIC Members** (membres, groupes, permissions,
mandats). Aucune `DATABASE_URL` vers ETIC Members, aucune table miroir : uniquement l'API externe.

---

## 1. Périmètre livré (Lots 1 et 2)

Le **socle** (Lot 1) et la **production documentaire** (Lot 2 — documents d'étude et intervenants,
génération, analyse du phasage technique) sont livrés : tout le transverse est réel et testé, et
les règles métier des deux lots le sont aussi. **Aucun endpoint ne répond `501`** : la création
d'une étude, dernier stub du socle, est livrée depuis que §15.6 est tranchée (cahier §5.1.1). Ce
document décrit le code livré, et s'étendra avec lui — le Lot 3 (cahier §3.4) n'est pas spécifié.

Ce qui **reste** n'est pas du code : ce sont les **recettes de bout en bout** (cahier §13.2 et
§13.4), à jouer sur le portail HubSpot, le Drive et l'API Anthropic réels. La liste de ce qu'aucun
test ne peut constater — activation des API Google Docs et Slides dans le projet Cloud, conditions
de traitement des données par Anthropic, classement « sensible » des propriétés de contact — est
tenue dans `INTEGRATIONS.md` §7, et la liste de ce qui reste à faire dans `README.md` § « État ».

Toutes les questions du cahier (§15) sont tranchées depuis le 2026-09-18, et celles qui portaient
sur du code déjà livré au Lot 1 sont **appliquées** : le statut à l'import est choisi obligatoirement
par l'utilisateur, le paramètre qui en tenait le défaut a disparu (ADM-02, cahier §8.2, migration
`0009`) ; les frais de gestion et l'éco-participation sont des **montants** négociés au cas par cas,
le JSON d'étude ne porte plus de bloc `taux` (décision §15.8 amendée le 2026-09-23, JSON v2,
migration `0010`) ; la resynchronisation écrit les blocs de provenance HubSpot — bloc Personnes,
identité de l'étude, montants et dates de la transaction (cahier §5.4) — et **préserve** les blocs
qui ne viennent pas d'elle : phases, livrables, objectifs et limites, écrits par l'application d'une
analyse de phasage (PHA-06), et taux de rétribution, écrits par la fenêtre « Rétribution » de la
carte (GEN-08). L'édition du JSON par un administrateur reste **libre**, avec contrôle
d'incohérence à la confirmation (MET-17).

| Zone | État du code livré |
|---|---|
| `core/*`, `models/*`, `alembic/*`, seed | **Réel** — l'application démarre, migre, seede |
| `auth/*` (SSO, introspection, garde de permission, signature HubSpot, liaison de compte) | **Réel** — AUTH-01 à AUTH-06 |
| `integrations/*` (HubSpot, Drive, annuaire, signature : abstraction et client LiveConsent) | **Réel** — clients avec timeouts/retries, INT-01/03/04/05/06, AUTH-07 ; client LiveConsent testé sur l'API simulée, appelé par `services/signature/` (Lot 3), recette réelle à jouer (§13.5 du cahier) |
| `services/numero_etude.py` (MET-13/14) | **Réel + testé** — la convention cadre et le numéro d'un BC déjà dérivé (`41171` → `3985/BC1` dans une référence) se lisent par `core/references.reference_etude` (§15.29) |
| `services/roles_hubspot.py` (MET-03) | **Réel + testé** |
| `services/statuts_document.py` (DATA-03) | **Réel + testé** — deux voies (`DATABASE.md` §6) : `TRANSITIONS`, la voie manuelle (`verifier_transition`, `brouillon → envoye → signe`, sans retour) ; `TRANSITIONS_SIGNATURE`, la voie automatique de la signature électronique (`brouillon → envoye` à l'envoi, puis `envoye → signe | brouillon`) ; `VOIE_MANUELLE` / `VOIE_SIGNATURE`, `transition_autorisee(*, depuis, vers, voie)` (sans lever — la clôture d'un dossier, `services/signature/suivi.py::clore`, constate une transition qui n'a plus lieu d'être) ; **une seule écriture**, `appliquer(db, *, document_id, depuis, vers, voie, horodatage=None)` — vérification dans la table de la voie, `UPDATE` conditionnel sur `depuis`, `signe_le`, `False` si aucune ligne n'a changé (l'appelant refuse avec son message) —, utilisée par `documents.changer_statut`, `signature/envoi.py` et `signature/suivi.py` ; `transitions_possibles(depuis, *, en_signature)` — vide pendant un envoi ouvert (SIG-10), lue par la sortie admin et par `verifier_transition`. `signe_le(statut, horodatage=None)` : date réelle du fournisseur (instant de la dernière signature, `suivi.horodatage_signature`) en date de Paris (`core/horloge.date_a_paris`), sinon la présomption du jour (§15.16) |
| `models/dossier_signature.py` — table `dossiers_signature` (Lot 3, `DATABASE.md` §4.20, `0038`) | **Réel + testé** — `DossierSignature` ; `STATUTS_DOSSIER_SIGNATURE` (lus sur `integrations/signature/base.py::StatutSignature`), `STATUT_DOSSIER_OUVERT` (`envoye`), `STATUTS_DOSSIER_TERMINES`, `INDEX_DOSSIER_OUVERT` (`uq_dossiers_signature_ouvert`, un dossier ouvert par document), `DELAI_REPRISE_ENVOI` (10 min) et `envoi_interrompu(statut, dossier_externe_id, envoye_le)` / `DossierSignature.envoi_interrompu` (ouvert, sans identifiant externe, au-delà du délai). Garde-fous dans `services/documents.py` (`document_en_signature`, `409 signature_en_cours`) ; service d'envoi, rappel et balayage à venir |
| `services/audit.py` (NFR-04) | **Réel** |
| `schemas/etude_json/` (MET-06/07/11) | **Réel + testé** — validation, recalcul, versionnement. Depuis le 2026-10-19, en v4 : `Phase.offerte` / `optionnelle` (exclusives) et `Phase.facturee` ; `Livrable.phase` et `Livrable.id` (`MOTIF_ID_LIVRABLE`, jamais attribué par le schéma) ; `ElementClient` ne dérive plus de `Livrable`, et porte depuis le 2026-10-20 `phases` (numéros, vide par défaut : GEN-16) ; `Totaux.nb_jeh_factures` ; bloc `Acompte` (GEN-18) ; numéros de phase et identifiants de livrable uniques. Bornes et invariants partagés avec les saisies refusées en amont (`schemas/corrections.py`, `schemas/extraction_phasage.py`) : `LONGUEUR_MAX_COURTE`, `LONGUEUR_MAX_TEXTE`, `verifier_phase` (ni offerte et optionnelle à la fois, semaines données ensemble et dans l'ordre). Le refus `json_schema_invalid` (422) n'a qu'un fabricant, `erreur_schema` (et `MESSAGE_JSON_INVALIDE`), que reprend `etudes_json` pour un identifiant de livrable inconnu. `appliquer_calculs` : l'optionnelle hors de tout total, l'offerte dans les JEH, pas dans `prix_total` (GEN-16, §15.17). `Phase.intervenants` passe par `intervenants_ecrits` (décision du 2026-10-21) : un intervenant à 0 JEH ne s'écrit pas, quelle que soit l'écriture (application d'une analyse, correction, édition) — sauf d'une répartition fausse (somme ou doublon), gardée telle quelle pour que `repartition_jeh_phase` la signale ; « juste » est **le** prédicat `repartition_juste(nb_jeh, intervenants)`, partagé avec le refus d'une saisie (`phasage_resultat.erreurs_repartition`) ; `sans_intervenant_a_zero` est le filtre seul |
| `services/parametres.py` (ADM-04), `services/export_json.py` (MET-12) | **Réel** — accesseurs typés `pourcentage_*_defaut` (frais, acompte : `pourcentage_acompte_defaut`, de 1 à 99 au centième, `pourcentage_acompte_valide` sur `schemas/etude_json/v4.py::pourcentage_acompte_admis` — la plage unique de l'acompte), `duree_recette_intermediaire_semaines` et `duree_recette_finale_semaines` (GEN-13, 1 et 2 semaines, migration `0031` depuis la durée unique), `delai_validite_proposition_jours` (30 jours), `modele_ia`, `effort_ia` (`EFFORTS_IA`, `low` par défaut), `cle_api_ia` ; `valeurs(db, cles)` lit plusieurs clés en **une** requête (`WHERE cle IN`, relue à chaque appel, sans cache), que les accès typés reprennent par `lus=` — la préparation d'une génération lit ainsi `CLES_GENERATION` (durées de recette, délai de validité, acompte), `etudes_json.pourcentages_defauts` ses deux pourcentages |
| `core/natures.py` — registre des natures (MET-04 amendée, §15.19) | **Réel + testé** — **seul** endroit du code qui connaît une nature : `DefinitionNature` (dataclass figée : `code`, `libelle` par défaut, `famille`, `role_destinataire`, `cible`, `accepte_avenants`, `avenant_de`, `demande_acompte` — PC, CE, BC et BCRE, GEN-18, la PC depuis le 2026-10-20, cahier §15.25, le BC Rectificatif §15.27 —, `modification` — `MODIFICATION_AVENANT` (CEAV, CCAV, BCAV, RMAV), `MODIFICATION_RECTIFICATIF` (BCRE), `MODIFICATION_RUPTURE` (CERU, BCRU, RMRU), lu par `modification(nature)` pour la citation du contrat, §15.27 ; leur sigle, `SIGLES_MODIFICATION` (`AV`, `RE`, `RU`, §15.29) —, `numero_intervenant` — le RM porte le numéro de son intervenant, lu par `porte_numero_intervenant(nature)`, §15.29 —, et `nature_signable(nature)` — déduit de la famille de la nature : toutes celles des familles contractuel et intervenant, pas la PC, faux pour un type libre (Lot 3, décision du 2026-10-29)), `NATURES` (les seize, par code — un code réservé est `code in NATURES`), `CODES_NATURE` ; `definition(nature)` — la `DefinitionNature`, `None` pour un type libre, seule lecture du registre par les fonctions qui suivent et par `references.code_affiche` ; `CIBLE_ETUDE` / `CIBLE_INTERVENANT` / `CIBLE_LIVRABLE` ; `cible(nature=, famille=)` — celle de la nature, sinon `intervenant` pour la famille du même nom, `etude` pour toute autre —, **la** règle de MET-16, appliquée par la seule propriété `TypeDocument.cible` (servie telle quelle par `TypeDocumentOut.cible`) ; documents, avenants, balises et carte testent `type.cible == CIBLE_INTERVENANT` ; `demande_acompte(nature)` — lu par `TypeDocument.demande_acompte`, qui décide la demande `acompte` de l'aperçu (GEN-18) ; `DefinitionNature.corrections` et `listes_corrigees(nature)` — `LISTE_PHASES`, `LISTE_LIVRABLES`, `LISTE_ELEMENTS_CLIENT` : PC, CE, BC, BCRE les trois, PVF les livrables (GEN-17, tableau de §5.7), lu par `generation/demandes.corrections` et `generation/correction` |
| `core/references.py` — références et noms des documents (§15.29) | **Réel + testé** (`tests/test_nommage.py`) — module **pur** : `Designation` (code, nature, numéro d'intervenant, numéro de livrable, rang, désignation d'origine) ; `reference(designation, numero=, type_contrat=)` — `<étude>/<document>/<modification>` : `3732/CE/AV1`, `3732/RM2/RU`, `3985/BC1/RE1`, l'étude d'un BC étant `3985/BC1` et le BC cette étude même —, `bloc_nom(designation)` (`CE AV1`, `RM2`, `PVFR L2`), `reference_etude`, `reference_contrat`, `reference_convention_cadre` (`3985/CC` pour la CC et ses BC, `None` sous une CE), `reference_modification`, `reference_rm`, `piece_validation`, `suffixe_modification` ; `code_affiche(code, nature)` (`CE AV` pour CEAV, tout autre code tel quel), lu par `TypeDocument.code_affiche` et servi par `TypeDocumentOut`, `TypeAvenantOut`, `TypeGenerableOut` (`code_affiche`), `DocumentGestionOut`, `DocumentCarteOut`, `ApercuGenerationOut` (`type_code_affiche`) |
| `services/nommage.py` — numéro d'intervenant (§15.29) | **Réel + testé** — `numero_existant(db, etude_id, contact)`, `numero_intervenant(db, etude_id=, type_document=, hubspot_contact_id=)` (le sien, sinon le suivant de l'étude pour un RM), `attribuer(db, document, type_document, attendu=)` — pose `documents.numero_intervenant` d'un RM sous verrou de l'étude, à la génération (`409 numero_intervenant_concurrent` si le numéro imprimé a été pris) comme à l'import —, `designation(document)` d'un document d'origine, `designation_document(type_document, *, code, numero_intervenant, numero_livrable, rang, parent)` — seule construction de la désignation, partagée par la génération et l'aperçu —, `bloc_affiche(document, *, rang, numero_livrable)` — le bloc de son nom de fichier (`references.bloc_nom` : `RM2`, `CE AV1`, `PVFR L2`), servi par l'aperçu de la carte |
| `services/types_document.py` — CRUD référentiel (ADM-03) | **Réel + testé** — archivage (`archive`), suppression refusée tant qu'un document utilise le type, et toujours pour un **type de référence** (`409 type_reference`) ; famille d'un type de référence figée (`409 famille_type_reference`) ; code d'une nature refusé à un type libre (`409 code_reserve`), code hors format refusé par le schéma (2 à 6 lettres ou chiffres, `422 code_invalide`, §15.29) ; `template_pour(type, type_contrat)` → `TemplateRetenu(file_id, type_contrat)` ou `None` — template du type de contrat de l'étude s'il existe (`type_contrat` retenu), sinon celui du type (`type_contrat=None`) (MET-04 amendée) — et `est_proposable(type, type_contrat=None)`, **le** prédicat « générable » (non archivé, pas une facture, doté d'un template qui s'applique ; sans type de contrat, un template quelconque), lu par la génération, les avenants, `TypeDocumentOut.generable` et `TypeDocumentOut.contrats_generables` (contrat par contrat) ; `refuser_sans_template(type, type_contrat)`, la garde `409 template_absent` de la génération ; `obtenir` charge les templates par contrat avec le type ; templates par contrat écrits par `modifier` (`templates_contrat`, vérifiés dans Drive comme le template du type) ; `journaliser` (`type.modification`) ; `remplacer_balises` (choix des balises employées, remplacement intégral ; balise d'intervenant sur un type qui n'a pas l'intervenant pour cible refusée, `balises_hors_famille`) et son contrôle, `refuser_inemployables(type, balises)` (`422` sur `balise_ids` : hors famille, hors livrable, hors avenant), partagé avec l'import des balises de référence ; `remplit_intervenant(cible, source)` / `cles_hors_cible`, `remplit_livrable` / `cles_hors_livrable` (balise `livrable.*` hors cible livrable : `422 balises_hors_livrable`, MET-20) et `est_type_avenant` / `remplit_avenant` / `cles_hors_avenant` / `refuser_avenants_perdus`, **les** deux règles « une balise d'intervenant ne se remplit que sur un document intervenant, une balise d'avenant (`avenant.*`) que sur un avenant », lues au rattachement, au changement de famille ou de place parmi les avenants d'un type (`avenants.configurer_avenants`, `409 balises_hors_avenant`), à la suppression d'un type d'origine et au changement de source d'une balise ; `template_remplissable(type, type_contrat=)` (template retenu présent, hors corbeille, Docs ou Slides — `template_absent`, `template_introuvable`, `template_non_remplissable`), **la** lecture d'un template partagée par la génération et le contrôle de l'écran ; `examiner_template` → `TemplateExamine(fichier, formes, rendus, constats)` (template lu **une fois**, entier — `DocsSlidesClient.lire_entier` — ; balises **ordinaires** relevées dans son texte, `resolution_balises.formes_du_texte` ; un Google Docs dont le texte annonce des marqueurs — `rendus.marqueurs.porte_des_marqueurs` — est analysé sur la structure de la même réponse, un Google Slides l'est toujours — ses directives sont dans les notes —, leurs directives et balises d'élément composées sortent des balises ordinaires, les balises de leurs conditions `is` y entrent ; analyse **en cache par processus**, `_cache_templates`, clé `file_id|version|type MIME|cible`, `TTL_CACHE_TEMPLATES_SECONDES` 5 min, `TAILLE_CACHE_TEMPLATES` 64 entrées, purgé entre deux tests par `vider_cache_templates` : un template inchangé ne coûte que son `files.get`, un fichier sans version n'est pas mis en cache, et l'examen rendu est une copie — fichier du `files.get` courant, balises dans un dictionnaire neuf) ; `analyser_structure(client, file_id, mime_type, cible)` (structure d'un fichier lue sous masque puis analysée : la copie, avant sa composition) ; `lire_template` (génération : triplet fichier, formes, `AnalyseDocs \| AnalysePresentation \| None`, `409 template_mal_forme` avec `constats` avant toute copie — `refus_template_mal_forme`) ; `controler_template` (écran : clés ordinaires et constats, sans refus) ; `balises_du_type(db, type)` (balises d'un type déjà chargé, sans leurs types : la lecture de la génération, `lister_balises` restant celle de l'écran) |
| `services/balises.py` — référentiel des balises (ADM-03, décision §15.15) | **Réel + testé** (`tests/test_balises.py`) — `lister`, `obtenir`, `sources` (provenances, catalogue des données préparées, formats d'une propriété du portail), `proprietes_hubspot(provenance)` (propriétés du portail lues à chaque appel, masquées écartées, triées par libellé), `creer` / `modifier` / `supprimer`, journalisés `balise.*` ; `normaliser`, `verifier_sur_le_portail` et `ajouter` (insertion sans journal), les étapes de `creer`, partagées avec l'import des balises de référence ; `definitions_du_portail(objets, hubspot=)` lit les définitions de plusieurs objets ensemble (`None` pour un objet injoignable, journalisé), que `verifier_sur_le_portail(..., definitions=)` reprend sans relire — l'admin, sans elles, lit le portail à chaque vérification. Source vérifiée **à l'enregistrement** : catalogue, ou propriété présente sur le portail (`422 propriete_inconnue`) — HubSpot injoignable : acceptée sur la forme du nom et journalisée ; balise employée hors famille `intervenant` qui passerait à une source intervenant : `409 balise_employee_hors_famille`, ou au document d'origine d'un avenant alors qu'un type non-avenant l'emploie, `409 balise_employee_hors_avenant`, ou au livrable désigné alors qu'un type d'une autre cible l'emploie, `409 balise_employee_hors_livrable` (MET-20) ; suppression qui retire la balise de ses types et les nomme dans l'audit. Aucune balise semée |
| `services/import_balises.py` — import des balises de référence (ADM-03, §15.15) | **Réel + testé** (`tests/test_import_balises.py`) — `charger_liste()` lit, valide et normalise une fois chaque entrée de `seeds/balises_reference.json` (`balises.normaliser`, la forme de la base, comparée et créée ensuite ; une entrée refusée arrête le chargement ; `LISTE_REFERENCE` ; `BaliseReference` : `BaliseIn` + `types`, codes de nature) ; `importer(db, liste, hubspot=)` → `BilanImport` (`creees`, `deja_presentes`, `rattachements` neufs par code de type, `remises` — rattachées de nouveau après un retrait par l'admin, lu au journal (`type.modification`, `retirees`) —, `ecarts` de source ou de format, `libelles_differents`, `refus`, `types_absents`) : crée les balises absentes par `balises.verifier_sur_le_portail(definitions=)` / `ajouter` — un seul `HubSpotClient`, définitions lues une fois par objet du portail, ensemble (`balises.definitions_du_portail`) —, ajoute les rattachements manquants après `types_document.refuser_inemployables` sur la source en base, ne modifie, ne détache ni ne supprime jamais rien ; refus unitaire rapporté sans arrêter l'import ; journal comme l'admin, par l'acteur système (`origine = "import"`) : une `balise.creation` par balise créée, une `type.modification` (`operation = "balises"`, `ajoutees`, `retirees = []`, `remises`) par type complété. Lancé par `scripts/importer_balises.py [--simulation]` dans le conteneur `api` (transaction annulée en simulation ; sortie `1` si une erreur empêche l'import ; rapport sur stdout, avertissements en JSON sur stderr par `core/logging.JsonFormatter`, extras compris ; pool HTTP partagé fermé en fin d'import), jamais par une route ni par le seed (`EXPLOITATION.md` § « Importer les balises de référence ») |
| `services/resolution_balises.py` — résolution des balises (GEN-02, GEN-04) | **Réel + testé** — module **pur**, seul à connaître la grammaire des sources : catalogue des données préparées (`catalogue`, `source_connue`, `formats_admis`, `source_intervenant`, `source_livrable`, `provenance`) — dont `livrable.<champ>` (MET-20 : le livrable que désigne un document de livrable, `ContexteLivrable` — livrable du JSON et numéro L<n>, sa position —, `resoudre(livrable=)`, provenance `livrable`) — et, depuis §15.15, **propriétés du portail** `hubspot.<provenance>.<nom>` (`propriete_designee`, `nom_propriete_valide` — motif partagé `core/constants.MOTIF_NOM_PROPRIETE_HUBSPOT` —, `ROLE_PAR_PROVENANCE`, `proprietes_requises`, `FORMATS_PROPRIETE` : texte, montant, montant_lettres (`montant_en_lettres` de `core/typographie.py`, GEN-18) — chaîne lue comme nombre —, date — `AAAA-MM-JJ`, ISO, epoch ms, en UTC —, libellé d'une option de liste). `resoudre` (`portail=ProprietesPortail`, `cles_template` : une clé du template que le type n'emploie pas est une donnée manquante, et seules les balises déclarées **que porte le template retenu** sont exigées — les autres, résolues, servent encore la forme canonique, §15.19) ; `cles_du_texte`. **`neutraliser_balises`** (S2), appliqué à la fin de `_resoudre_une`, donc à toute valeur et à tout champ d'élément : un `SEPARATEUR_ACCOLADES` (U+2060) entre deux accolades d'une valeur, qui ne forme plus une balise. `etude.date_validite_proposition` en date de Paris (`core/horloge.date_a_paris` : `zoneinfo` `Europe/Paris`, base de fuseaux du système ; un instant naïf est de l'UTC). `sans_vide(*morceaux)` : des morceaux non vides séparés d'une espace (prénom et nom), partagé avec `signature/envoi.SignatairePrevu.nom_complet`. Importé sans base ni client HubSpot (`tests/test_rendus_purete.py`) : ses constantes de repli et de propriétés viennent de `core/constants.py`. `Resolution` porte `valeurs`, `manquantes` et la **`vue`** de la résolution ; `avec_manquantes(*m)` en ajoute sans perdre la vue. Analyse des chemins en cache borné (`_analyser_normalise`, `propriete_designee` : `lru_cache`). La phrase « où corriger » d'une donnée manquante vient de `core/libelles.ACTIONS_ORIGINE_DONNEE` (ce module ne nomme aucun écran) ; un taux s'imprime par `core/taux.en_pourcent`. **Balises d'élément** (GEN-09, contrat de l'exécuteur des rendus) : grammaire `<élément>.<champ>`, élément = singulier d'une liste (`LISTES_PAR_ELEMENT` : `phase`, `livrable`, `element_client`, `intervenant`, `phase_intervenant` → `phases`, `livrables`, `elements_client`, `intervenants`, `intervenant.phases`), champs = `COLLECTIONS[liste].champs` dans leur format par défaut — le prix d'une phase offerte s'imprime `LIBELLE_OFFERT` (« OFFERT », GEN-16) dans tout format de montant et dans la ligne de la liste `phases` ; le sens d'une balise d'élément dépend de sa place (élément courant dans le modèle d'un rendu, clé ordinaire du référentiel ailleurs). **Un seul jeu de champs `livrable`** (`_CHAMPS_LIVRABLE` : `numero`, nom, fonctionnalités, utilisation, ressources, format, `phase`), lu sur chaque élément de `livrables` dans une ligne modèle et sur le livrable désigné ailleurs — les éléments de `livrables` sont des `ContexteLivrable` numérotés (`livrables_numerotes(modele)`, la seule numérotation L<n>, que partagent `documents.livrable_du_json` et `generation.demandes.options_livrables`). `analyser_chemin(source) -> FormeChemin \| None` : la forme d'une source (racine, index, champ), sans le catalogue. `analyser_balise_element(cle) -> (liste, champ) \| None`, `champs_element(liste)`, `elements(liste, vue) -> int \| DonneeManquante` (`0` si vide, manquante si illisible), `texte_element(liste, index, champ, vue) -> str \| DonneeManquante` (index à partir de 0 ; même texte et même manque que la source `liste[index+1].champ` ; `IndexError`/`KeyError` sur faute de l'appelant), `champs_liste_element(liste)` (champs d'élément qui sont une liste, `phase.livrables`) et `nombre_dans_element(liste, index, champ, vue) -> int \| DonneeManquante` (ce que compte une condition par élément, `0` pour une liste vide voulue — une phase sans livrable, §15.28), `manquante_liste_vide(liste)`, `liste_nommee(cle)` (la liste d'une clé `<élément>.<champ>`, champ inconnu compris : ce que le contrôle du template nomme) ; adaptateur `Resolution.fournisseur() -> ElementsResolus` (`nombre`, `texte`, `nombre_champ`, `manquante_liste_vide` ; lève l'`ElementManquantError(manquante)` de `rendus/elements.py`), branché sur la génération (`generation/ecriture._composer`). Liste `intervenants` (provenance `etude`) : l'équipe de l'étude — bloc Personnes, identité et civilité des contacts « Intervenant.e » (`PROPRIETES_CONTACT` seules), JEH calculés ; jamais le taux de rétribution, que seul un document intervenant imprime (GEN-08). **Contacts ETIC** (GEN-19) : `contacts.<rôle>.<champ>`, rôles `CONTACT_ETIC_CHEF_PROJET` / `CONTACT_ETIC_RESPONSABLE_SUIVI` (`PROPRIETES_CONTACTS_ETIC` : propriété de transaction qui désigne chacun, `INTITULES_CONTACT_ETIC`), champs `prenom`, `nom`, `nom_complet`, `poste`, `email`, `telephone`, provenance `contacts_etic` ; `contacts_etic_requis(balises)` ; `resoudre(contacts_etic=ContactsEtic)` — `membres` (`MembreEtic`) ou `manques` (`MOTIF_*` : propriété vide, propriétaire inconnu, utilisateur désactivé, sans membre, accès refusé par HubSpot ou l'annuaire, annuaire indisponible), chacun rendu en donnée manquante qui dit où corriger ; un champ vide sur la fiche nomme le membre. **Civilité des personnes** (décision du 2026-10-20, section du même nom, `_PERSONNES_CIVILITE`) : `<personne>.civilite` (« M. », « Mme ») et `<personne>.civilite_longue` (« Monsieur », « Madame ») pour `client`, `signataire`, `payeur`, `intervenant`, `president`, `secretaire_general`, `tresorier`, `contacts.chef_projet`, `contacts.responsable_suivi`, et les champs `civilite`, `civilite_longue` des éléments de `intervenants` ; un contact HubSpot la tient de `PROPRIETE_CIVILITE_CONTACT` (`_GENRE_PAR_CIVILITE_CONTACT` : `M.`, `Mme.`, valeur ou libellé), un membre du `gender` de l'annuaire (`MembreEtic.genre`, `Officier.genre` ; `_GENRE_PAR_GENDER`) ; vide ou inconnue → donnée manquante qui nomme la personne et dit où la choisir (« Civilité contact » dans HubSpot, fiche ETIC Members). Une projection (`liste[].champ`) dont un élément rend une absence motivée rend cette absence. **Acompte et solde** (GEN-18, `_CHAMPS_ACOMPTE`, provenance `etude`) : `acompte.pourcentage` (texte, `30 %` ; `0 %` désactivé), `solde.pourcentage` (texte, `70 %` ; `100 %` désactivé), `acompte.nombre_factures` (« 2 factures », « 1 facture » désactivé — le nom suit le nombre, un template Slides ne conditionne pas un mot ; sans choix, manquant, sans dépendre du total), `acompte.montant_ht`, `acompte.montant_ttc`, `solde.montant_ht`, `solde.montant_ttc` (`montant` ou `montant_lettres`), calculés par `services/acompte.py` sur le bloc `acompte` du JSON ; sans choix enregistré, donnée manquante d'origine `acompte` (`ORIGINE_DONNEE_ACOMPTE`, la fenêtre de génération) ; sans total connu, d'origine `hubspot`. **Données des templates** (cahier §5.7, 2026-10-20), calculées à chaque résolution : `acompte.actif`, `etude.avenant_signe`, `avenant.a_un_precedent` (« Oui » / « Non », `OUI` / `NON`, interrogés par `is`) ; `etude.montant_ht` / `montant_tva` / `montant_ttc` (`acompte.montants_etude`) ; `etude.date_validite_proposition` (`genere_le` + délai) ; `etude.duree_semaines` (`rendus/echeancier.duree_etude` avec les durées de recette de `ContexteGeneration`, manquante si une phase non optionnelle n'a pas de semaines — elle remplace la propriété HubSpot `duree_de_l_etude__en_semaines_`, 2026-10-22) ; `etude.dernier_avenant.numero` / `.reference` (`AV/<numéro>/<rang>`) et `avenant.numero_precedent`, **vides** sans objet (`_SANS_OBJET`, une `_Mention("")` que `_rendre_texte` imprime) ; `intervenant.retribution` (somme des phases) ; `president.email` / `.telephone` (`COORDONNEES_PRESIDENT`, lues dans `ContactsEtic` ; `MOTIF_POSTE_VACANT`). `resoudre(generation=ContexteGeneration)` : durées de recette, délai de validité, `dernier_avenant` et `dernier_rectificatif` (`ModificationSignee` : numéro dans sa nature, référence) lus en base par la génération, et ce qui tient au document généré (§15.29) : `reference_document` et `numero_intervenant` — sources `etude.avenant_signe`, `etude.dernier_avenant.*`, `etude.rectificatif_signe`, `etude.dernier_rectificatif.*`, `etude.contrat_en_vigueur.reference` / `.designation` (§15.27 ; sous toute convention depuis §15.29, `libelles.DESIGNATIONS_CONTRAT`), `etude.reference` (contrat de l'étude, `core/references.reference_contrat`), `etude.reference_cc` (convention-cadre, `core/references.reference_convention_cadre` : `3985/CC` pour un BC ou la CC, manquante sous une CE — origine configuration : à retirer du template CE), `document.reference`, `intervenant.numero` et `intervenant.reference_rm` (manquants sans RM), `avenant.reference_origine` et `avenant.reference_precedente` (`ContexteAvenant`) ; `livrables_numerotes` calcule `piece_validation` par `core/references.piece_validation`. Éléments : `phases` → `_PhaseLue` (la phase et ses `_LivrableLu`), champs `_champs_phase` dont `duree_semaines` (nombre), `duree` (« 1 semaine », « 2 semaines »), `livrables` (liste), `livrables_noms` et `livrables_reperes` (entre guillemets droits par `core/typographie.entre_guillemets`, seul fabricant de guillemets d'un texte généré, `GUILLEMET`, §15.28), et (§15.26) `estimation` (« N JEH », `LIBELLE_OFFERT` si offerte), `nb_jeh_budget` et `prix_jeh_budget` (**vides** si offerte, `_VIDE_OFFERT`, une `_Mention("")` ; manquants à `0` sinon ; `nb_jeh` et `prix_jeh` restent bruts) ; `intervenant.phases` (élément `phase_intervenant`) — phases du JSON où figure l'intervenant désigné, hors optionnelles, avec `jeh_intervenant` et `retribution` (taux × prix du JEH × ses JEH, `Decimal` au centime, moitié vers le haut) ; `livrables` → `_LivrableLu` (`ContexteLivrable` et durée de recette), champs `semaine_livraison`, `duree_recette` (finale si `ContexteLivrable.final`, `rendus/echeancier.phase_finale`), `piece_validation` (`PV/<numéro>/F` pour tout livrable final — même règle que la durée de recette —, `PV/<numéro>/FR<n>` pour un intermédiaire) |
| `services/acompte.py` — montants de l'acompte et du solde (GEN-18) | **Réel + testé** — module **pur**, partagé par la demande `acompte` et les balises : `MontantsAcompte` (`total_ht`, `acompte_ht`, `solde_ht`, `acompte_ttc`, `solde_ttc`), `prix_sans_frais(modele)` — **seule** définition du prix sans frais, que `frais.py` importe : total signé sans frais, à défaut prix des phases facturées, décidé sur `is None` (MET-19) —, `total_ht(modele)` — `prix_sans_frais` (`0` = inconnu) + frais de gestion + éco-participation effectifs, `None` si l'un manque —, `calculer(total, actif=, pourcentage=)` — acompte arrondi au centime demi vers le haut (`core/typographie.au_centime`, comme `nombre_francais` et la rétribution des balises), solde = reste ; TTC indicatif à `core/constants.TAUX_TVA_POURCENT` (20 %, aucun paramètre) —, `montants(modele, actif=, pourcentage=)` ; `MontantsEtude` (`total_ht`, `tva`, `total_ttc`, la TVA étant la différence des totaux) et `montants_etude(modele)`, même base et même total TTC que l'acompte |
| `services/type_client.py` — type de client d'une étude (GEN-14) | **Réel + testé** — module **pur**, **la** règle partagée par la demande `type_client` et la donnée `etude.type_client` de `resolution_balises` (`SOURCE_TYPE_CLIENT`, « Particulier » ou « Entreprise », jamais manquante) : `par_defaut(*, entreprise_associee)` — `entreprise` si une entreprise est associée à la transaction, `particulier` sinon —, `retenu(modele, *, entreprise_associee)` — le champ `type_client` du JSON s'il est enregistré, sinon le défaut —, `libelle(type_client)` |
| `services/contexte_etude.py` (GEN-01) | **Réel + testé** — sources externes indépendantes, état dégradé nommé ; `proprietes_portail` (§15.15) : propriétés du portail que les balises du type désignent, lues sous leur **nom du portail**, sans la correspondance HubSpot, en une lecture groupée par objet (`HubSpotClient.proprietes_portail`, sur laquelle repose aussi la lecture des contacts), plus les définitions des objets concernés (libellé des options ; `403` → valeur interne ; cache court du processus, `HubSpotClient.definitions_proprietes(depuis_cache=True)`), le tout lancé ensemble ; `contacts_lus` : contacts déjà lus, non relus. `agreger(resynchronisation=)` reprend la ligne et le modèle de la resynchronisation sans relire `etudes_json`. `agreger_intervenant(modele, …, noms_portail=)` ne dépend que du JSON et du contact — la génération le lance avec le contexte — et lit dans la même lecture groupée les propriétés du portail qui désignent l'intervenant (`noms_portail_intervenant`) : rend `IntervenantLu` (`contexte`, `portail`). `proprietes_portail` rend `ProprietesPortail`, hors de `ContexteEtude`, jamais persistée ni journalisée (`DATABASE.md` §10). `lire_contacts_etic(contexte, roles, hubspot=, annuaire=)` (GEN-19) : rien sans rôle ; par propriétaire distinct, en parallèle, `HubSpotClient.proprietaire` puis `AnnuaireClient.chercher_par_hubspot_id(champs=CHAMPS_CONTACT_ETIC)` ; rend `ContactsEtic`, hors de `ContexteEtude`, jamais persisté ni journalisé ; lancé par la génération avec `proprietes_portail` ; le rôle `COORDONNEES_PRESIDENT` relit le président en poste avec ses coordonnées (`AnnuaireClient.officiers(champs=CHAMPS_CONTACT_ETIC)`, motifs vacant, refusé, indisponible). `lire_contexte_generation(db, etude, *, lus=None) -> ContexteGeneration` : paramètres (ceux que la préparation a déjà lus, `lus`, sinon une lecture `parametres.valeurs`) et `avenants.dernier_avenant_signe`, lus par `generation/preparation` avec les contrôles. `ContexteIntervenant` ne porte plus de phases : la résolution les calcule (`intervenant.phases`) |
| `services/etudes_json.py` — resynchronisation HubSpot (MET-09) | **Réel + testé** — blocs de provenance HubSpot (cahier §5.4) : bloc Personnes, identité, blocs `transaction` et `dates` ; les blocs qui ne viennent pas d'elle — phases, livrables, objectifs, limites (PHA-06) et taux de rétribution (GEN-08) — sont **préservés tels quels**. Identifiant des livrables (MET-20) : `_preparer(db, …)` attribue l'identifiant manquant et refuse un identifiant que ni le JSON persisté ni un document de l'étude ne portait (`TYPE_IDENTIFIANT_INCONNU` ; `identifiants_cites(documents_livrable)`, sur les documents que l'écriture lit une fois avec le reste du contrôle de cohérence — `lire_referentiel` → `ReferentielCoherence`, passé aussi à `synchroniser_coherence` et `_constats_crees` : restaurer le livrable d'un PVFR avec son identifiant est admis, et un identifiant neuf n'est jamais l'un de ceux-là) ; `reprendre_identifiants`, appelé par `payload_avec_phasage`, garde celui d'un livrable de même nom (casse et espaces ignorés) unique des deux côtés. **Correction à la génération** (GEN-17, seconde voie d'écriture des blocs phasage, exception à §5.4) : `payload_avec_correction` — la fusion de `phasage_resultat.appliquer_corrections` sur le payload, livrables avec l'identifiant renvoyé ; une étude à un seul intervenant le voit recevoir tous les JEH d'une phase renvoyée sans répartition (PHA-05) —, `corriger(..., hubspot=, contexte_audit=)` → `Correction(ligne, modele, constats_crees)` : `_preparer`/`_ecrire`, `synchroniser_coherence` et `_constats_crees` comme l'édition (MET-17), audit `json.correction` ; avant d'écrire, `refuser_repartition_non_couvrante(phases, contacts)` (décision du 2026-10-21) — l'omission de l'aperçu (`phasage_resultat.intervenants_omis`) sur les phases fusionnées, zéros compris, et la transaction relue : à plusieurs intervenants, un intervenant omis ⇒ `409 correction_incoherente` (`core/errors.RAISON_CORRECTION_INCOHERENTE`, partagée avec l'aperçu, écart `repartition_a_saisir`), rien d'écrit ; des JEH donnés à un contact hors transaction sont enregistrés puis signalés (MET-17) ; sauté si la transaction est illisible |
| `services/documents.py` — import (ADM-02) | **Réel + testé** — statut **choisi obligatoirement** à l'import, sans présélection ni repli (cahier §8.2, décision §15.3) ; l'import suit MET-10 comme toute autre action : HubSpot injoignable ou étude incohérente ⇒ **refus**, rien n'est déposé (cahier §5.1.1, amendée le 2026-09-24) ; intervenant exigé pour un document intervenant (MET-16) ; `intervenant_de_l_etude(modele, contact)`, **le** contrôle « ce contact est intervenant de l'étude » (`422 intervenant_hors_etude`, étude sans JSON comprise), partagé par `verifier_intervenant` et `contexte_etude.agreger_intervenant`. Documents de livrable (MET-20) : `verifier_livrable` (partagé par l'import et la génération — `generation/preparation.py::_suite_des_controles` : livrable obligatoire pour la cible `livrable`, interdit ailleurs, présent dans le JSON ; `422` sur `livrable_id` — `livrable_obligatoire`, `livrable_non_attendu`, `livrable_inconnu`, `livrable_disparu` pour un orphelin, seule régénération refusée), `livrable_du_json` (→ `resolution_balises.ContexteLivrable`, numéro L<n> = position), `refuser_livrable_deja_documente(db, *, etude, type_document, livrable, sauf=, verrou=)` — **un document vivant par livrable et par type** (décision du 2026-10-21), partagé par l'import et le rattachement, pas par la génération (seule la régénération GEN-06 donne un second PVFR à un livrable) : `409 livrable_deja_documente` (`RAISON_LIVRABLE_DEJA_DOCUMENTE`) si le livrable a déjà un autre document du même type, quel qu'en soit le statut ; sous verrou de ligne de l'étude (`SELECT … FOR UPDATE`) — l'import le dit sans verrou avant le dépôt Drive, puis sous verrou dans `_referencer` ; `rattacher_livrable` (ce contrôle, puis l'écriture sous `conflit_si_doublon` : deux rattachements simultanés donnent `409`, pas `500` ; journalisé `document.livrable`, puis `etudes_json.synchroniser_livrables`) ; `documents_gestion_out(db, lignes)` sert le livrable désigné (`LivrableDesigneOut` : numéro et nom, nuls pour un orphelin) en lisant les JSON de la page en une fois (`livrables_des_etudes`). Signature électronique (Lot 3) : `document_en_signature(db, *conditions)` — un document désigné par les conditions qui a un dossier ouvert —, `refus_signature_en_cours(document_id)` (`409 signature_en_cours`, `RAISON_SIGNATURE_EN_COURS`), opposé par `changer_statut` et par la génération de la même cible (`generation/ecriture.py::_refuser_si_signature_en_cours`) |
| `services/avenants.py` — avenants rattachés (§5.3, décision §15.14) | **Réel + testé** — place d'un type parmi les avenants (`configurer_avenants` : reçoit des avenants — `types_document.accepte_avenants` — et lesquels, ou en est un et complète quels types ; réglable depuis l'un ou l'autre type du lien, table `types_document_avenants`, décision §15.15) ; `verifier_parent`, partagé par l'import et la génération (même étude, type lié, parent **signé** et non avenant ; un ARM reprend l'intervenant de son RM) ; `rang(parent, type_document_id)` (par type d'avenant au même parent, §15.27 : AVBC1, BC-RECT1…) et `rang_avenant(document)` ; `types_acceptes(document)` (import : signé, pas un avenant, type lié non archivé) et `types_possibles(document)` (ceux-là, générables : `types_document.est_proposable`), qui porte aussi la suggestion de GEN-06 ; `champs_sortie(document)`, déplié dans les sorties de l'admin et de la carte (`schemas/document.py::AvenantsOut` : `document_parent_id`, `rang_avenant`, `types_avenant_acceptes`, `types_avenant_possibles`) ; `modifications_signees(db, etude)` : dernier avenant (CEAV, CCAV, BCAV — après le dernier rectificatif signé, qui les remplace) et dernier rectificatif (BCRE) signés aux documents de la nature du contrat, ruptures exclues, avec leur référence (`3732/CE/AV1`, `3985/BC1/AV1`, `3985/BC1/RE1`, §15.29) — lus par `contexte_etude.lire_contexte_generation` (§15.27). **Rupture unique** (§15.29) : `est_rupture(type_document)`, `rupture_engagee(parent)` (la rupture envoyée ou signée du document), `verifier_parent` refuse une seconde rupture (`409 rupture_deja_engagee`, `RAISON_RUPTURE_EXISTANTE`), `types_acceptes` ne la propose plus, `rang_avenant` la sert sans rang ; `refuser_seconde_rupture(db, *, document_parent_id, type_document, sauf=)` rejoue la règle **sous verrou du document d'origine** (`verrouiller_parent`, `UPDATE` sans effet) en relisant ses avenants en base, au changement de statut (`documents.changer_statut`) et au référencement d'un import envoyé ou signé (`documents._referencer`) : deux brouillons de rupture peuvent coexister, un seul s'engage. Invariant applicatif : la sorte « rupture » se lit sur le type (`DATABASE.md` §4.5). Liens réglés dans l'onglet Avenants de la page d'un type (`/types-document/:id`). **UI à livrer** : « + → Faire un avenant » (admin, carte), choix du parent à l'import |
| `services/creation_etude.py` — création d'une étude (§5.1.1) | **Réel + testé** — CE, CC, BC ; convention cadre d'un BC retrouvée ou créée ; identifiant lu dans HubSpot, jamais fourni par le client |
| `services/suppression_etude.py` — suppression d'une étude (§5.1.1) | **Réel + testé** — cascade de la base (JSON, analyses, incohérences, jetons), références de documents après confirmation, et leurs dossiers de signature clos (`ON DELETE CASCADE`) ; CC encadrant des BC refusée ; étude dont un document a un envoi en signature ouvert refusée (`409 signature_en_cours`, l'envoi s'annule d'abord) ; dossier Drive à la corbeille sur demande, après les refus et avant la base ; HubSpot non touché |
| `services/incoherences.py` — incohérences étude ↔ transaction (§5.1.1) | **Réel + testé** — détection, levée automatique, journalisation, vérification de l'existence de toutes les transactions ; aucune correction dans ETIC Docs. Une incohérence ouverte refuse toute action (MET-10, `services/synchronisation_action.py`), sauf ce que dit **une seule table**, `ACTIONS_TOLERANTES` (nature → actions qu'elle ne refuse pas) : `phasage_incoherent` ne refuse ni les actions de phasage (2026-10-04) ni les fenêtres de la génération (GEN-17, décision du 2026-10-19 « enregistrer, puis bloquer » : `ACTION_CORRECTION`, `ACTION_ACOMPTE` et `ACTION_APERCU`, pour que la fenêtre répare ce qu'elle enregistre ; `ACTION_GENERATION` la refuse, le JSON faisant foi — livrable ou élément client sans phase compris, 2026-10-20) ; `livrables_a_rattacher` (document de livrable orphelin), seule nature **non bloquante** (2026-10-19), ne refuse aucune des `ACTIONS`. `refuse(nature, action)` la lit, et `_refuser_si_incoherente` l'applique : le refus (`409 etude_incoherente`) cite toutes les natures ouvertes qui ferment une action ; sinon les incohérences ouvertes, tolérées, sont rendues dans `etudes_json.Resynchronisation.incoherences_tolerees`. `admettre(db, resynchronisation, action=)` rejoue ce seul contrôle sur une resynchronisation déjà faite (l'aperçu qui suit une écriture de fenêtre). `actions_fermees(nature)` sert la carte (`IncoherenceCarteOut.actions_fermees`, typé `schemas/incoherence.py::ActionMet10`), qui ouvre ou ferme ses fenêtres selon la même règle que le serveur. `annonce(constat)` et `annonce_ouverte(incoherence)` rédigent une incohérence en `IncoherencePrevue` — simulation d'une édition (MET-17), incohérences créées par une correction de la génération, incohérences ouvertes de l'aperçu. Les contrôles du phasage, dont la répartition des JEH de chaque phase, ont une seule source : `services/coherence_json.py::controles_phasage_en_echec`, lue par l'analyse (PHA-04) comme par le contrôle du JSON (MET-17) ; ses totaux ne portent que sur les phases facturées (`nb_jeh_factures`, `prix_total`). Le rattachement à une phase : `coherence_json.controles_rattachement_en_echec(payload)` (contrôles internes `livrable_sans_phase` et `element_client_sans_phase`, GEN-16, 2026-10-20 — rien sur une étude sans phase), fusionnés par `constats` dans l'incohérence `phasage_incoherent`, bloquante — `constat_rattachement(payload, etude=)` les rend seuls, pour une écriture du JSON — correction de la génération (GEN-17) ou édition (MET-17) — qui n'a pas pu relire la transaction : `etudes_json._rattachement_sans_hubspot` les joue alors, ouvre ou met à jour l'incohérence en échec, et ne lève rien ; la simulation de l'édition les annonce de même (`_rattachement_crees`) —, mais hors des écarts d'une analyse (`controles_phasage_en_echec`). Les livrables à rattacher : `coherence_json.constats_livrables(payload, etude=, documents_livrable=)` (contrôle `livrable_pvfr_orphelin` — un document de livrable dont le livrable a quitté le JSON, lu par l'appelant en `DocumentLivrable` via `etudes_json.documents_de_livrable`, vérifié à chaque écriture du JSON et au rattachement, `etudes_json.synchroniser_livrables`) |
| `integrations/ia/` — abstraction fournisseur d'IA (INT-08, INT-09) | **Réelle + testée** — `claude.py` (SDK Anthropic, sortie structurée) et `factice.py`, le double sans réseau sur lequel tourne la suite |
| `services/phasage_resultat.py` — complément, blocs, écarts (PHA-04, PHA-06) | **Réel + testé** — module **pur** : ni base, ni appel sortant ; c'est lui qui décide ce qui est un écart et ce qui ne l'est pas. Il complète ce qu'un phasage réel n'écrit pas (amendement du 2026-10-05) : prix du JEH tiré de la transaction (`coherence_json.prix_jeh_transaction`), intervenants pris parmi les contacts « Intervenant.e » — tous les JEH à l'unique intervenant, ou la répartition saisie s'ils sont plusieurs, contrôlée par `repartition_a_revoir(phases, repartition, intervenants)` → `RepartitionARevoir` (une seule fonction pour `completer` et la correction de l'aperçu, `analyse_phasage._repartition_corrigee` ; la saisie d'un payload corrigé se lit par `repartition_du_payload`, zéros compris) : tous ses constats — phases qui ne tombent pas juste (`erreurs`, `erreurs_repartition`), contacts retirés qui réalisent des JEH (`hors_transaction`, `realisants_hors_transaction`), intervenants de la transaction cités nulle part, même à 0 (`omis`, `intervenants_omis`, décision du 2026-10-21) — et `motif`, le premier dans cet ordre (`REPARTITION_PHASES`, `_CONTACT`, `_INTERVENANT_OMIS`) ; `couverture_refusee(verdict, intervenants)` : le refus avant d'écrire de la correction de l'aperçu (contact hors transaction, ou intervenant omis à plusieurs). La fenêtre de génération ne refuse que l'omission, par `intervenants_omis` (`etudes_json.refuser_repartition_non_couvrante`). La répartition établie est rendue telle que saisie, zéros compris : la validation du JSON les retire. Un prix indéterminable consigne les propriétés à renseigner (`coherence_json.proprietes_prix_jeh_manquantes`). La rédaction des écarts (`redaction_incoherences.rediger_ecart`, 2026-10-19) suit celle des incohérences : une `comparaison` seulement pour les deux totaux, une `consigne` qui nomme la propriété HubSpot à corriger (`libelles.PROPRIETES_HUBSPOT`) ; l'analyse sert les `issues` qui lèvent son attente, la principale d'abord (`issues_analyse`, domaine `constants.ISSUES_ECART`) — l'admin et la carte en font leur seul bouton mis en avant. `blocs_phasage` recopie offerte, optionnelle et la phase de chaque livrable (GEN-16), extraites avec une valeur par défaut pour que les résultats déjà conservés restent lisibles. **Correction des phases et des livrables** (PHA-06, GEN-17), une seule fusion pour les deux voies : `appliquer_corrections(actuelles, phases=, livrables=, intervenants=, dates_calculees=)` — pure, sur un payload du JSON d'étude ou un résultat d'analyse : phases corrigées **à leur place** (`CHAMPS_PHASE_CORRIGES`, les champs de `PhaseCorrigeeIn` ; numéro, prix du JEH et dates conservés — sauf, sur le JSON d'étude (`dates_calculees`, faux pour `extraction_corrigee`), les dates d'une phase dont la correction efface les semaines : calculées depuis elles (MET-06), elles s'effacent avec elles ; `422 TYPE_NOMBRE_DE_PHASES` sinon, `MESSAGE_NOMBRE_DE_PHASES`), livrables remplacés dans leur ordre ; un seul intervenant reçoit tous les JEH d'une phase renvoyée sans répartition, comme `completer` (PHA-05 : les clients n'envoient que la saisie à plusieurs) — décidé sur la liste envoyée : `[{A, 0}]` est une somme fausse, pas une phase sans répartition, et les zéros ne se retirent qu'à la validation (`etude_json.v4.intervenants_ecrits`). `extraction_corrigee(extraction, phases=, livrables=)` : cette fusion sur le résultat d'une analyse, sans répartition ni identifiant de livrable, puis validée ; avec `phases_modulables` — le client a écrit `origine` sur une phase, même nulle (`model_fields_set`, lu par `analyse_phasage.corriger`), 2026-10-27 —, `_phases_reconstruites` refait la liste dans l'ordre envoyé — phase en place reprise par son numéro, phase ajoutée sans prix ni dates, renumérotation 1..n ; origine inconnue ou en double : `422 nombre_de_phases` —, puis `_exiger_phases_completes` refuse en `422` une correction qui laisse un manque (`manques`, seule décision) — aucune phase, phase située ni en semaines ni en dates — (`MESSAGE_AUCUNE_PHASE`, `MESSAGE_PHASE_NON_SITUEE`). Le schéma partagé par l'éditeur (génération et aperçu) est `schemas/corrections.py` : `PhaseACorrigerOut`, `LivrableACorrigerOut`, `ElementClientACorrigerOut`, `OptionPhaseOut`, `DemandePhasesOut`, `DemandeLivrablesOut`, `DemandeElementsClientOut`, `PhaseCorrigeeIn` (offerte et optionnelle exclusives, semaines par paire, refusées au bord ; `origine`, numéro de la phase en place corrigée, lu par l'aperçu d'une analyse seulement, hors de `CHAMPS_PHASE_CORRIGES`), `LivrableCorrigeIn`, `ElementClientCorrigeIn` (phases, vides admises : l'incohérence bloque ensuite), `CorrectionsIn` (`phases`, `livrables`, `elements_client`) |
| `services/analyse_phasage.py` — machine à états de l'analyse (§5.6) | **Réel + testé** — dépôt (PHA-01 : PDF rangé dans le dossier Drive de l'étude et désigné par `analyses_phasage.drive_file_id`, **sans** ligne `documents` ni type `PT` — le phasage n'est pas un document d'étude, cahier §15.11 ; resynchronisation au titre d'une action de phasage, admise face à `phasage_incoherent` seule, MET-10 ; `deposer(..., contexte=)` : contexte facultatif, décision de Lino du 2026-10-28 — `contexte_de_depot` l'ignore vide ou blanc et sinon le passe par `verifier_contexte`, `422` sur `contexte` au-delà de 4000 caractères, avant tout dépôt ; rangé dans `contextes` comme ceux de « compléter » (`_entree_contexte` : `texte`, `membre_id`, `ajoute_le`), audit `phasage.contexte` avec `longueur_contexte` et `au_depot`), tâche de fond (PHA-02/03 ; `traiter(analyse_id, document=)` : après un dépôt, le PDF lui est transmis sans relecture sur le Drive ; tous les contextes de la ligne sont joints à la demande, celui du dépôt compris — au premier appel sans résultat précédent ; lignes `phasage.depot` et `phasage.analyse.terminee`, durées par étape ; `duree_analyse_s(ligne)`, durée servie de la dernière analyse, de `analyse_lancee_le` à `analyse_terminee_le` posé par `_poser`, NFR-10), cohérence bloquante (PHA-04), sortie de l'attente (PHA-05), application (PHA-06), traçabilité (PHA-07). **Correction de l'aperçu avant confirmation** (PHA-06, GEN-17, 2026-10-19) : `corriger(etude_id=, corrections: CorrectionsIn)` corrige le **résultat conservé** d'une analyse `prete` (`phasage_resultat.extraction_corrigee`) et, avec plusieurs intervenants, sa répartition saisie (même refus `422` que `repartir`) — décidée sur les intervenants de la transaction **relue** : la répartition doit citer chacun d'eux au moins une fois, 0 JEH compris (décision du 2026-10-21 ; `_repartition_corrigee`, sur `phasage_resultat.repartition_a_revoir`, lu une fois, le contrôle même de `completer` : une phase qui ne tombe pas juste d'abord, `422` sur `phases` ; puis intervenant ajouté omis, ou contact retiré qui réalise encore des JEH — cité à 0 partout, il ne compte pas — ⇒ `409 correction_incoherente`, écart `repartition_a_saisir` ; la saisie rangée ne garde que les intervenants de la transaction relue) ; resynchronisation `ACTION_PHASAGE`, puis PHA-04 rejoué sur la correction (`controler(..., saisie=)`) : un écart refuse en `409 correction_incoherente` sans rien enregistrer (l'analyse reste prête) ; audit `phasage.correction`. La confirmation reste inchangée : elle applique l'aperçu corrigé |
| `auth/depot_phasage.py` — lien de dépôt (AUTH-09) | **Réel + testé** — jeton à usage unique tranché par la base, rattaché à une étude et à un membre, porté par le **fragment** de l'URL (jamais journalisé) ; au dépôt, les droits du membre sont relus dans ETIC Members (`resoudre_droits_carte`) |
| `auth/jeton_usage_unique.py` — mécanique commune des liens de liage et de dépôt | **Réel + testé** — aléa de 256 bits, seule son empreinte en base (comme les codes SSO d'ETIC Members), réclamation par `UPDATE` conditionnel, purge à chaque écriture ; un jeton hors de la forme `_MOTIF_JETON` (contrat avec la page de dépôt) est refusé sans lire la base et journalisé par sa forme seule, jamais sa valeur |
| `auth/origine.py` — anti-CSRF des écritures par cookie | **Réel + testé** — `ControleOrigineMiddleware` : une méthode non sûre qui porte le cookie de session exige `Sec-Fetch-Site: same-origin` ou un `Origin` admis, sinon `403 forbidden` (`raison: origine_non_admise`) ; carte et page de dépôt exemptées |
| `services/generation/` — génération des documents (§5.5), paquet : `preparation` (contrôles en base, template, contexte, résolution → `Preparation` ; `preparer`, `apercu` → `Apercu`, arrêté avant toute lecture externe à une désignation non répondue, `types_generables`, `nom_fichier_genere` (`<identifiant> - <bloc> - <libellé>`, bloc de `core/references.bloc_nom`, §15.29 ; `_suite_des_controles` construit la `Designation` du document, sa référence et son numéro d'intervenant), `verifier_type` — partagé avec `correction` et `fenetre` ; `_controles(…, arreter_si_non_repondue=)`, une étape en base pour la génération comme pour l'aperçu ; `_lire_sources` lit le template pendant `_lire_contexte` — contexte et intervenant, puis portail et contacts ETIC —, lectures parallèles par `core/asynchrone.py::ensemble`, première erreur relevée dans l'ordre ; `sans_les_balises_retirees(resolution, rendus)` (GEN-14), étape qui suit `_resoudre` : décide les conditions avant la copie, dès l'aperçu, et écarte les données manquantes des balises que seuls des blocs retirés portent (`conditions.cles_retirees`), données des conditions imbriquées comprises — par `conditions.decider_analyse(…, tolerer_indecidables=True)` : un bloc indécidable est gardé, les autres décidés quand même ; puis `composer_a_blanc(type, resolution, rendus, echeancier)` rejoue `requetes_docs` / `requetes_slides` sur le template, sans copie : ce que la composition refuserait (`ElementManquantError`, `DonneeConditionManquanteError` → `manquante_condition`) devient une donnée manquante de la préparation, une étude trop longue pour sa zone un `409 template_mal_forme` (`refus_zone_trop_petite`), avant la copie ; `parametres_echeancier(generation, modele)` → `Preparation.echeancier`, les durées de recette lues une fois avec les balises ; `Apercu.incoherences_ouvertes` — incohérences tolérées par l'aperçu qui refusent la génération, servies dans `ApercuGenerationOut.incoherences_ouvertes` (`IncoherencePrevue`), `generation_possible` faux — et la cible examinée, servie en `ApercuGenerationOut.cible` (`CibleGenerationOut`) que les clients renvoient telle quelle ; `apercu(…, resynchronisation=)` reprend celle d'une fenêtre qui vient d'écrire et ne rejoue que `synchronisation_action.admettre`), `demandes` (ce que la fenêtre demande, décidé par le serveur, §5.7 : `designations` d'après la cible — `DemandeIntervenant`, `DemandeLivrable` —, `demande_type_client` d'après le template — `DemandeTypeClient` (`type_client`, `enregistre`), quand une condition du template interroge une balise de source `etude.type_client` (`resolution_balises.SOURCE_TYPE_CLIENT` ; prédicat `type_client_demande(rendus, balises)`, partagé avec le refus de l'enregistrement), établie dans `_completer` après la lecture du template —, `demande_acompte` d'après la nature — `DemandeAcompte` (PC, CE, BC, GEN-18 : pré-remplie du bloc `acompte` du JSON, le même pour les trois natures, sinon active au pourcentage par défaut des Paramètres ; `enregistre`, `montants`), portée par `_ControlesBase.acompte` —, `confirmation` — `DemandeConfirmation`, GEN-06 —, `toutes_repondues` ; `corrections` d'après la nature — `DemandePhases` (phases du JSON, `intervenants_a_repartir`), `DemandeLivrables` (livrables avec leur identifiant, phases de rattachement) et `DemandeElementsClient` (éléments client avec leurs phases, phases de rattachement, 2026-10-20), GEN-17 ; rien pour une PC, CE ou BC sans phase), `correction` (GEN-17 : `enregistrer(…, hubspot_contact_id=, livrable_id=, document_parent_id=)` → `Enregistrement(apercu, constats_crees)` — confirmation exigée (`422`), puis `enregistrer_fenetre` : son `controler` exige que la nature corrige chaque liste envoyée (sinon `422 liste_non_corrigee`), resynchronisation `ACTION_CORRECTION`, écriture asynchrone `etudes_json.corriger` sur la transaction déjà lue, `commit`, aperçu recalculé du même document d'origine — un BC rectificatif corrige ses listes sur son BC ; `sortie` rédige les incohérences créées par `incoherences.annonce` ; `sortie` → `CorrectionGenerationOut`), `fenetre` (`enregistrer_fenetre(db, *, etude_id, type_document_id, action, controler, ecrire, …, document_parent_id=)` → `Apercu` : la séquence unique des trois fenêtres qui écrivent le JSON — type proposable (`verifier_type`), `controler(etude, type_document)`, propre à la fenêtre, puis le document d'origine (`avenants.verifier_parent`) et la désignation fournie (`_verifier_cible` : sur le JSON en base, une désignation répondue passe `documents.verifier_intervenant` et `verifier_livrable`, comme à l'aperçu — `422 livrable_non_attendu`, `intervenant_non_attendu`… ; rien de fourni, le JSON n'est pas relu), tous **avant** HubSpot et avant toute écriture ; `HubSpotClient()`, `resynchroniser_avant(action)` (MET-10), `ecrire` — `EcritureFenetre(type_document)` synchrone, jouée hors de la boucle (acompte, type de client), ou `EcritureFenetreAsynchrone(type_document, hubspot)` (correction) —, `commit`, puis `preparation.apercu` de la même cible, sur le client HubSpot et la ligne écrite : l'aperçu recalculé, sans seconde resynchronisation), `acompte` (`enregistrer` → `Apercu`, réexporté `enregistrer_acompte` : pourcentage hors de 1 à 99, ou plus fin que le centième, actif ou non, refusé par le schéma d'entrée — `422 pourcentage_hors_plage`, `422 pourcentage_au_centieme` (type `schemas/etude_json/v4.py::PourcentageAcompte`, plage `POURCENTAGE_ACOMPTE_MINIMUM` / `POURCENTAGE_ACOMPTE_MAXIMUM`, celle du bloc `acompte` et du réglage par défaut) —, puis `enregistrer_fenetre` — type qui demande l'acompte, sinon `422 acompte_non_attendu` ; `ACTION_ACOMPTE` ; `etudes_json.appliquer_acompte`, écriture chirurgicale du bloc, audit `acompte.confirmation`), `type_client` (GEN-14 : `enregistrer` → `Apercu`, réexporté `enregistrer_type_client`, par `enregistrer_fenetre` — type dont le template interroge le type de client (`demandes.type_client_demande`, template lu avant HubSpot, repris en cache par l'aperçu), sinon `422 type_client_non_attendu` ; `ACTION_TYPE_CLIENT` ; `etudes_json.appliquer_type_client`, audit `type_client.confirmation`), `ecriture` (`generer` → `Generation(document, avertissements)` : refus restants, dossier de dépôt, copie, **composition des rendus** d'un template Docs ou Slides qui en porte — `Preparation.rendus` (`AnalyseDocs | AnalysePresentation`), `_composer` : la copie relue structurée et analysée (`types_document.analyser_structure`), puis `rendus.executeur_docs.composer_docs` ou `rendus.executeur_slides.composer_slides`, ce dernier avec `Preparation.echeancier` (durées de recette des Paramètres, date de signature du JSON, lues à la préparation), `409 donnees_manquantes` pour un élément, une liste obligatoire vide ou un livrable sans phase sous un échéancier, `409 template_mal_forme` pour une étude trop longue pour la zone de l'échéancier (`GeometrieImpossibleError`) — refus déjà prononcés avant la copie par `composer_a_blanc`, gardés ici en garde-fou —, `409 balise_non_remplacee` (`_refus_balises_non_remplacees`) pour une balise d'élément d'une diapositive répétée introuvable, compensés ; éléments des listes lus par `preparation.resolution.fournisseur()` ; la copie et le template analysés avec la cible du type ; `_composer` rend une `Composee` : les formes que porte encore la copie composée quand un retrait a pu en emporter — bloc, ligne, diapositive ou groupe conditionnel, que `_remplir(composees=…)` n'attend plus, une forme encore présente et non remplacée reste un refus, comme celle d'une balise écartée à la préparation (GEN-14) restée dans la copie — et les avertissements de la composition (GEN-11, GEN-12, GEN-15) ; remplissage en un parcours des valeurs et de leurs formes — `_remplacements` → `Remplissage` —, référencement, compensation, `mettre_a_la_corbeille` ; les deux corbeilles d'après `commit` en parallèle), `export_pdf` (`exporter_pdf` → `PdfExporte(document, contenu)`, `nom_fichier_pdf`), `preparation.conditions_meme_cible` (la cible de GEN-06, partagée par la recherche du document à régénérer et le refus d'une cible en signature), `sorties` (`apercu_out`, `demande_out`, `donnee_manquante_out`, `avenant_out`) ; `__init__` réexporte les noms qu'appellent les routes | **Réel + testé** — resynchronisation à l'action (MET-10), dont la ligne et le modèle servent ensuite l'invariant de MET-16 et le contexte (**une** lecture de `etudes_json` par génération), template lu pendant le contexte d'étude et l'intervenant, lus ensemble, puis les propriétés du portail et les contacts ETIC, template retenu — celui du type de contrat de l'étude s'il en a un, sinon celui du type (MET-04 amendée, `types_document.template_pour` ; `types_generables(db, type_contrat)` ne propose que les types dont un template s'applique) — lu et ses balises relevées, propriétés du portail désignées par les balises du type lues en lot (`contexte_etude.proprietes_portail`, §15.15), refus à données manquantes (GEN-04, dont une clé du template que le type n'emploie pas), refus des factures (§3.3, `types_document.est_proposable`, chaque condition manquée refusée en détail par `verifier_type`), copie, remplissage et référencement (GEN-03), refus d'une balise relevée et restée en clair, export PDF (GEN-05), régénération et corbeille (GEN-06, brouillon remplacé par un `UPDATE` conditionnel sur son statut), compensation de chaque échec après la copie (NFR-06). Deux **premières** générations simultanées du même type pour la même cible : l'index unique partiel `uq_documents_brouillon_genere` (`0035`, `DATABASE.md` §4.5) refuse la seconde au référencement (`409 brouillon_concurrent`, `details.contrainte`), copie compensée |
| `services/retribution.py` — rétribution des intervenants (GEN-08) | **Réel + testé** — sur le modèle des frais : lecture (`lire`) et confirmation (`confirmer`) précédées de la resynchronisation (MET-10), `fenetre_out` (un taux par intervenant, seuils servis), taux inhabituel accepté et journalisé ; fraction ↔ pourcentage par `core/taux.py` (`en_pourcent`, `en_fraction`), seule conversion, partagée avec le journal (`etudes_json`) et les balises. La génération ne règle pas le taux : elle le lit, et un taux absent est une donnée manquante (GEN-04) |
| `services/rendus/` — géométrie de la génération composée (§5.7, GEN-09 à GEN-15) | **Volets Docs et Slides branchés et testés** sur les services simulés (comportements à constater sur un vrai Slides : `INTEGRATIONS.md` §7 n° 20). `marqueurs` (GEN-09, guide `docs/templates/GUIDE_MARQUEURS.md`) : `analyser_document(StructureDocument, *, cible) -> AnalyseDocs` (`TableauRepete` reconnus à leur ligne modèle, `BlocDocs` `{{#if}}`…`{{/if}}` seuls dans leur paragraphe du corps avec `ParagrapheMarque.protege`, `LigneDocs` — ligne conditionnelle, `{{#if}}` en tête de la première cellule d'un tableau qui n'est pas à lignes répétées et garde une ligne sans condition, marque `[debut, fin[` —, `constats`, `cles_composition`, `cles_conditions`, `portees` — pour chaque balise ordinaire posée dans un bloc ou une ligne conditionnels, les unités qui contiennent chacune de ses occurrences, blocs englobants compris —, `conditionnels()` — les `BlocConditionnel` que reçoit `decider`), `analyser_presentation(StructurePresentation, *, cible) -> AnalysePresentation` (directives des notes et du titre d'un groupe, un seul rendu — répétée, grille, échéancier — par diapositive ; rendus à composer : `TableauSlidesRepete` et sa `ZoneTableau` — du haut du tableau au bas de la forme « zone », `zone_trop_petite` sinon —, `RepetitionDiapositive` avec ses `BaliseRepetee` et `CadreRepete` — surface marges retirées, `MARGE_INTERNE_PT` —, `GrilleCartes` par liste et ses `VarianteGrille` — `CarteGrille` dans le sens de lecture, carte `TITRE_OPTION`, `TexteCarte` et ses `OccurrenceElement` en indices de l'API, objets à imposer aux copies ; `variantes_ambigues` pour deux capacités égales —, `EcheancierSlides` — ligne modèle aux balises des phases sous une ligne d'en-tête, colonnes de libellé puis de temps, `ZoneEcheancier` du coin du tableau au coin opposé de la zone (`LARGEUR_MINIMALE_COLONNE_PT` 32 pt), couleurs de la légende `TITRES_COULEURS` (titre → `StyleBarre`), `JalonLegende` hors groupe (`TITRES_LEGENDE`, titre → `NatureJalon`) —, `BalisePagination` (`{{#page X}}`, `{{#pages}}`, `{{#appendix_pages}}`, `{{#continued}}`, forme littérale ; `section_inconnue` pour un renvoi sans `{{#section X}}`), `ConditionDiapositive`, `GroupeConditionnel`, `LigneSlides` (ligne conditionnelle comme en Docs, hors tableau à ligne modèle ou d'échéancier), `DirectiveNotes` à retirer, `cles_composition`, `cles_conditions`, `portees` et `conditionnels()` comme en Docs, `identifiants`), `porte_des_marqueurs(cles, *, cible)`, `Constat(CodeConstat, message)`, `lire_condition` (écriture des conditions du catalogue ; `LISTES_D_ELEMENT`, `phase.livrables count 1`). **Syntaxe anglaise seule** (cahier §15.30) : directives `DIRECTIVES_SLIDES`, `BALISES_PAGINATION`, conditions `empty` / `not empty` / `count N` / `count at least N` / `is` ; l'ancienne syntaxe française n'est jamais interprétée — `ANCIENNES_DIRECTIVES`, `ANCIENS_MOTS_CONDITION` et `ANCIENS_TITRES` (légende de l'échéancier) ne servent qu'au constat qui donne la forme anglaise (`message_ancienne_syntaxe`, `_Lecture.ancienne_syntaxe`, branchés à chaque lieu où une directive est lue). **Directives de signature** (Lot 3, signature électronique) : `{{#signature president}}` et `{{#signature recipient}}` (`DIRECTIVE_SIGNATURE`, `ROLES_SIGNATURE`, `est_signature`), ni rendu ni balise ordinaire — le relevé des marqueurs ne les voit pas (`_MOTIF_MARQUEUR`, dérivé de `MOTIF_BALISE` : la directive vaut partout, et la masquer d'un seul motif évite que chaque relevé l'écarte à son tour), `_Lecture.relever_signatures` les met dans `cles_composition` et n'en fait que les constats ; elles restent dans la copie, que rien ne remplace ni ne contrôle comme balise restée en clair ; argument inconnu → `directive_inconnue`, en-tête ou pied de page, notes, texte alternatif ou diapositive répétée → `directive_mal_placee`. `forme_directive(role)` (`{{#signature president}}`, partagée avec `signature/emplacements`) ; `roles_signature(cles)` (sur les clés brutes du template, analysé ou non — **le** relevé des signataires) et `constats_signature(roles, *, signable)` → constats `CodeConstatSignature.SIGNATURE_ABSENTE` (`signature_absente`), hors de `CodeConstat`, **non bloquants**, jamais dans une analyse : exposés à part par `types_document.controler_template`. **Conditions par élément** (§15.28) : dans un modèle, une condition qui interroge l'élément reproduit porte sa liste (`GroupeConditionnel.element`, `LigneSlides.element` — et `LigneSlides.groupes` —, `BlocTexte.element`) et se décide pour chaque élément ; hors de son modèle, ou dans les notes d'une diapositive répétée, constat `directive_mal_placee`. Blocs `{{#if}}…{{/if}}` du **texte d'un modèle** (`_Lecture.lire_blocs`) : `TableauRepete.blocs` et `TableauSlidesRepete.blocs` (par cellule de la ligne modèle), `RepetitionDiapositive.textes` (`TexteRepete` : forme d'une diapositive répétée, ses blocs, ses groupes) ; ailleurs, une balise de bloc reste mal placée. `texte_conditionnel` : `BlocTexte` (positions en caractères), `intervalles_retires(texte, blocs, retires)` — blocs retirés, marques des gardés, ligne vidée avec un retour à la ligne, jamais le dernier —, `texte_retenu`, `couper`, `couper_fragments`, `indice_api` / `intervalles_api` (indices de l'API Slides d'un `TexteSlides`). Grammaire des balises d'élément **importée** de `resolution_balises` (`LISTES_PAR_ELEMENT`, `analyser_balise_element`, `champs_element`, `liste_nommee`), jamais recopiée ; dans une ligne de tableau, une clé `<élément>.<champ>` au champ inconnu est un constat `champ_inconnu`. `LISTE_DESIGNEE_PAR_CIBLE` : dans un document de cible intervenant (RM) ou livrable (PVFR), les balises de cet élément désignent toujours l'élément du document — ordinaires partout, jamais une ligne modèle ; le template et sa copie s'analysent avec la même cible. `elements` : `FournisseurElements` (Protocol : `nombre`, `texte`, `nombre_champ` — éléments du champ liste d'un élément —, `manquante_liste_vide`, `optionnel` — phase optionnelle, GEN-16, lue hors des balises) et **la seule** `ElementManquantError(manquante)` — la résolution l'importe et la lève —, sans dépendance. `executeur_docs` (GEN-10, GEN-14) : `requetes_docs(analyse, fournisseur, donnees) -> CompositionDocs` (`requetes`, `retraits` : un bloc ou une ligne retirés, seuls cas où la copie composée est relue ; ligne conditionnelle retirée par `deleteTableRow`, gardée sans sa marque ; blocs d'une cellule de la ligne modèle décidés pour chaque ligne, `cellules_de_l_element`, partagé avec l'exécuteur Slides) — un seul lot, opérations émises de la fin du document vers son début (lignes insérées sous la ligne modèle, remplies, ligne modèle supprimée, en-tête épinglé par `pinTableHeaderRows` ; bloc gardé sans ses balises, retiré entier ; liste encadrée vide → bloc retiré, sinon `ElementManquantError`) — et `composer_docs`, qui l'envoie par `DocsSlidesClient.appliquer`. `executeur_slides` (GEN-10 à GEN-15) : `requetes_slides(analyse, fournisseur, donnees, parametres=None) -> CompositionSlides` — un seul lot (NFR-10 : une CE de 12 phases, grille et échéancier paginés, tient en un `batchUpdate` d'environ 260 requêtes), identifiants des copies imposés (`duplicateObject.objectIds`), copies créées de la dernière à la première, `CompositionSlides.diapositives` dans l'ordre final ; sur le modèle avant duplication : directives retirées des notes (`deleteText`), zone et groupes faux supprimés, lignes conditionnelles de la dernière à la première (`deleteTableRow`, ou `deleteText` de la marque) ; tableau : lignes fixes retirées sauf sur la dernière diapositive, lignes insérées par paquets de 20, remplies (`insertText`, taille de la cellule modèle), ligne modèle supprimée, hauteur posée ; grille (`planifier_grille`) : variantes non retenues supprimées, variante dupliquée par page, balises des cartes remplacées en place (texte inséré à l'intérieur de la balise, qui en prend le style), cartes en trop supprimées, carte d'un élément optionnel remplacée par une copie de la carte « option » déplacée à sa place (`updatePageElementTransform` `RELATIVE`), `CODE_OPTION_SANS_STYLE` sans carte « option » ; diapositive répétée : sur chaque copie, groupes et lignes décidés pour son élément (lignes conditionnelles d'une diapositive répétée toujours réglées copie par copie), blocs du texte coupés par `deleteText` avant tout remplissage, balise d'un bloc retiré ni lue ni attendue, `replaceAllText` limité à la page de chaque copie, taille choisie par `planifier_diapositives` sur le texte final et posée par `updateTextStyle` (au prorata dans un cadre à tailles mêlées) ; échéancier (`planifier_echeancier`, `ParametresEcheancier(duree_recette_intermediaire, duree_recette_finale, date_signature)`) : colonnes de temps insérées ou supprimées puis de largeur égale, unités et dates dans l'en-tête, sur le modèle ; par page : lignes de phase et de recette (`LIBELLE_RECETTE`), barres colorées (`updateTableCellProperties`, couleur de la légende par style), jalons — copies des formes de la légende déplacées, `updatePageElementsZOrder` ; livrable sans phase ou rattaché à une phase absente → `ElementManquantError` ; pagination en dernier (`paginer`) : `{{#continued}}` → « (k/n) » sur les copies d'un même modèle, sommaire (`calculer_sommaire`, une copie garde la section de son modèle) écrit par `replaceAllText`, `CODE_SECTION_RETIREE` pour un renvoi à une section retirée ; `Avertissement(code, message)` (`CODE_TEXTE_DEBORDE`) qui nomme la diapositive à reprendre ; diapositive ou liste facultative vide → supprimée, sinon `ElementManquantError` — et `composer_slides`, qui l'envoie et lève `BalisesElementNonRemplaceesError` pour une balise d'élément qu'aucune copie n'a trouvée. **Planificateurs purs** : dataclasses figées en entrée et en sortie, ni base, ni appel Google, ni syntaxe de template ; « le template porte le style, le code la géométrie ». Longueurs en **points** (`commun.en_emu`, `en_points` sur l'`EMU_PAR_PT` = 12 700 de `integrations/docs_slides_structure` ; Slides rend des EMU), durées en semaines ; `commun.GeometrieImpossibleError` pour un template qui ne laisse pas la place d'un élément, `repartir_equilibre`, `longueur_utf16` (indices de texte des API) et `TOLERANCE` (comparaisons de flottants) partagés. `tableau` (GEN-10) : `planifier_tableau_slides` — capacité de la zone, diapositives de suite à en-tête repris, lignes fixes sur la dernière, répartition équilibrée, hauteur étirée au plus `ETIREMENT_MAXIMAL` (2×) la ligne modèle — et `planifier_tableau_docs`, trivial. `grille` (GEN-11) : `planifier_grille` — plus petite variante qui contient la liste, pagination équilibrée sur une même variante, cartes et variantes à supprimer, marque « option ». `diapositive` (GEN-12) : `choisir_taille` / `planifier_diapositives` — taille entre `TAILLE_MINIMALE_LISIBLE` (10 pt) et celle du modèle, lignes **estimées** (`LARGEUR_MOYENNE_CARACTERE` 0,5 em, `INTERLIGNE` 1,2 em), débordement signalé jamais tronqué (`a_reprendre`). `echeancier` (GEN-13, §15.18) : `planifier_echeancier` — recette après chaque phase qui livre, de `duree_recette_finale` semaines (`core/constants.DUREE_RECETTE_FINALE_SEMAINES_DEFAUT` 2, seul défaut, partagé avec les paramètres et les balises) après la phase finale — `phase_finale(phases)`, la dernière non optionnelle, seule définition du livrable final —, `duree_recette_intermediaire` (`DUREE_RECETTE_INTERMEDIAIRE_SEMAINES_DEFAUT` 1) après les autres, jalons « envoyé » et « validé » (colonne, position), échelle semaine → groupes de 2, 3, 4 → mois (`SEMAINES_PAR_MOIS` 52/12) dans la plage de colonnes, dates d'en-tête depuis la signature (`dates_des_semaines`), styles phase / recette / option, pagination sans séparer une phase de sa recette ; `duree_etude` exclut les options (§15.17), calculée par la fonction `duree_etude(phases, rattachements, …)` que partage la balise `etude.duree_semaines` ; rien n'est écrit dans le JSON. `sommaire` (GEN-15) : `calculer_sommaire`. `conditions` (GEN-14) : `CATALOGUE` des conditions, `evaluer` (donnée absente → `DonneeConditionManquanteError`, jamais faux), `decider(blocs, valeurs, elements=None, *, tolerer_indecidables=False)` (une liste encadrée vide retire son bloc ; les englobants d'abord : un bloc dont un englobant — `BlocConditionnel.parents`, que l'analyse relève dans `AnalyseDocs.parents` / `AnalysePresentation.parents` — est retiré part sans que sa condition soit lue ; un `BlocConditionnel.element` se décide pour chaque élément sur le fournisseur, `valeurs_element` → `DecisionBlocs.par_element`, `retires(liste, index)`, `retires_partout()` — ce que la préparation écarte), `decider_analyse(analyse, elements, donnees, *, tolerer_indecidables=False) -> (nombres, decision)` — **la** construction de la décision, appelée par les deux exécuteurs et `preparation.sans_les_balises_retirees` —, `cles_retirees(portees, supprimes)` — balises dont chaque occurrence part avec un bloc retiré, que la préparation n'exige pas ; un cas binaire n'y ajoute pas de condition, c'est une donnée que `is` interroge (`acompte.actif`, `etude.type_client`…) |
| `services/signature/` — signature électronique (Lot 3, SIG-01 à SIG-10), paquet : `envoi`, `suivi`, `sortie`, `emplacements` | **Réel + testé** (fournisseur factice, HubSpot et annuaire simulés). **`envoi`** : `fournisseur_actif()` (fabrique `integrations.signature.fournisseur_signature`, `409 signature_desactivee` si `aucun`) ; `document_a_envoyer` (`sortie.envoyable` — nature signable, document généré —, brouillon, aucun envoi ouvert — `409 document_non_signable` / `signature_en_cours`) ; `signataires_prevus` → `SignatairePrevu(ordre, role, prenom, nom, email, refus)` — le président (`contexte_etude.lire_coordonnees_president`, `ROLE_PRESIDENT`), puis le contact « Signataire » (`resolution_balises.contact_unique`, la règle « un et un seul » partagée avec la génération) ou l'intervenant (`documents.hubspot_contact_id`), selon `DefinitionNature.role_destinataire`, propriétés lues par `coherence_json.texte_hubspot` ; `apercu` (sans écriture ni resynchronisation) ; `envoyer` (MET-10 au titre de `ACTION_GENERATION`, le président lu pendant ce temps, la contrepartie après ; export PDF dont les octets reviennent de l'export — `export_pdf.PdfExporte` —, `trouver_emplacements`, dossier créé `envoye` et validé **avant** l'appel, puis id externe + suivi rendu par le prestataire + document `brouillon → envoye` (`statuts_document.appliquer`, voie signature) + audit en une transaction ; compensations : dossier supprimé si l'appel échoue nettement (`4xx`, refus avant appel) ; issue **incertaine** (délai, réseau, `5xx` — `_issue_incertaine`) : demande cherchée par sa référence (`FournisseurSignature.retrouver`) — trouvée, l'envoi se termine ; absente, dossier supprimé ; recherche en échec, dossier laissé ouvert sans identifiant pour le balayage, `502` qui le dit ; demande annulée chez le prestataire puis dossier supprimé — ou clos `annule` si l'annulation échoue — si l'écriture échoue ; `409 credits_insuffisants` ; contrepartie intervenant sans `hubspot_contact_id` : refus « aucun intervenant désigné ») ; `annuler`, `relancer` (`409 aucun_envoi_en_cours`, `409 signature_terminee` quand le prestataire a déjà clos — code `statut_incompatible` — : son issue est appliquée ; dossier d'un autre fournisseur que celui configuré : `relancer` → `409 fournisseur_change`, `annuler` → clôture locale sans appel, `suivi.MOTIF_FOURNISSEUR_CHANGE` ; envoi interrompu : `annuler` lève le doute par `suivi.reprendre_envoi`, `relancer` → `409`). Audit de relance : échéance lue sur `DossierSignature.expire_le`. **`suivi`** : `appliquer_statut(db, dossier_id)` — **chemin unique** du rappel et du balayage, relit toujours le statut chez le prestataire ; `lire_dossier_ouvert` (dossier, document et étude en une requête, transaction rendue avant les appels réseau) ; dossier ouvert : suivi réécrit s'il a changé ; signé : dossier Drive du document et téléchargements (PDF signé, certificat si `telecharger_certificat` existe) ensemble, puis les deux dépôts ensemble, puis `clore` ; `clore` (mise à jour conditionnelle du dossier ouvert, transition `statuts_document.appliquer` si `transition_autorisee`, `signe_le` réel, audit membre ou système, `commit`) ; `traiter_rappel(jeton)` (empreinte SHA-256, session propre, jamais levant), `jeton_connu(db, jeton)` (limiteur de la route) ; `normaliser(etat, roles)` / `roles_par_ordre(suivi)` (rôle absent ou inconnu rattaché par l'ordre au rôle enregistré, sinon signataire écarté — appliqué avant toute persistance) ; certificat : toute erreur, au téléchargement ou au dépôt, journalisée et tolérée ; envoi interrompu : `reprendre_envoi` (`retrouver` par l'`id` du dossier — trouvé : `rattacher`, document `brouillon → envoye`, audit système `repris` ; absent : `clore_sans_appel`, `MOTIF_ENVOI_INTERROMPU`) ; `balayer()` (envois interrompus d'abord, puis dossiers ouverts), `boucle_balayage`, `demarrer_balayage()` (lancé par `main.py::lifespan`, annulé à l'arrêt ; aucun si signature désactivée ou `SIGNATURE_BALAYAGE_MINUTES=0`) ; `CHEMIN_RETOUR`, `url_retour(jeton)` (`ADMIN_BASE_URL` + `/api/v1/signature/retour/{jeton}`), `suivi_json` (ordre, rôle, statut, date — MET-18). **`sortie`** : `derniers_dossiers(db, ids)` (une requête par page), `envoyable(document)` (**la** règle : nature signable, document généré), `signature_out(document, dossier)` → `SignatureDocumentOut` (actions selon l'état seul — nature, origine, statut, envoi ouvert, `signature_disponible` —, dans l'ordre `envoyer` ; `relancer`, `annuler` ; `annuler` seul pour un envoi interrompu ; les droits sont ceux de l'écran, que les routes exigent ; une entrée de suivi hors contrat est écartée et journalisée, jamais une `500`), `apercu_signature_out`, `en_signature`. **`emplacements`** : `trouver_emplacements(pdf, roles=ROLES_SIGNATURE) -> dict[str, EmplacementSignature]` : chaque directive de signature (`rendus.marqueurs`) retrouvée dans le PDF exporté par **pypdf** (visiteur de texte de `extract_text`, fragments d'une page recollés sans blanc — l'export de Google découpe le texte), `EmplacementSignature(page, x, y)` de l'interface neutre — page à partir de 1, origine de la ligne de base de la directive en points PDF, origine de la page **en bas à gauche** (matrice courante appliquée ; hypothèse à confirmer avec LiveConsent, `coordinates_type=pdf`) ; abscisse estimée (`LARGEUR_MOYENNE_EM` 0,5 em par caractère) quand du texte précède la directive dans son fragment ; directive absente ou en double → `EmplacementSignatureError(role, occurrences)` (traduite par l'envoi en `409 emplacement_signature_absent`, `details.directive`). Calcul pur, à faire tourner hors de la boucle. |
| Front admin, carte HubSpot | **Réels** sur les parcours des deux lots, phasage (§5.6) et génération (§5.5) compris — côté admin depuis la vue d'une étude (ADM-06) et par la page de dépôt `/phasage/depot` (AUTH-09), côté carte par `components/phasage` et `components/generation`. L'admin et la carte ont leurs tests vitest — la carte par l'exécuteur du SDK (`@hubspot/ui-extensions/testing`, `hubspot-card/README.md` § « Tests de la carte ») : aiguillage d'états, erreurs, client ; son contrat est gardé par `tests/test_contrat_carte.py`, qui exige qu'une route de carte servie soit appelée et qu'un champ servi soit lu |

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
n'en ayant pas encore (cahier §3.4). À la livraison des deux lots, il ne restait aucun marqueur
`TODO(Lot 2` : les trois qui avaient survécu ne désignaient plus une fonctionnalité manquante
mais un reste à trancher — une lecture HubSpot tracée dans l'audit sans usage, deux fonctions
utilitaires que le lot n'a finalement pas appelées —, et ils ont été tranchés à la clôture. La
**génération composée**, ajoutée au Lot 2 le 2026-10-19 (cahier §5.7), en a porté de nouveau
le temps de sa livraison ; `services/rendus/` n'en porte plus depuis que l'exécuteur Slides
compose grille, échéancier et sommaire. Un marqueur dont le motif a disparu se retire : il
mentirait sur l'état.

Un endpoint stub répond `501` via `AppError("not_implemented", …)` — jamais `200` avec une donnée
inventée. Un stub ne ment pas sur son état, et il **cite l'exigence qu'il porte** : un stub sans
exigence identifiée est un écart, pas une décision. `backend/tests/test_stubs.py` dérive
l'inventaire des stubs du code (analyse AST des appels à `not_implemented`) et fait échouer la suite
si l'un d'eux échappe à cette règle.

---

## 2. Organisation du dépôt

```
etic-docs/
  CAHIER_DES_CHARGES.md      # source de vérité fonctionnelle (existant)
  DATABASE.md                # schéma + ERD (existant, tenu à jour avec alembic/versions/)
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
    demo-locale.sh, demo_proxy_mock.py  # admin local avec données de démo (skill /demo-locale)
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
FastAPI, Pydantic v2 + `pydantic-settings`, SQLAlchemy 2.x (`Mapped`/`mapped_column`), Alembic, `psycopg` v3, `httpx`, `tenacity`, `itsdangerous`,
`google-api-python-client` + `google-auth`, `python-multipart`, `anthropic` (SDK officiel du
fournisseur d'IA, INT-08 — il embarque son propre client HTTP, `httpx2`, distinct du `httpx` des
autres intégrations).
Dev : `pytest`, `pytest-xdist`, `respx`, `ruff` (lint **et** format, ligne à **100**), `pip-audit`.

Nommage du code en **français** quand il porte du vocabulaire métier (`etude`, `numero`,
`resynchroniser`), en anglais pour le vocabulaire technique traversant (`get_db`, `require_permission`).
Les **codes d'erreur machine** sont en anglais ; les **messages utilisateurs** en français.

### 3.2 `core/config.py`

```python
class Settings(BaseSettings):  # pydantic-settings, env_file=".env"
    ...

@lru_cache
def get_settings() -> Settings: ...

def check_startup_configuration(settings: Settings) -> None:
    """Lève RuntimeError si un secret requis est absent ou resté au placeholder du dépôt.

    Appelée dans le lifespan AVANT que l'app serve la moindre requête (NFR-02).
    Une API qui répond « healthy » avec des sessions forgeables est le pire mode de panne.
    """
```

Variables (toutes documentées dans `.env.example`) :

| Variable | Rôle |
|---|---|
| `APP_ENV` | `dev` \| `staging` \| `prod` — `/docs` désactivé si `prod` |
| `LOG_LEVEL` | niveau des logs structurés (NFR-08) |
| `DATABASE_URL` | `postgresql+psycopg://…` — base `eticdocs`, rôle **applicatif** `eticdocs_app` (`DATABASE.md` §9) |
| `DATABASE_URL_OWNER` | idem avec le rôle **propriétaire** `eticdocs_owner` — réservé aux migrations Alembic (DDL). Absente en exécution normale : `alembic/env.py` retombe alors sur `DATABASE_URL`. Cette séparation est ce qui garantit **au niveau base** que l'application ne peut ni modifier ni supprimer une entrée d'audit (NFR-04) |
| `SESSION_SECRET` | signature du cookie de session de l'admin — son seul usage |
| `ENCRYPTION_KEY` | chiffrement au repos (jetons de session, clé API du fournisseur d'IA) : 32 octets en hexadécimal (`openssl rand -hex 32`), validés comme `parse_key` d'ETIC Members, **exigés hors dev**, **distincts** de `SESSION_SECRET` (démarrage refusé sinon). Aucune lecture d'une ancienne clé : la changer ferme les sessions et impose de ressaisir la clé Claude |
| `ADMIN_BASE_URL` | `https://docs.etic-insa.com` — base des liens profonds (HUB-05) |
| `CORS_ORIGINS` | origines autorisées du front admin (CSV) |
| `ETIC_MEMBERS_API` | `https://auth.etic-insa.com` |
| `ETIC_MEMBERS_AUTHORIZE_URL` | `https://auth.etic-insa.com/api/v1/auth/sso/authorize` |
| `ETIC_APP_CODE` | `eticdocs` |
| `ETIC_APP_SECRET` | secret d'application ETIC Members — **jamais** côté navigateur |
| `HUBSPOT_APP_SECRET` | secret client de l'app privée — vérification de signature v3 (AUTH-03) |
| `HUBSPOT_PRIVATE_APP_TOKEN` | jeton de l'app privée (lecture CRM, INT-01/INT-02) |
| `HUBSPOT_API_BASE` | `https://api.hubapi.com` |
| `HUBSPOT_PORTAL_ID` | Hub ID du portail ETIC — seul portail dont la carte est acceptée (AUTH-03) ; exigé hors `dev` |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | JSON du compte de service (INT-05) |
| `GOOGLE_SHARED_DRIVE_ID` | identifiant du Drive partagé « ETIC Docs » |
| `GOOGLE_DRIVE_ROOT_FOLDER_ID` | dossier racine de l'arborescence dans ce Drive (INT-03) ; vide = racine du Drive partagé |
| `SIGNATURE_FOURNISSEUR` | `aucun` \| `factice` \| `liveconsent` ; défaut `factice` en `dev` (double sans réseau), `aucun` ailleurs (envoi désactivé, action non proposée) ; `factice` refusé au démarrage hors `dev`. Valeur retenue : `Settings.fournisseur_signature`, `Settings.signature_disponible` ; lue par la fabrique `integrations.signature.fournisseur_signature` (`SignatureDesactiveeError` pour `aucun`) |
| `SIGNATURE_BALAYAGE_MINUTES` | période du balayage de secours des envois en signature ouverts (`services/signature/suivi.py`, lancé par le `lifespan`) ; 60 par défaut, `0` le désactive — la suite de tests le pose à `0` |
| `LIVECONSENT_API_BASE` | `https://api.liveconsent.com/LCSWS` — en HTTPS hors `dev` |
| `LIVECONSENT_USERNAME`, `LIVECONSENT_DEVELOPER_KEY`, `LIVECONSENT_SECRET_KEY` | compte, clé développeur et clé secrète LiveConsent (`INTEGRATIONS.md` §4) ; exigés hors `dev` quand le fournisseur est `liveconsent` ; jamais journalisés |
| `EXTERNAL_TIMEOUT_SECONDS` | timeout par défaut des appels externes (NFR-07), défaut `10` — celui des lectures Google aussi |
| `EXTERNAL_MAX_RETRIES` | tentatives supplémentaires (NFR-07), défaut `2` |
| `GOOGLE_TIMEOUT_COPIE_SECONDS` | délai d'une copie de template (`files.copy`), défaut `20`, moins de `90` ; jamais rejouée |
| `GOOGLE_TIMEOUT_LOT_SECONDS` | délai d'un lot Docs ou Slides (`batchUpdate`), défaut `20`, moins de `90` ; jamais rejoué |
| `GOOGLE_TIMEOUT_EXPORT_SECONDS` | délai d'un export PDF (`files.export`), défaut `40`, moins de `90` ; jamais rejoué |
| `AUTH_MODE` | `etic_members` (défaut) \| `mock` — **`mock` réservé aux tests**, refusé si `APP_ENV=prod` |

`AUTH_MODE=mock` ne désactive **jamais** la vérification de signature HubSpot en production
(NFR-01) : la garde de démarrage rejette `APP_ENV=prod` combiné à un mode de contournement.

### 3.3 `core/errors.py` — enveloppe unique

```json
{ "error": { "code": "forbidden", "message": "Permission insuffisante.",
             "details": { "required_permission": "eticdocs.manage" } } }
```

```python
class AppError(Exception):
    def __init__(self, code: str, message: str, http_status: int = 400,
                 details: dict | None = None) -> None: ...

def unauthenticated(message=..., **details) -> AppError   # 401
def forbidden(message=..., **details) -> AppError         # 403
def not_found(message=..., **details) -> AppError         # 404
def conflict(message=..., **details) -> AppError          # 409
def invalid_request(message=..., **details) -> AppError   # 400
def not_implemented(message=..., **details) -> AppError   # 501
def register_exception_handlers(app: FastAPI) -> None
```

`register_exception_handlers` installe quatre handlers (et `main.py` deux autres, pour
`IntegrationError` et `DebitDepasseError`) : `AppError`, `RequestValidationError`
(erreurs Pydantic **assainies** — on garde `loc`/`type`/`msg`, on **jette les valeurs saisies**),
`HTTPException`, et un filet `Exception` qui journalise la trace côté serveur et renvoie un
`internal_error` nu. **Jamais** de trace, de secret, de jeton ni d'interne SQL dans une réponse.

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
limiteur d'ETIC Members — même règle (plafond par IP **et** plafond global par chemin, fenêtre
glissante de 60 s), même lecture de l'IP (`scope["client"]`, déjà réécrit par
`uvicorn --proxy-headers` depuis le `X-Forwarded-For` que Traefik écrase, §12), même réponse
`429 rate_limited`. Middleware ASGI juste à l'intérieur de la corrélation : il passe **avant**
toute authentification, et son 429 porte `X-Request-ID` et les en-têtes CORS. **Écart volontaire
avec ETIC Members, à y reporter** (audit sécurité du 2026-10-21) : l'IP est contrôlée d'abord, et
une requête refusée par son plafond d'IP n'est pas décomptée dans le global — sinon une seule
source saturait le global et rendait `429` à tout le monde. Pour `/api/v1/carte/*`
(`RegleDebit.global_apres_verification`), le middleware n'applique que le plafond par IP : le global
ne compte que les requêtes à signature valide, décomptées par `decompter_global` dans
`get_principal_carte`, juste après `verifier_requete_carte` ; son dépassement lève `DebitDepasseError`,
que `main.py` rend par `reponse_debit_depasse`, la même réponse que le middleware. Même règle pour
le rappel de signature (`/api/v1/signature/retour/*`, 30 / 120) : la route ne décompte au global
qu'un jeton **connu** ; un jeton inconnu tombe sous `RegleDebit.par_ip_echec` (5 par minute et
par IP, `decompter_echec`) — des jetons au hasard ne privent plus les vrais rappels du global.
IP lue par `ip_client(scope)`, partagée par le middleware et la route. Plafonds
(`REGLES_DEBIT`, par IP / global, par minute) : `/api/v1/auth/login` 30 / 300 (anonyme, démarre
un SSO) ; `/api/v1/carte/*` 60 / 120, **un seul compteur** pour toutes les routes de carte ;
`/api/v1/incoherences/verifier` 5 / 10 (relit dans HubSpot la transaction de chaque étude) ;
`/api/v1/phasage/depot` 10 / 300 — la seule route anonyme qui reçoive un fichier : le plafond par
IP borne une source (l'IP y est celle du navigateur), le global, propre à la route et large, ne
protège que le serveur — serré, quelques IP sans jeton suffisaient à rendre `429` à tous les
dépôts légitimes. La
carte est limitée par IP et non par `hubspot_user_id` : l'identifiant n'est pas vérifié à ce
stade, et l'IP vue est celle de la sortie de `hubspot.fetch`, partagée par tous les
utilisateurs — le plafond par IP y est de fait un plafond de trafic de la carte, aligné sur le
plafond qu'ETIC Members applique à `/authz/permissions`. Compteurs en mémoire du processus
(contrainte d'un seul worker, §12), purgés entre deux tests (`reinitialiser_limitation_debit`).

`schemas/common.py` fournit `Paginated[T] = { items, total, limit, offset }`, `OkResponse`, et le
modèle d'enveloppe d'erreur **déclaré dans l'OpenAPI** (`responses=` à l'inclusion des routeurs) —
le front branche sa logique sur `error.code`, donc un code renommé casse la compilation du front.

Toute liste paginée accepte en outre `?tri=<clé>&sens=asc|desc`. Les clés sont un `Literal` du
schéma de la liste (`TriEtudes`, `TriDocuments`, `TriIncoherences`, `TriAudit`), miroir de la
table `TRIS` de son service — un test garde les deux alignés — et `services/tri.py` traduit la
paire en `ORDER BY` (valeurs absentes en fin de liste, identifiant en départage ; `NULLS LAST`
posé seulement là où un `NULL` peut survenir, pour que PostgreSQL parcoure l'index à rebours
plutôt que de trier la table). `tri.paginer` sert toutes les listes : filtres écrits une fois,
total compté en sous-requête sur eux, jointures de tri et chargements ajoutés à la page seule.
Le front dérive
de ces `Literal` ses en-têtes de colonne triables. Études et documents acceptent aussi une saisie
libre `?recherche=` (jokers `%`/`_` neutralisés).

### 3.4 `core/logging.py` — observabilité (NFR-08)

Logs **structurés JSON**, niveau configurable. `correlation_id` porté par un `ContextVar`, posé par
`CorrelationIdMiddleware` depuis l'en-tête `X-Request-ID` ou un `uuid4`, réémis en réponse et
injecté dans chaque enregistrement de log **et** dans `evenements_audit.correlation_id`.
Les erreurs d'intégration portent le nom du service externe (`service="hubspot"`).
**Jamais** de jeton ni de secret journalisé.

Le formatter masque les `extra` à clé sensible **et les valeurs de toute query string** citée dans
une ligne (message, trace, `extra` textuel) : `?code=***&state=***`. C'est ce qui rend sûr le log
d'accès d'uvicorn, conservé faute de log de requête applicatif — il écrirait sinon le `code` et le
`state` du retour SSO et le `userEmail` de chaque appel de la carte (NFR-05). `configure_logging`,
appelée par `create_app()`, y fait passer `uvicorn.access` dans tous les modes de lancement, et
ramène `httpx`/`httpcore` à `WARNING` (leur ligne `INFO` cite l'URL de chaque appel sortant, dont la
recherche d'annuaire par e-mail). Tests : `tests/test_logging.py`.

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

Valeurs partagées, alignées sur `DATABASE.md` §2 — **valeurs stockées en ASCII sans accent** :

```python
PERMISSION_MANAGE = "eticdocs.manage"   # AUTH-02, AUTH-08 — seul droit qui ouvre l'admin
PERMISSION_WRITE  = "eticdocs.write"    # AUTH-02 — écritures de la carte
PERMISSION_READ   = "eticdocs.read"     # AUTH-02 — lectures de la carte
IMPLICATIONS_PERMISSIONS = {PERMISSION_MANAGE: {PERMISSION_WRITE, PERMISSION_READ},
                            PERMISSION_WRITE: {PERMISSION_READ}}  # droits cumulatifs
STATUTS_DOCUMENT  = ("brouillon", "envoye", "signe")           # DATA-03
FAMILLES_DOCUMENT = ("commercial", "contractuel", "intervenant", "tresorerie", "autre")
ROLES_METIER      = ("client", "intervenant", "signataire", "payeur")
ACTEUR_TYPES      = ("membre", "systeme")
# §15.15 — d'où vient ce qu'une balise affiche ; six provenances désignent un objet HubSpot
PROVENANCES_BALISE = ("transaction", "entreprise", "client", "signataire", "payeur",
                      "intervenant", "etude", "phasage", "annuaire", "avenant")
OBJETS_HUBSPOT_PAR_PROVENANCE = {"transaction": "deals", "entreprise": "companies",
                                 "client": "contacts", "signataire": "contacts",
                                 "payeur": "contacts", "intervenant": "contacts"}
# Lus par la résolution des balises, pure : déclarés ici, réexportés par
# `integrations/hubspot.py` et `services/parametres.py`
PROPRIETE_CHEF_PROJET, PROPRIETE_RESPONSABLE_SUIVI, PROPRIETE_CIVILITE_CONTACT
DUREE_RECETTE_INTERMEDIAIRE_SEMAINES_DEFAUT = 1   # ADM-04, seul défaut (échéancier, balises)
DUREE_RECETTE_FINALE_SEMAINES_DEFAUT = 2
DELAI_VALIDITE_PROPOSITION_JOURS_DEFAUT = 30
```

Leurs **libellés** d'affichage (« Envoyé », « Transaction renommée »…)
vivent en un seul endroit, `core/libelles.py`, et l'API les sert à côté des codes (champs
`*_libelle` : `statut_libelle`, `nature_libelle`, `type_contrat_libelle`,
`famille_libelle`, `role_destinataire_libelle`, `action_libelle`, `acteur_type_libelle`, et
`details.service_libelle` d'un `502`). Ni l'admin ni la carte ne traduisent un code pour
l'afficher ; seules les options des listes déroulantes de l'admin en gardent une copie,
confrontée mot pour mot au backend par `tests/test_libelles.py`.

---

## 4. Modèle de données

`DATABASE.md` fait foi. Contraintes d'implémentation :

- **PK** : `mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True,
  autoincrement=True)` dans les modèles ; les migrations déclarent explicitement
  `sa.Identity(always=True)` (conforme à `DATABASE.md` §2). `parametres` a une clé naturelle `cle`.
- **Types portables** (`models/base.py`) — c'est ce qui permet de faire tourner toute la suite de
  tests sur **SQLite en mémoire**, sans conteneur :
  `JSONBType = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")`,
  `TimestampMixin` (`created_at`/`updated_at` en `DateTime(timezone=True)`, `updated_at` posé par
  `onupdate=now()` et jamais par un service), `Base` déclarant la **convention de nommage**
  `pk_/uq_/fk_/ck_/ix_` (`DATABASE.md` §2) et `eager_defaults` — les valeurs calculées par la base
  reviennent par `RETURNING`, sans `SELECT` après le `flush`.
- **Index Postgres-only** — GIN `jsonb_path_ops` et index d'expression sur `payload`
  (`ix_etudes_json_payload`, `ix_etudes_json_date_signature`, `ix_etudes_json_date_fin`) : déclarés
  **uniquement dans la migration Alembic**, jamais dans les métadonnées SQLAlchemy, sans quoi
  `create_all()` casse sur SQLite. Les noms d'index de `DATABASE.md` §5 font foi ; là où la
  convention automatique ne les produit pas (`ix_evenements_audit_cible`), l'index est **nommé
  explicitement**.
- **Listes contrôlées** : `CHECK` + validation Pydantic, jamais d'`ENUM` PostgreSQL.
- **Aucune colonne de contenu binaire** (INT-04) — les fichiers vivent sur le Drive.
- Un modèle par fichier, tous ré-exportés par `models/__init__.py` (Alembic autogenerate en dépend).

Migrations : **une seule tête**, numérotation lisible (`0027_types_reference_….py`) au-dessus du
schéma de départ `0026_schema_de_depart.py` (`DATABASE.md` §8), `downgrade` implémenté,
`DATABASE.md` mis à jour **dans le même commit**. Le seed (`seeds/seed.py`), *create-only*, pose
les paramètres et les seize **types de référence** de `core/natures.py` avec leurs liens d'avenant
de départ (`semer_types_reference`, `DATABASE.md` §7) — un redéploiement n'écrase jamais ce qu'un
administrateur a modifié, et recrée un type de référence manquant. Les types libres (factures…)
s'administrent. La suite de tests, sans seed (`create_all`), sème ces types par la fixture
`types_reference`, et `type_reference(code, **modifications)` en tire un, modifié pour le test ;
`make_type_document` ne fabrique que des types libres et refuse un code de nature.

---

## 5. Authentification et droits

### 5.1 Admin web — SSO ETIC Members (AUTH-01, AUTH-02, AUTH-08)

Contrat de référence : `docs/etic-members/AUTHENTICATION.md`. **Rien n'en est dupliqué ni deviné.**

Flux : `/api/v1/auth/login` génère un `state` aléatoire (43 caractères, anti-CSRF) et un
`code_verifier` PKCE, les mémorise en session avec leur horodatage et redirige vers
`ETIC_MEMBERS_AUTHORIZE_URL?app=…&redirect_uri=…&state=…&code_challenge=…&code_challenge_method=S256`
(endpoint de l'API d'ETIC Members, réponses `302`) → `/api/v1/auth/callback` vérifie le `state`
(temps constant, usage unique, **10 min** au plus), échange le code avec le `code_verifier` via
`POST /api/ext/v1/sso/token` (serveur-à-serveur, en-têtes `X-Application-Code` /
`X-Application-Secret`), puis ouvre **la session du satellite**. Le jeton d'accès n'est jamais
décodé : identité et droits viennent de la réponse de `/sso/token` et de l'introspection.

Session, en deux étages (`auth/session.py`) :

- **Cookie** `eticdocs_session` (`SessionMiddleware` Starlette, `httponly=True`, `same_site="lax"`,
  `https_only=True` hors `dev`, 12 h). Il est **signé, pas chiffré** — un décodage base64 en livre
  le contenu : il ne porte donc que l'état transitoire du SSO (`state`, `code_verifier`,
  horodatage, `redirect_uri`, chemin de retour, liage en cours) et une **clé opaque** de 256 bits.
- **Session serveur**, table `sessions_admin` (`DATABASE.md` §4.10) : jeton d'accès et jeton de
  rafraîchissement ETIC Members, **chiffrés au repos** (AES-256-GCM, clé dérivée de
  `ENCRYPTION_KEY` par HKDF, liée à la ligne) — primitive partagée, `core/chiffrement.py`, avec
  les secrets d'intégration des paramètres (`DATABASE.md` §4.8, NFR-02), chaque usage ayant son
  **contexte HKDF** : la même clé d'infrastructure ne chiffre jamais deux choses avec la même
  clé dérivée. `ENCRYPTION_KEY` est **dédiée** au chiffrement, comme la clé de sauvegarde
  d'ETIC Members : `SESSION_SECRET` ne fait que signer, et chacun des deux tourne sans casser
  l'autre. Une session devenue indéchiffrable (clé changée) est supprimée : on se reconnecte. Plus l'empreinte SHA-256 de la clé du cookie et les échéances.
  Clé neuve à chaque connexion ; sessions échues purgées à chaque ouverture ; durée absolue 12 h,
  jamais prolongée. Le secret d'application ne quitte jamais le backend.

Rafraîchissement (`AUTHENTICATION.md` §3.8) : **proactif**, 5 min avant l'échéance du jeton
d'accès, ou après une introspection inactive ; **sous
verrou** par session (un seul processus uvicorn : verrou mémoire), la session relue sous verrou
pour ne jamais représenter un jeton déjà consommé ; les deux jetons remplacés et validés dans une
transaction propre. `invalid_grant` → session supprimée → 401. ETIC Members injoignable alors que
le jeton vit encore → requête servie, rafraîchissement reporté.

Révocation : par **introspection à chaque requête** (`POST /api/ext/v1/sso/introspect`), pas par
`exp`. Cache mémoire **30 s maximum**, jamais au-delà de `exp`, **5 s** pour un `active: false`,
borné en taille (entrées expirées évincées d'abord) — ce cache borne le délai de révocation. Des
requêtes concurrentes qui manquent le cache partagent **un seul** appel amont : c'est ce qui tient
ETIC Docs loin du plafond de 600 introspections/min par IP d'ETIC Members. Un jeton actif émis pour une autre application (`app_code`) est traité comme
inactif. Déconnexion : `POST /sso/revoke` (au mieux) puis suppression de la session serveur — un
cookie copié avant ne rouvre rien. Statut : seul `active` passe, `alumni` et `disabled` sont
refusés comme côté carte (`verifier_statut_membre`).

Transport : un client HTTP **partagé** par base d'URL (`integrations/base.py::client_http_partage`,
keep-alive 150 s — la carte est ouverte à quelques minutes d'intervalle, pas en rafale —, fermé au `lifespan`, partagé aussi par l'annuaire et HubSpot) ; identifiants d'application passés à chaque appel, jamais
portés par le client — une instance de client n'a rien à fermer. Les appels qui bloquent une
requête utilisateur ont un **budget** de 8 s, nouvelles tentatives comprises
(`integrations/base.py::BUDGET_APPEL_INTERACTIF_SECONDES`, commun au SSO, à l'annuaire et à
HubSpot) : un `Retry-After` long rend un 502 immédiat. HTTPS exigé hors
`dev` pour `ETIC_MEMBERS_API` et `ETIC_MEMBERS_AUTHORIZE_URL` (garde de démarrage).

Erreurs amont (`auth/etic_members.py::traduire_erreur_sso`) : la décision porte sur `error.code` de
l'enveloppe d'ETIC Members, lu par `integrations/base.py`. `invalid_grant` à l'échange ou au
rafraîchissement → 401 `relancer_authorize` ; `invalid_request` → 502 et log `error` (bug d'ETIC
Docs, jamais une déconnexion) ; `403 member_disabled` à l'échange → 403 « compte désactivé »,
`403 application_revoked` et tout autre `401`/`403` → 502 et alerte `critical` ; `server_misconfigured` → 502 et alerte `critical`,
session conservée ; `429`/`5xx` → rejoués puis 502, session conservée.

Liage depuis la carte (AUTH-05) : la liaison locale écrite par `POST /auth/liage/confirmer`
(bouton « Lier » de la page de confirmation, §5.2), la même requête inscrit l'identifiant
d'utilisateur HubSpot sur la fiche du membre (`PATCH /api/ext/v1/me`, avec **son** jeton d'accès,
scope `eticmembers.directory.link`). Au mieux : un `409`, `403` ou `401` est journalisé et ne défait
pas le liage local.

```python
# auth/etic_members.py
class EticMembersClient:
    def url_authorize(self, redirect_uri: str, state: str, *, code_verifier: str) -> str: ...  # PKCE S256
    async def echanger_code(self, code: str, redirect_uri: str, *, code_verifier: str) -> JetonSSO: ...
    async def rafraichir(self, refresh_token: str) -> JetonSSO: ...  # non rejoué (rotation)
    async def revoquer(self, refresh_token: str) -> None: ...        # déconnexion
    async def inscrire_hubspot_id(self, access_token: str, hubspot_id: str) -> None: ...  # PATCH /me
    async def introspecter(self, token: str) -> Introspection: ...   # cache 30 s, appel partagé

# auth/deps.py
@dataclass(frozen=True)
class Principal:
    membre_id: str
    email: str | None
    permissions: frozenset[str]
    is_superadmin: bool
    origine: Literal["admin", "carte"]
    hubspot_user_id: str | None = None

    def a_permission(self, code: str) -> bool: ...

async def get_principal(request: Request, db: Session) -> Principal: ...  # session admin
def require_permission(code: str) -> Callable[..., Awaitable[Principal]]: ...  # sur get_principal
Gestion = Annotated[Principal, Depends(require_permission(PERMISSION_MANAGE))]
```

`require_permission` est la **dépendance de garde unique** des routes de l'admin, qu'elle
authentifie par la session (`get_principal`) : aucune route protégée « à la main » dans un
handler — les routeurs de l'admin importent l'alias `Gestion`. La carte a sa propre garde,
`get_principal_carte` (§5.2). Les gardes restent `async` (elles attendent ETIC Members) et passent
tout accès base par `run_in_threadpool` : SQLAlchemy est synchrone, et un aller-retour
PostgreSQL exécuté sur la boucle d'événements bloquerait toutes les requêtes du worker. La
session admin est lue par la `SessionDb` de la requête ; seules les écritures qui doivent
survivre à son rollback (rafraîchissement, suppression de session) ont leur propre transaction.
Le 403 porte `details.required_permission`. `is_superadmin` est traité ici (les
permissions d'un superadministrateur sont déjà développées dans la liste — le wildcard `*`
n'apparaît jamais). Les trois droits sont **cumulatifs** (`manage ⇒ write ⇒ read`, AUTH-02) :
`Principal.permissions_effectives` applique `IMPLICATIONS_PERMISSIONS`, et c'est cette liste
développée que `a_permission` consulte et que `/auth/me` et la carte reçoivent. Prévoir
`permissions: []` : tout membre actif peut se connecter, l'identité ne confère aucun droit en soi. **Le serveur fait autorité, toujours** ; les gardes côté interface sont
cosmétiques.

**L'admin est réservée à `manage` (AUTH-08).** Toutes les routes de données de l'admin (§7) sont
gardées par `require_permission(PERMISSION_MANAGE)`, consultations comprises ; seules les routes
`/auth/*` restent ouvertes à toute session, pour que l'interface puisse afficher son profil à un
membre sans `manage`. `eticdocs.read` et `eticdocs.write` ne servent que la carte (§5.2). Le test structurel
`test_auth08_aucune_route_admin_sans_garde_manage` parcourt l'arbre de dépendances de l'application
et échoue si une route de l'admin échappe à cette garde.

### 5.2 Carte HubSpot — requêtes signées (AUTH-03 à AUTH-06)

```python
# auth/hubspot_signature.py
def verifier_signature_v3(*, methode: str, uri: str, corps: bytes,
                          signature: str, horodatage: str, secret: str,
                          tolerance_secondes: int = 300) -> None:
    """Signature v3 HubSpot : base64(HMAC-SHA256(secret, methode + uri + corps + horodatage)).

    Comparaison en temps constant (hmac.compare_digest). Rejette un horodatage hors tolérance
    (rejeu). Lève AppError('unauthenticated', 401) — AVANT tout traitement métier (AUTH-03/NFR-01).
    """

# auth/deps.py
async def get_principal_carte(request: Request, db: Session) -> Principal: ...
```

`get_principal_carte` : (1) vérifie la signature ; (2) refuse un paramètre d'identité en double
(`401`, `raison="identite_hubspot_ambigue"`), vérifie que le `portalId` signé est celui
d'ETIC (`HUBSPOT_PORTAL_ID`, sinon `401 unauthenticated`, `raison="portail_inattendu"`) et résout
le `hubspot_user_id` ; (3) cherche la `liaison_compte` ; (4) à défaut, tente le **rapprochement
automatique par `hubspot_id`** (AUTH-04) via l'annuaire et persiste la liaison,
`methode="rapprochement_hubspot_id"` ; (5) à défaut, lève `account_link_required` (401) — la carte
propose alors le liage SSO (AUTH-05, liage `methode="sso"`). Les droits appliqués sont ceux du compte ETIC Members lié (AUTH-06) : les
lectures de la carte exigent `eticdocs.read`, ses écritures `eticdocs.write` : création d'étude,
resynchronisation, génération de documents, export PDF, analyse du phasage et lien de la page de
dépôt (AUTH-02, AUTH-09) ; au Lot 3, envoi en signature (cahier §7.4). La carte reçoit la liste développée
pour masquer ses actions d'écriture sans `write` et le lien « Ouvrir l'admin » sans `manage` (HUB-05).
Chaque liage est journalisé (`compte.liage`, NFR-04) ; une requête attribuée par une liaison connue
n'écrit rien.

> **Identité et droits sont deux choses distinctes (AUTH-06).** Les droits de la carte viennent de
> `GET /api/ext/v1/authz/permissions` (`AUTHENTICATION.md` §4), lu avec les **seuls** identifiants
> d'application ; l'identité, elle, vient de la signature HubSpot et de la liaison de compte.
> Cette route « dit quels droits a ce membre », pas « ce membre est bien celui qui vous parle » —
> la documentation d'ETIC Members insiste sur ce point, et le confondre serait une faille.
> Il n'y a **qu'un seul chemin** : une requête de carte ne porte jamais de jeton utilisateur, et
> le jeton obtenu au liage ne sert pas à la carte : le jeton de rafraîchissement continue la session
> d'un utilisateur, il ne sert pas à lire ses droits en son absence (`AUTHENTICATION.md` §0, §4).
> Cache mémoire de 30 s par membre, qui borne le délai de révocation comme le fait l'introspection
> côté admin. Une panne sort en `502`, **jamais** en droits vides.

> **Décision — statut du membre lié.** Le rapprochement AUTH-04 interroge l'annuaire avec
> `status="all"` : un membre `disabled` ou `alumni` peut donc être lié, et c'est à sa première
> requête que son statut est vu (`status` fait partie de la réponse des droits).
>
> - `disabled` → refus `account_disabled` (403). Le contrat en fait un `200` avec
>   `permissions: []`, précisément pour que le satellite affiche « compte désactivé » plutôt
>   qu'un écran qui ressemble à une panne.
> - `alumni` → refus `account_alumni` (403). Le contrat laisse le choix au satellite ; ETIC Docs
>   **refuse** : un ancien membre n'a pas vocation à agir sur les études d'ETIC. Code distinct de
>   `disabled`, parce que le message à afficher n'est pas le même.
> - Tout autre statut → refus. Un statut inconnu ne vaut pas « actif » : on ne suppose pas.
>
> Un membre supprimé d'ETIC Members alors qu'une liaison le désigne encore donne un `404` amont,
> traduit en `account_link_stale` (409) : ni une panne (le rejeu ne corrigerait rien), ni un
> défaut de droit, mais une incohérence entre les deux systèmes, qu'un administrateur tranche.

> **Décision — l'e-mail n'est jamais un critère de liaison silencieuse (AUTH-04).** `userEmail`
> est signé par HubSpot, ce qui prouve que HubSpot a envoyé la valeur, pas que l'utilisateur
> possède la boîte : un super-administrateur du portail peut créer un utilisateur à l'adresse d'un
> membre. Lier sur cette seule correspondance, sans action ni notification du membre, ferait d'un
> administrateur du CRM le détenteur des droits de ce membre dans ETIC Docs. Le `hubspot_id`, lui,
> est inscrit sur la fiche ETIC Members par ETIC Docs au terme d'un liage SSO (`PATCH /me`) : la
> correspondance est **attestée**. Seul ce critère lie donc sans interaction ; un utilisateur que
> l'e-mail seul désignerait reçoit `account_link_required` et son lien, et se lie par le SSO, avec
> confirmation. L'annuaire n'est pas interrogé par e-mail. Les liaisons `rapprochement_email`
> antérieures restent valables : aucune n'est défaite.

> **Identité HubSpot — tranché, détaillé dans `INTEGRATIONS.md` §1.4** : elle est lue dans la
> **query string** (`userId`, `portalId`, `userEmail`), que HubSpot ajoute lui-même à chaque appel
> `hubspot.fetch()` et qui est couverte par la signature. Ni en-tête ni corps : une valeur que
> l'extension choisit elle-même n'est pas une identité. Le module garde son point d'extraction
> unique (`auth/hubspot_signature.py::extraire_identite_hubspot`). Aucun repli permissif n'est
> codé. `userId` n'étant unique qu'**au sein d'un portail**, alors que
> `liaisons_compte.hubspot_user_id` est unique tout court, le `portalId` signé est comparé à
> `HUBSPOT_PORTAL_ID` (exigé hors `dev` par la garde de démarrage) avant toute lecture de
> l'identité : l'app installée sur un second portail (sandbox, reprise) ne peut pas hériter des
> liaisons du portail d'ETIC.

> **Décision — anti-rejeu des actions de la carte (NFR-09), livré au Lot 2.** Une requête signée reste
> valable pendant la tolérance de 5 min, donc rejouable. Le socle l'assumait, avec un
> raisonnement route par route : les lectures et `/carte/resynchroniser` sont idempotentes,
> `/carte/etudes` répond `409` au second passage, et `/carte/corriger` converge — le serveur
> recalcule la correction depuis HubSpot à chaque appel. Les actions livrées au Lot 2 cassent cette
> propriété : générer un document, déposer ou appliquer un phasage, confirmer une rétribution ne
> convergent pas, et tenir à jour une liste de convergence à chaque route nouvelle est exactement
> ce qu'on oublie. La règle qui remplace l'analyse : **toute route d'écriture de la carte** passe
> par `get_principal_carte_action` (`auth/deps.py`), qui consigne l'empreinte SHA-256 de la
> signature v3 dans `empreintes_requetes_carte` (`DATABASE.md` §4.12) — après vérification de la
> signature, avant tout traitement métier. C'est la contrainte d'unicité qui tranche, jamais une
> lecture suivie d'une écriture : la même requête présentée deux fois reçoit `401` au second
> passage, sans effet, quel que soit le worker. Les lectures gardent `get_principal_carte` et
> n'écrivent rien — rejouer une lecture ne produit rien de plus qu'elle-même. La rétention
> s'arrête à l'horodatage signé plus **deux** tolérances (`RETENTION_EMPREINTE_SECONDES`) : la
> signature est vérifiée avant la garde (liaison, droits auprès d'ETIC Members), l'empreinte
> consignée après — avec une seule tolérance, une requête rejouée en bord de fenêtre trouvait
> l'empreinte d'origine déjà purgée au moment de la consigner. La purge se fait à l'écriture
> suivante sur la table, sans tâche planifiée. Un contrôle
> structurel vérifie qu'aucune écriture de la carte n'y échappe
> (`tests/test_auth_carte_signature.py`).

> **Mécanisme du liage — un jeton à usage unique, jamais un cookie (AUTH-05).** Les deux moitiés
> du liage n'arrivent pas par le même canal : l'identité HubSpot n'existe que sur une requête
> signée, relayée par les serveurs de HubSpot et donc **sans cookie** ; le membre ETIC Members
> n'existe que dans la session ouverte par le SSO, dans le navigateur. Aucune requête ne porte
> les deux, et faire dépendre le liage d'un cookie sur une requête signée donne un `401` par
> construction. Le pont est un jeton à usage unique, court (5 min), émis par la garde de la carte quand
> une requête signée arrive sans liaison, et joint à son refus `account_link_required`
> (`details.url_liage`) — donc sur une requête **dont la signature a déjà fixé l'identité
> HubSpot**. Cette identité, e-mail HubSpot compris, est enregistrée dans une ligne
> `jetons_liage` (`DATABASE.md` §4.11) ; le jeton n'est qu'un aléa de 256 bits, dont seule
> l'empreinte est en base (`auth/jeton_usage_unique.py`, partagé avec le lien de dépôt). Le parcours
> (`auth/liage_carte.py`, orchestré par `services/liaisons_compte.py`) :
>
> 1. `/auth/login?liage=…` vérifie le jeton et **réclame** sa ligne par un `UPDATE`
>    conditionnel : usage unique garanti par la base, sur tous les workers et après un
>    redémarrage. Le cookie ne reçoit que la référence de la ligne ;
> 2. `/auth/callback` ouvre la session puis affiche une **page de confirmation** (et non une
>    redirection vers l'admin : l'utilisateur est dans un onglet ouvert depuis HubSpot) — e-mail
>    et identifiant HubSpot relus dans la ligne, compte ETIC Members connecté, boutons « Lier »
>    et « Annuler ». Rien n'est encore écrit ;
> 3. `POST /auth/liage/confirmer` (jeton anti-CSRF de la page, CSP propre) supprime la ligne
>    puis écrit la liaison `methode="sso"` et appelle `PATCH /me` ; `POST /auth/liage/annuler`
>    supprime la ligne sans rien lier.
>
> La confirmation n'est pas décorative : le jeton est un porteur, et sans elle, un lien transmis
> par un tiers liait son compte HubSpot au compte ETIC Members de celui qui l'ouvrait. L'e-mail
> HubSpot — qu'on reconnaît, là où un identifiant numérique ne dit rien — ne voyage ni dans
> l'URL ni dans le cookie, et disparaît avec la ligne : confirmation, annulation, abandon, ou
> purge des lignes échues à chaque écriture sur la table.

> **Décision — le liage s'ouvre dans un onglet, jamais dans une iframe (AUTH-05).** Le SSO
> ETIC Members n'est pas embarquable : ETIC Members sert `frame-ancestors 'none'`, Google refuse
> d'être framé, et la session ETIC Members vit en `localStorage`, partitionné dans une iframe
> tierce. Les trois points sont structurels — aucune évolution du SSO côté serveur ne les lève.
> La carte ouvre donc `/api/v1/auth/login` dans un onglet du navigateur (`Link` externe) et
> **n'utilise pas `openIframeModal`**, qui n'aurait affiché qu'une page vide. Conséquence
> assumée : l'onglet ne rend pas la main à l'extension, c'est l'utilisateur qui signale son
> retour, et le backend réinterrogé qui fait foi — la carte n'a jamais supposé que le liage avait
> abouti.

> **Décision — la page de dépôt s'ouvre dans une fenêtre HubSpot (AUTH-09).** Aucun des trois
> obstacles du liage ne la concerne : elle n'a ni SSO ni session, son jeton à usage unique voyage
> dans le fragment de l'URL. La carte l'ouvre par `openIframeModal`, dont la fermeture fait
> relire l'état de l'analyse. C'est la seule page de l'admin qu'nginx laisse afficher en
> iframe, et sous `https://app.hubspot.com` seulement (maps `$eticdocs_frame_ancestors` et
> `$eticdocs_xfo` de `frontend/nginx.conf`, sans `X-Frame-Options`) ; la carte la déclare dans
> `permittedUrls.iframe`.

> **Décision — l'écart de numéro est constaté à la lecture, jamais corrigé (MET-15).** Le nom de
> la transaction n'est pas stocké : `GET /carte/contexte` le relit dans HubSpot (INT-01) et
> compare le numéro qu'il désigne à celui de l'étude. Le contrôle est **non levant** : HubSpot
> indisponible ou nom non conforme (MET-14) ⇒ `ecart_numero` reste `null`, l'incident est
> journalisé, et la carte reste lisible (NFR-06). « Je ne sais pas » se dit en n'affichant rien,
> jamais en affirmant « aucun écart ». Aucune renumérotation automatique : elle casserait les
> dossiers Drive et les documents déjà rattachés.

Ce qui **n'est jamais** fait : login local, mot de passe, RBAC local, table miroir des membres,
stockage des permissions en base, secret d'application côté navigateur, CORS sur `/api/ext/v1`.

---

## 6. Intégrations externes

`integrations/base.py` est le **seul** endroit qui construit un client HTTP :

```python
class IntegrationError(Exception):
    service: str; code: str; message: str; status: int | None

def client_http(*, base_url: str, headers: dict[str, str] | None = None) -> httpx.AsyncClient:
    """Timeout depuis EXTERNAL_TIMEOUT_SECONDS — aucun appel externe sans timeout (NFR-07).
    TLS : contexte_tls(), construit une fois par processus (le chargement du magasin de
    certificats coûte ~12 ms de CPU, que httpx repaierait à chaque client)."""

async def appeler_json(client, methode, chemin, *, service: str,
                       rejouable: bool = True, **kw) -> Any:
    """Retries (tenacity) sur timeout, erreurs réseau, 429 et 5xx : backoff exponentiel + jitter,
    EXTERNAL_MAX_RETRIES tentatives, respect de Retry-After. Jamais de retry sur 4xx métier.
    Traduit toute défaillance en IntegrationError(service=…) → AppError('external_service_unavailable',
    502) au bord, pour un état dégradé lisible et sans corruption (NFR-06).

    rejouable=False : appel NON IDEMPOTENT, une seule tentative. Seul POST /sso/token l'utilise —
    ETIC Members brûle le code d'autorisation dès la première tentative, volontairement, donc un
    rejeu après timeout ne pourrait rendre qu'un invalid_grant masquant la vraie panne."""
```

| Module | Rôle | Exigences |
|---|---|---|
| `integrations/hubspot.py` | `HubSpotClient` : transaction, contacts + **libellés d'association**, entreprise. Lecture seule. Une instance par action : transaction et associations lues une fois par instance (jamais de cache global de données du CRM ; seules les définitions de propriétés, métadonnées du portail, ont un cache court, plus bas) ; la lecture de la transaction rapporte ses entreprises associées (`associations=companies`), que `entreprise_associee` reprend sans relire l'association. Tous les chemins portent la version datée de l'API, `VERSION_API_HUBSPOT` (`2026-09`, `INTEGRATIONS.md` §1.5). `contacts_et_portail(ids, proprietes=, noms_portail=)` : deux jeux de propriétés des mêmes contacts — canoniques et du portail — en une lecture groupée. **Noms propres au portail** : `CorrespondanceHubSpot` (surcharges des propriétés personnalisées, des valeurs du type de contrat et des libellés d'association), figée à la construction depuis `correspondance_active()` ; les propriétés sont demandées sous leur nom sur le portail, et **tout** est rendu sous sa forme canonique : noms de propriétés, type de contrat en code (`TypeContratPortail` sous `CLE_TYPE_CONTRAT_PORTAIL` quand il ne se traduit pas), libellés d'association ; `chercher_transactions` filtre sur la propriété et la valeur du portail. `installer_correspondance` la remplace (démarrage, commit d'une écriture). `definitions_proprietes(objet)` (`deals`, `companies` ou `contacts`, une lecture par objet, options comprises), `libelles_association_contacts` : vérification de la correspondance ; les définitions servent aussi les balises (liste des propriétés proposables, vérification à l'enregistrement, libellé d'une option à la génération — celle-ci seule par le cache court du processus, `TTL_CACHE_DEFINITIONS_SECONDES`, 5 min, purgé entre deux tests par `vider_cache_definitions`). `proprietes_portail(objet, ids, noms)` (§15.15) : propriétés désignées par les balises, lecture groupée (`POST /crm/objects/2026-09/{objet}/batch/read`, lots de 100), **sous leur nom du portail** — la correspondance ne s'y applique pas, l'admin ayant choisi la propriété dans la liste du portail ; rien n'est mémorisé. `proprietaire(owner_id) -> Proprietaire \| None` (GEN-19) : `GET /crm/owners/2026-09/{id}`, seul `userId` retenu (`None` : utilisateur désactivé ; `None` au lieu du propriétaire : `404` ou identifiant non numérique), cache court `TTL_CACHE_PROPRIETAIRES_SECONDES` purgé par `vider_cache_proprietaires` ; `PROPRIETE_CHEF_PROJET`, `PROPRIETE_RESPONSABLE_SUIVI` lues avec la transaction ; `PROPRIETE_CIVILITE_CONTACT` (`civilite_contact`, liste de choix, réglable dans la correspondance) lue dans `PROPRIETES_CONTACT`, donc dans la lecture groupée des contacts du contexte. | INT-01, INT-02, §15.12, §15.15, GEN-19 |
| `services/correspondance_hubspot.py` | `ENTREES` (clés `hubspot.*`, défauts), `lire`, `enregistrer` (forme, unicité par catégorie, vérification sur le portail des seuls noms modifiés, lectures en parallèle : nom absent → `422` sur le champ (`errors.champs_refuses`), `403` → avertissement ; préfixe `hubspot.` réservé par `parametres.reserver_prefixe`, écriture par `parametres.definir_reservee` ; mise en vigueur en `after_commit`), `charger_au_demarrage` (`lifespan`). `roles_hubspot` et `numero_etude` gardent leurs tables fixes : la traduction est faite par le client. | ADM-04, §15.12 |
| `integrations/drive.py` | `ClientGoogle` : socle commun aux trois API Google (clé de compte de service et ses messages sans fuite, service `googleapiclient` **par thread et par délai** — `_service_du_thread`, appelé **dans** la fonction exécutée, jamais sur la boucle —, timeout sur le transport, exécution sur un exécuteur réservé de `TAILLE_EXECUTEUR_GOOGLE` threads, traduction des pannes en `IntegrationError(service=drive)`). Délais : `EXTERNAL_TIMEOUT_SECONDS` pour une lecture, `GOOGLE_TIMEOUT_COPIE_SECONDS`, `GOOGLE_TIMEOUT_LOT_SECONDS`, `GOOGLE_TIMEOUT_EXPORT_SECONDS` pour les trois appels lourds, jamais rejoués. `DriveClient` : `dossier_etude(numero, type_contrat)` (crée `ETIC Docs/Etudes/<identifiant> - <type>` si absent — `0421 - CE`, `41171 - BC1`, cahier §5.1.1), `dossier_intervenant`, `televerser`, `televerser_dans_etude`, `renommer_dossier_etude`, `corbeille_dossier_etude` (suppression d'une étude, §5.1.1 : dossier cherché sans être créé, mis à la corbeille et retiré du cache), `fichier` (vérification d'un template ; seul à demander la `version` du fichier, `FichierDrive.version`, `None` ailleurs — la clé du cache de l'analyse des templates), `telecharger` ; pour la génération : `copier` (template → dossier de l'étude, GEN-03 ; **jamais rejoué**, `files.copy` n'étant pas idempotent ; chaque copie porte une marque aléatoire `appProperties[CLE_MARQUE_COPIE]`, et un échec qui ne dit pas si la copie a eu lieu — délai dépassé, erreur réseau, `5xx` — la fait chercher par cette marque et mettre à la corbeille, `ATTENTES_RECHERCHE_COPIE_SECONDES`), `exporter_pdf` (GEN-05, dossier relu dans les `parents` ; refus d'un document disparu ou à la corbeille ; `files.export` jamais rejoué ; rend le fichier déposé et ses octets), `supprimer` (**corbeille**, pas `files.delete` : GEN-06 et compensation NFR-06). Lien d'ouverture calculé par la fonction de module `lien_fichier`. Compte de service, Drive partagé uniquement. | INT-03, INT-04, INT-05, GEN-03, GEN-05, GEN-06 |
| `integrations/docs_slides.py` | `DocsSlidesClient.texte(file_id, mime_type) -> str` : texte d'un template (Docs `documents.get` tous onglets, en-têtes, pieds, notes et cellules de tableau ; Slides `presentations.get`, diapositives seules), **fragments d'un même paragraphe recollés** pour qu'une balise coupée par la mise en forme soit relevée — c'est ce qui permet le refus de GEN-04 **avant** la copie, donc sans fichier orphelin. `DocsSlidesClient.remplacer_balises(file_id, mime_type, remplacements) -> dict[str, int]` : les balises d'un Google Docs ou d'un Google Slides remplacées en **un seul** `batchUpdate` (atomique côté Google), et le nombre d'occurrences rendu **par texte cherché** — le client ne juge pas un `0` ; la génération en fait un **refus** quand la forme avait été relevée dans le template (balise coupée par la mise en forme, canonique ou espacée), un simple journal sinon. `remplacements` va du **texte à chercher** au texte de remplacement : la convention `{{cle}}` vit dans `services/resolution_balises.py`, pas dans la couche d'intégration, et une seule fois. **Aucun scope supplémentaire** : `auth/drive` autorise les deux `batchUpdate` (`SCOPES_DOCS_SLIDES == SCOPES_DRIVE`). Une valeur vide est remplacée telle quelle : le refus de GEN-04 se décide en amont. Génération composée (§5.7, branchée pour les Google Docs ; Slides : `TODO(Lot 2 — GEN-09, §5.7)`) : `DocsSlidesClient.lire_structure(file_id, mime_type) -> StructurePresentation \| StructureDocument` (`get` avec masque `fields`, notes du présentateur lues — la copie à composer) ; `DocsSlidesClient.lire_entier(file_id, mime_type) -> LectureEntiere` : **un** `get` sans masque, d'où `texte` (celui de `texte()`, qui s'appuie dessus) et `structure()` (celle de `lire_structure`, le masque ne faisant que restreindre) — la lecture unique du template (`types_document.examiner_template`) ; les deux passent par `_get`, qui parcourt la réponse dans le thread de l'exécuteur, hors de la boucle d'événements ; `DocsSlidesClient.appliquer(file_id, mime_type, requetes) -> list[dict]` : un lot quelconque en **un** `batchUpdate`, une réponse par requête, même `IntegrationError` que `remplacer_balises`, qui s'appuie désormais dessus ; un `batchUpdate` n'est **jamais rejoué** (non idempotent) et prend `GOOGLE_TIMEOUT_LOT_SECONDS`, les lectures gardent leurs rejeux ; `occurrences_remplacees(reponse) -> int` lit l'`occurrencesChanged` de la réponse d'un `replaceAllText`. | GEN-02, GEN-03, GEN-09, INT-05 |
| `integrations/docs_slides_structure.py` | Modèle figé de la lecture structurée : Slides — `StructurePresentation` (taille de page, `diapositive(id)`, `element(id)`), `Diapositive` (rang, `notes`, `elements_a_plat()`), `ElementPage` (`SorteElement` forme / tableau / groupe / image / autre, `Taille` et `Transformation` en **EMU**, titre et description alternatifs, `TexteSlides` et ses `FragmentTexte` avec taille de police en points, fond `Couleur` RVB ou thème), `TableauSlides` (lignes, hauteur rendue et minimale, cellules) ; Docs — `StructureDocument` → `OngletDocs` (corps, en-têtes et pieds par segment) → `ElementDocs` (`SorteElementDocs`, indices UTF-16, texte avec son retour à la ligne) → `TableauDocs` / `LigneTableauDocs` (`entete`) / `CelluleDocs`. `MASQUE_PRESENTATION`, `MASQUE_DOCUMENT`, `lire_presentation`, `lire_document`, `iterer_onglets` (partagé avec `texte()`). | GEN-09 à GEN-15 |
| `integrations/docs_slides_requetes.py` | Constructeurs **purs** des requêtes `batchUpdate`, un par opération, au nom de la référence vérifiée le 2026-10-19 (tableau dans `INTEGRATIONS.md` §3.1) : Slides — `dupliquer_objet`, `supprimer_objet`, `inserer_lignes_tableau`, `supprimer_ligne_tableau`, `inserer_colonnes_tableau`, `supprimer_colonne_tableau`, `regler_largeur_colonnes`, `regler_hauteur_min_lignes`, `colorer_cellules`, `changer_taille_texte`, `remplacer_tout_texte`, `transformer_element`, `mettre_au_premier_plan`, `inserer_texte`, `supprimer_texte` ; Docs — `inserer_ligne_tableau_docs`, `supprimer_ligne_tableau_docs`, `supprimer_intervalle_docs`, `epingler_entete_tableau_docs`, `inserer_texte_docs`. `ValueError` sur ce que la référence refuse et qu'un appelant ne voit qu'au `400` (identifiant imposé, plus de 20 lignes ou colonnes). | GEN-09 à GEN-15 |
| `integrations/annuaire.py` | `AnnuaireClient` : `officiers()` → président / secrétaire général / trésorier ; cache court ; des champs de contact (`CHAMPS_DE_CONTACT`) ne sont demandés, et gardés, que pour le président : `/officers?seats=president`, un appel (NFR-05) ; `Officiers.sieges_lus` distingue un siège non demandé (absent de la réponse) d'un siège vacant (`None`). `chercher_par_hubspot_id()` pour le rapprochement de compte (AUTH-04, `hubspot_id` seul critère) ; avec `champs=CHAMPS_CONTACT_ETIC` (civilité `gender`, e-mail et téléphone — ces deux-là sous le scope `directory.contact`), pour les contacts ETIC de la génération (GEN-19). `CHAMPS_OFFICIERS` lit aussi `gender` (civilité des dirigeants). Champs demandés au minimum via `fields=` ; pool HTTP partagé avec le SSO et budget de rejeu interactif. | AUTH-07, AUTH-04, GEN-19 |
| `integrations/signature/base.py` | `FournisseurSignature` (Protocol neutre, six opérations : `envoyer`, `retrouver(reference)` → `DossierSignature` ou `None` — lever le doute d'un envoi incertain, `None` seulement si la demande est absente —, `statut`, `annuler`, `relancer`, `telecharger_signe`), `StatutSignature`, `StatutSignataire`, `EmplacementSignature(page, x, y)` en points PDF, `ROLES_SIGNATAIRE` (`president`, `signataire`, `intervenant`), `SignataireSignature` (`role` métier, `ordre`, `emplacements`, `prenom`/`nom` facultatifs), `DemandeSignature` (`url_retour`, `reference`), `SuiviSignataire(ordre, role, statut, horodatage)` sans e-mail (MET-18), `role` `None` si le fournisseur ne rend pas un rôle connu, `DossierSignature.signataires`, `DossierSignature.expire_le` (échéance). | INT-06 |
| `integrations/signature/__init__.py` | `fournisseur_signature()` : fabrique unique selon `SIGNATURE_FOURNISSEUR` — `FACTICE_PARTAGE` en dev (purgé entre deux tests), `FournisseurSignatureLiveConsent` pour `liveconsent`, `SignatureDesactiveeError` pour `aucun` ; refuse le double hors dev. | INT-06 |
| `integrations/signature/factice.py` | Implémentation factice, testée — prouve que l'abstraction tient ; suivi par signataire déduit du statut du dossier ; annuler ou relancer un dossier qui n'est plus en cours → `statut_incompatible` (`412`), comme le prestataire réel ; `retrouver` par la référence de la demande ; échéance de 30 jours (`DUREE_VALIDITE`), repoussée par une relance ; `avancer` pilote les tests. | INT-06 |
| `integrations/signature/liveconsent.py` | `FournisseurSignatureLiveConsent` : jeton d'autorisation en cache de module sous verrou asyncio, renouvelé 4 min avant l'échéance, rejeu unique sur `401` ; écritures jamais rejouées ; `412` → `credits_insuffisants` (création) ou `statut_incompatible` (abandon, prolongation) ; abandon et prolongation : succès HTTP = effet accompli, état relu par `statut()` (repli sur l'effet si la relecture échoue), `expire_date` de la prolongation → `expire_le` ; `retrouver` : `GET /request/status` par `unique_submit_id`, `404` → `None` ; `statut` lit ses deux `GET` ensemble, un `recipient_unique_id` absent ou hors des rôles métier → rôle `None` ; `telecharger_signe` et `telecharger_certificat` (hors Protocol) extraient le PDF de l'archive zip, taille bornée — décodage base64 et décompression, comme le corps base64 de la création, hors de la boucle (`run_in_threadpool`) ; `STATUTS_DOSSIER`, `STATUTS_SIGNATAIRE` ; `vider_cache_jeton_liveconsent` (tests). Seul module, avec la configuration et la fabrique, à nommer le prestataire. | INT-06, `INTEGRATIONS.md` §4 |
| `integrations/ia/base.py` | `FournisseurIA` (Protocol neutre), `DemandeAnalyse` (PDF, schéma attendu, **tous** les contextes complémentaires dans l'ordre, résultat précédent), `ResultatAnalyse` (résultat conforme au schéma + manques), `ReponseRejeteeError` (réponse facturée mais rejetée, porte la consommation), `ModeleDisponible` (un modèle proposé au réglage), `TAILLE_MAX_PDF_OCTETS` (borne du dépôt et de l'envoi). Ni « prompt » ni « jeton » dans l'interface : OpenAI (Lot 3) s'y branche sans toucher à l'appelant. | INT-08 |
| `integrations/ia/prompt.py` | Consignes données au modèle — le seul endroit où se joue l'anti-invention (PHA-02). Relu comme du code. | PHA-02 |
| `integrations/ia/claude.py` | `FournisseurIAClaude` : clé, modèle et effort lus dans les paramètres (ADM-04 ; `parametres.effort_ia`, `low` par défaut), sortie structurée dérivée du schéma Pydantic, réponse **revalidée** côté backend, appel **streamé** sous une échéance globale de 300 s (`ia/base.py::ECHEANCE_ANALYSE_SECONDES` ; les 120 s de NFR-10 sont une cible mesurée, pas une coupure), retries du SDK (`EXTERNAL_MAX_RETRIES`) sauf sur délai dépassé, journal du modèle, de la consommation de jetons et de la durée (`duree_ms`), échecs compris. `lister_modeles` : catalogue `GET /v1/models` de la clé, réduit aux modèles à réflexion adaptative et sortie structurée, pour le réglage du modèle (ADM-04). | INT-08, INT-09, PHA-07, ADM-04 |
| `integrations/ia/factice.py` | Implémentation factice à réponses programmées (résultats, pannes, réponses rejetées, effet exécuté pendant l'appel), sans réseau — la suite de tests tourne dessus. | INT-08 |

Les scopes HubSpot demandés sont **de lecture seule** et listés dans `INTEGRATIONS.md` (INT-02) ;
le compte de service Google n'a accès qu'au Drive partagé « ETIC Docs » (INT-05, NFR-03).

L'abstraction « fournisseur d'IA » (cahier §6.6) est livrée ; **aucun appel à Anthropic n'est fait
hors de `integrations/ia/claude.py`**, et rien d'autre que le PDF du phasage, le contexte
complémentaire et le résultat précédent n'y entre (INT-09, NFR-05) ; la lecture du catalogue des
modèles, pour le réglage `ia.modele`, n'envoie que la clé.

Les API Google Docs et Slides de la génération sont **un module de plus, pas un second dispositif**
(`integrations/docs_slides.py`) : même compte de service, mêmes scopes, même nom de service dans les
erreurs — les trois API parlent du même Drive partagé, et annoncer « Google Docs indisponible »
plutôt que « Google Drive » n'apprendrait rien à personne. Ce qui reste à faire côté Google Cloud
est d'**activer** les deux API dans le projet (`INTEGRATIONS.md` §3.2) : une API non activée répond
`403 accessNotConfigured` quel que soit le scope.

Le SDK Anthropic n'utilise pas `httpx` mais `httpx2` : le filet `respx` du `conftest`, qui garantit
qu'aucun test ne sort sur le réseau, **ne le couvre pas**. La simulation se fait donc au niveau du
client du SDK (`FournisseurIAClaude._client`), comme celle de Drive au niveau de son `service`.

---

## 7. API — routes

`/health` à la racine. Tous les endpoints métier sous `/api/v1`, agrégés par
`api/v1/__init__.py` dans un unique `api_v1 = APIRouter(prefix="/api/v1")` monté par `main.py`.
Un routeur par feature, avec son `prefix`/`tags`.

| Route | Garde | Exigence |
|---|---|---|
| `GET /health` | — | DEP-01 |
| `GET /api/v1/auth/login` → 302 · `GET /api/v1/auth/callback` · `GET /api/v1/auth/me` · `POST /api/v1/auth/logout` | session | AUTH-01 |
| `POST /api/v1/auth/liage/confirmer` · `POST /api/v1/auth/liage/annuler` (pages HTML, seuls écrans servis par l'API) | `confirmer` : session ouverte au callback + jeton de confirmation de la page · `annuler` : aucune garde (oublie la demande en attente, ne donne rien) | AUTH-05 — liage de compte demandé depuis la carte ; seul « confirmer » écrit la liaison |
| `GET /api/v1/etudes` · `GET /api/v1/etudes/{id}` | `manage` | AUTH-08 |
| `GET /api/v1/etudes/intervenants` | `manage` | ADM-01, MET-16 — options du filtre `intervenant` (études, documents) : contacts cités par les JSON d'étude, noms lus dans HubSpot sans stockage ; HubSpot indisponible, servie sans les noms (`sources_indisponibles`). Déclarée **avant** `/{etude_id}` |
| `POST /api/v1/etudes` | `manage` | §5.1.1 — création depuis l'identifiant de transaction |
| `DELETE /api/v1/etudes/{id}?confirmation&corbeille_drive` → `204` | `manage` | §5.1.1 — documents référencés : `422` sur le paramètre `confirmation`, type `confirmation_requise`, `details.documents`, tant que `confirmation=true` manque ; CC encadrant des BC : `409` (`details.bons_de_commande`), sans forçage ; `corbeille_drive=true` met le dossier Drive de l'étude à la corbeille (Drive indisponible : `502`, rien de supprimé) |
| `GET /api/v1/incoherences` | `manage` | §5.1.1 — lecture seule, **aucune** route de correction |
| `POST /api/v1/incoherences/verifier` | `manage` | §5.1.1 — relit la transaction de chaque étude : ouvre ou lève `transaction_introuvable` |
| `GET /api/v1/etudes/{id}/json` · `PUT /api/v1/etudes/{id}/json` (corps `{payload, confirmation}` — `confirmation: true` exigé, sinon `422` sur le champ, type `confirmation_requise`, sans rien écrire) | `manage` | ADM-05, MET-06/07, MET-17 |
| `POST /api/v1/etudes/{id}/json/simulation` | `manage` | MET-17 — simule l'édition **sans écrire** et annonce les incohérences qu'elle créerait, pas celles que le JSON enregistré porte déjà face à la même transaction |
| `POST /api/v1/etudes/{id}/resynchroniser` | `manage` | MET-09, MET-08, MET-15 |
| `GET /api/v1/etudes/{id}/contexte` | `manage` | GEN-01, AUTH-07 |
| `GET /api/v1/etudes/export` | `manage` | MET-12 |
| `GET /api/v1/documents?etude&etude_numero&type&statut&intervenant&recherche` | `manage` | ADM-01 |
| `POST /api/v1/documents` (multipart ; `document_parent_id` pour un avenant) | `manage` | ADM-02, INT-03, INT-04, §15.14 — une rupture importée envoyée ou signée est recontrôlée au référencement, sous verrou du document d'origine (`409 rupture_deja_engagee`, fichier déposé journalisé orphelin) ; un document de livrable (PVFR) sur un livrable qui a déjà un document du même type, quel qu'en soit le statut, est refusé `409 livrable_deja_documente` avant le dépôt, et recontrôlé sous verrou de l'étude au référencement (décision du 2026-10-21) |
| `PATCH /api/v1/documents/{id}/statut` | `manage` | DATA-03 — `409 rupture_deja_engagee` : une rupture envoyée ou signée alors que son document d'origine en a déjà une autre (§15.29) ; `409 signature_en_cours` (`details.raison`, `document_id`) : un dossier de signature électronique est ouvert sur le document (`DATABASE.md` §4.20) |
| `PATCH /api/v1/documents/{id}/livrable` (corps `{livrable_id}`) | `manage` | MET-20 — rattache un document de livrable (PVFR) à un autre livrable de son étude, journalisé `document.livrable` ; lève le signalement d'un orphelin. `422` sur `livrable_id` : document d'une autre cible, livrable absent du JSON ; `409 livrable_deja_documente` : le livrable a déjà un autre document du même type, quel qu'en soit le statut (le statut du document déplacé n'est pas contrôlé : un PVFR signé orphelin se rattache) |
| `POST /api/v1/documents/{id}/pdf` | `manage` | GEN-05, ADM-06 — export à la demande ; un second export met le PDF précédent à la corbeille ; le rattachement est un `UPDATE` conditionnel sur le fichier et le PDF lus au départ : document régénéré ou exporté en même temps → `409 pdf_concurrent` (`RAISON_PDF_CONCURRENT`), PDF produit à la corbeille |
| `GET /api/v1/documents/{id}/signature/apercu` → `ApercuSignatureOut` (`document_id`, `envoyable`, `signataires: [SignatairePrevuOut]` — `ordre`, `role`, `role_libelle`, `nom`, `email`, `refus`) | `manage` | SIG-02, SIG-04 — signataires lus à l'instant (MET-18 : servis, jamais persistés), sans écriture ni resynchronisation ; `409 signature_desactivee` / `document_non_signable` / `signature_en_cours`, `502` (HubSpot, annuaire) |
| `POST /api/v1/documents/{id}/signature` · `…/signature/annulation` · `…/signature/relance` → `DocumentGestionOut` | `manage` | SIG-04, SIG-08 — envoi (`services/signature/envoi.py::envoyer`) ; refus de l'aperçu, de MET-10 et de l'export PDF, plus `409 signataire_manquant` (`details.refus: [{role, message}]`), `409 emplacement_signature_absent` (`details.directive`, `occurrences`), `409 pdf_illisible`, `409 credits_insuffisants`, `502` (dont un envoi incertain non vérifié, laissé au balayage) ; annulation et relance : `409 aucun_envoi_en_cours`, `409 signature_terminee` ; relance d'un dossier d'un autre fournisseur : `409 fournisseur_change` (l'annulation le clôt localement) |
| `GET /api/v1/signature/retour/{jeton}` → `OK` (`text/plain`) | **aucune** — jeton de l'adresse, comparé par son empreinte SHA-256 ; débit limité (`REGLES_DEBIT` : global pour un jeton connu seul, `par_ip_echec` pour un jeton inconnu, §3.3) | SIG-05 — rappel du prestataire : répond `OK` quel que soit le jeton, puis relit le dossier **chez le prestataire** en tâche de fond (`suivi.traiter_rappel` → `appliquer_statut`) ; un jeton inconnu est ignoré. `GET` : hors du contrôle d'origine (`auth/origine.py`) |
| `GET/POST/PATCH /api/v1/types-document…` | `manage` | ADM-03, MET-04, MET-05 — liste filtrable par `archive` ; archivage par `PATCH … {"archive": true}` ; `accepte_avenants` et `types_parents_ids` à la création (`TypeDocumentCreationIn` : un avenant naît lié à ses types d'origine, dans la même transaction, mêmes refus que `PUT …/avenants`) ; création d'un type libre au code d'une nature : `409 code_reserve` ; `PATCH` : `templates_contrat` (`{"BC": "<id Drive>" \| null}`, template par type de contrat, vérifié comme `template_drive_file_id`, `422` sur `templates_contrat.BC`), famille d'un type de référence : `409 famille_type_reference` ; `TypeDocumentOut` (`SORTIE_COMPLETE`) porte `nature`, `reference`, `cible`, `templates_contrat`, `generable`, `contrats_generables` (types de contrat pour lesquels la génération l'accepte : l'écran de génération filtre par lui), `accepte_avenants`, `types_parents_ids`, `types_avenant_ids` et `balises_ids` |
| `DELETE /api/v1/types-document/{id}` → `204` | `manage` | ADM-03 — type et rattachements de balises supprimés (les balises restent au référentiel), templates laissés sur le Drive, journalisé (`type.suppression`) ; type de référence : `409 type_reference`, qui propose l'archivage ; un document utilise encore le type : `409` (`details.raison = "type_utilise"`), qui propose l'archivage ; un de ses avenants, sans autre type d'origine, cesserait d'en être un avec des balises d'avenant : `409 balises_hors_avenant` (`details.avenants`) |
| `PUT /api/v1/types-document/{id}/avenants` (corps `{accepte_avenants, types_parents_ids, types_avenant_ids}`) | `manage` | §5.3, §15.14, §15.15 — place du type parmi les avenants, réglée en une fois depuis l'un ou l'autre type du lien : il reçoit des avenants (et lesquels), en est un (et complète quels types, qui en reçoivent), ou ni l'un ni l'autre. `422` sur la liste fautive, `409 lien_utilise` si un lien retiré sert à un document, `409 balises_hors_avenant` (`details.avenants` : code → clés) si le type ou un avenant qu'il cesse de recevoir (sans autre type d'origine) cesse d'être un avenant avec des balises d'avenant ; journalisé `type.modification` (`operation = "avenants"`). Rend `TypeDocumentOut` |
| `GET /api/v1/types-document/{id}/balises` · `PUT …/balises` (corps `{balise_ids}`) | `manage` | ADM-03, §15.15 — balises que le type emploie, triées par clé ; le `PUT` remplace la sélection (`422` sur `balise_ids` : balise inconnue, d'intervenant sur un type qui n'a pas l'intervenant pour cible — `balises_hors_famille` —, ou d'avenant sur un type qui n'est pas un avenant — `balises_hors_avenant`), journalisé `type.modification` (`operation = "balises"`, `ajoutees` / `retirees`) |
| `GET /api/v1/types-document/{id}/balises-template?type_contrat=` | `manage` | ADM-03, §15.15 — clés `{{…}}` du template (avec `type_contrat`, celui retenu pour une étude sous ce contrat : le sien, sinon celui du type ; l'écran lit chacun des templates du type), dans l'ordre du texte, chacune avec la balise du référentiel qui la porte (`BalisesTemplateOut`) ; l'écran confronte ces clés aux `balises_ids` du type. Seules les balises ordinaires y figurent (ni directive, ni balise d'élément de ligne modèle) ; `constats` (`ConstatTemplateOut` : `code`, `message`) nomme les marqueurs de rendu mal formés ou incomplets (GEN-09), sans rien refuser ; `constats_signature` (même forme, code `signature_absente`) : les directives de signature qui manquent au template d'un type signable (SIG-03), non bloquantes — les directives ne figurent pas parmi les `cles`. Rien n'est écrit ; `409` `template_absent` / `template_introuvable` / `template_non_remplissable`, `502 service=drive` |
| `GET /api/v1/types-document/templates` | `manage` | ADM-03 — templates de `ETIC Docs/Templates` (le **Drive** fait autorité, aucun accès base). Déclarée **avant** `/{type_document_id}` : ce segment n'est pas un identifiant |
| `GET /api/v1/balises` · `POST /api/v1/balises` → `201` · `PUT /api/v1/balises/{id}` · `DELETE /api/v1/balises/{id}` → `204` | `manage` | ADM-03, GEN-02, §15.15 — référentiel des balises, trié par clé, chaque balise avec les types qui l'emploient (`BaliseOut.types_document_ids`). Création et modification : `422` sur le champ fautif (clé mal formée ou prise, source inconnue, propriété absente du portail, format que la source n'admet pas) ; HubSpot injoignable à la vérification : enregistrée sur la forme du nom. Modification : `409 balise_employee_hors_famille` ; vers le document d'origine d'un avenant alors qu'un type non-avenant l'emploie, `409 balise_employee_hors_avenant`. Suppression : retirée des types qui l'emploient. Journalisées `balise.creation`, `balise.modification`, `balise.suppression` |
| `GET /api/v1/balises/sources` · `GET /api/v1/balises/proprietes-hubspot/{provenance}` | `manage` | ADM-03, §15.15 — provenances, données préparées par ETIC Docs (catalogue du code, aucun accès base) et formats d'une propriété du portail ; propriétés du portail pour une provenance HubSpot (`transaction`, `entreprise`, `client`, `signataire`, `payeur`, `intervenant`), lues à chaque appel (`502 service=hubspot` si HubSpot ne répond pas). Déclarées **avant** `/{balise_id}` |
| `GET /api/v1/parametres` · `POST /api/v1/parametres` (création stricte : `409` si la clé existe) · `PUT /api/v1/parametres/{cle}` (crée ou met à jour) · `GET /api/v1/parametres/ia/modeles` (modèles accessibles à la clé enregistrée, lus chez le fournisseur : `404` sans clé, `502` clé refusée). Ni liste ni écriture des clés `hubspot.*` (`400`) | `manage` | ADM-04 |
| `GET /api/v1/correspondance-hubspot` · `PUT /api/v1/correspondance-hubspot` (corps `{valeurs: {clé: nom}}` ; noms modifiés vérifiés sur le portail ; refus `422` une erreur par champ, `loc = ["body", "valeurs", <clé>]` ; accès refusé à la vérification : enregistré, `avertissements` ; HubSpot injoignable : `502`) | `manage` | ADM-04, §15.12 — chaque clé écrite journalisée `parametre.modification` |
| `GET /api/v1/audit` | `manage` | NFR-04 (lecture seule — **aucun** endpoint de modification) |
| `GET /api/v1/carte/contexte?hubspot_deal_id=` (documents embarqués : l'ouverture de la carte tient en un aller-retour ; un document dont le type a l'intervenant pour **cible** se range sous son intervenant, un document de livrable sous son livrable — `livrables` : une ligne par livrable du JSON, `LivrableSectionCarteOut`, puis les livrables disparus que des documents désignent encore (MET-20) —, les autres par famille ; `types_generables` porte la `cible` de chaque type ; `phasage_attendu` fait exister l'onglet Phasage ; relecture de la transaction et noms des intervenants lus dans HubSpot **en parallèle**, après `_exiger` et la lecture en base) | signature HubSpot + `read` | HUB-01 à HUB-03, HUB-05, HUB-06 |
| `GET /api/v1/carte/resume?hubspot_deal_id=` (`ResumeCarteOut` : `etude` et `documents` — `DocumentResumeOut`, sans origine ni types d'avenant, avec sa `designation` (au lieu du nom de fichier et du code — `nommage.bloc_affiche` ; numéros de livrable lus dans le JSON brut (`documents.livrables_des_etudes`) seulement si un document en désigne un) —, à plat et plus récents d'abord, trésorerie exclue dans la requête (`documents.plus_recents`, sans compte) — **lu en base seule**, aucun appel à HubSpot : ni vérification de cohérence, ni noms) | signature HubSpot + `read` | §7.1, §15.31 — aperçu des documents, carte de la barre latérale |
| `POST /api/v1/carte/resynchroniser` · `POST /api/v1/carte/etudes` · `POST /api/v1/carte/corriger` (alignement ou rattachement, recalculé par le serveur) — chacune rend le contexte complet | signature HubSpot + `write` | HUB-04, §5.1.1 |
| `POST /api/v1/phasage` (multipart : `fichier`, `etude_id`, `reprise`, `contexte` facultatif) · `GET /api/v1/phasage/{etude_id}` · `POST /api/v1/phasage/{etude_id}/reverifier` · `…/repartir` (corps `{phases}` : par phase, `[{hubspot_contact_id, nb_jeh}]`) · `…/corriger` (corps `CorrectionsIn` : `{phases?, livrables?}`, PHA-06 corrigeable — GEN-17) · `…/completer` (corps `{contexte}`) · `…/appliquer` · `…/abandonner` | `manage` | ADM-06, PHA-01 à PHA-07 |
| `POST /api/v1/phasage/depot` (multipart : `fichier`, `jeton`, `contexte` facultatif) | **jeton de dépôt** — ni session, ni signature — puis droits du membre **relus** dans ETIC Members (`write`, statut actif) | AUTH-09 — page de dépôt ; le jeton fixe l'étude et le membre, et n'ouvre rien d'autre. Le jeton est consommé avant la relecture des droits : un droit retiré depuis l'émission refuse le dépôt (`403`) et brûle le lien, une panne d'ETIC Members rend `502`, et le lien se redemande. Le `contexte` (PHA-01, 2026-10-28) est contrôlé **avant** le jeton : trop long, `422` sans consommer le lien |
| `GET /api/v1/carte/phasage?hubspot_deal_id=` (lu par la carte au premier affichage de l'onglet Phasage seulement) | signature HubSpot + `read` | HUB-07 — un `read` voit l'état sans aucune action |
| `POST /api/v1/carte/phasage/lien-depot` · `…/reverifier` · `…/repartir` · `…/corriger` · `…/completer` · `…/appliquer` · `…/abandonner` | signature HubSpot + `write` | AUTH-09, HUB-07, PHA-05, PHA-06 |
| `POST /api/v1/generation/simulation` (corps `{etude_id, type_document_id, hubspot_contact_id?, livrable_id?, document_parent_id?}` — `document_parent_id` : document signé qu'un avenant complète, §15.14 ; `hubspot_contact_id`, `livrable_id` : réponses aux désignations — `livrable_id`, livrable que désigne un PVFR, MET-20 ; idem pour la génération et les deux routes de la carte) | `manage` | GEN-04, GEN-06, ADM-06, §5.7 — aperçu : `demandes` (union discriminée par `sorte` : `intervenant`, `livrable`, `type_client`, `acompte`, `phases`, `livrables`, `confirmation` — ce que la fenêtre demande, décidé par le serveur ; une désignation manquante y est demandée, pas refusée, et l'aperçu s'arrête là), données manquantes, régénération ; **rien n'est créé**, mais la resynchronisation a lieu (MET-10). Un phasage incohérent seul n'y est pas refusé (`ACTION_APERCU`) : l'aperçu sert ses demandes et le rend dans `incoherences_ouvertes` (`IncoherencePrevue`, rédigée comme l'écran des incohérences), `generation_possible` faux ; la réponse porte aussi `cible` (`CibleGenerationOut` : type, intervenant retenu, livrable, document d'origine), que l'admin et la carte renvoient telle quelle ; la génération le refuse en `409 etude_incoherente`. Une fenêtre qui écrit le JSON a sa route, appelée avant la génération et qui rend l'aperçu recalculé : l'acompte et la correction ci-dessous |
| `POST /api/v1/generation/acompte` (corps de la simulation + `{actif, pourcentage}`, `pourcentage` de 1 à 99 inclus, au centième, actif ou non) | `manage` | GEN-18, §5.7 — écrit le bloc `acompte` du JSON (PC, CE, BC — un seul bloc pour les trois), journalisé `acompte.confirmation`, précédé de MET-10 ; rend l'**aperçu recalculé** de la même cible (`ApercuGenerationOut`). `422 pourcentage_hors_plage`, `422 pourcentage_au_centieme`, `422 acompte_non_attendu` (ni PC, ni CE, ni BC) ; le type et le document d'origine sont contrôlés avant MET-10 (`generation/fenetre.py`) |
| `POST /api/v1/generation/type-client` (corps de la simulation + `{type_client}`, `particulier` ou `entreprise`) | `manage` | GEN-14, §5.7 — écrit le champ `type_client` du JSON (type dont le template interroge le type de client), journalisé `type_client.confirmation`, précédé de MET-10 (`ACTION_TYPE_CLIENT`, tolère un phasage incohérent seul) ; rend l'**aperçu recalculé** de la même cible (`ApercuGenerationOut`). `422 type_client_non_attendu` sur `type_document_id`, avant MET-10 (template lu avant HubSpot) |
| `POST /api/v1/generation/correction` (corps `{etude_id, type_document_id, document_parent_id?, phases?, livrables?, elements_client?, confirmation}` — `document_parent_id` : le document d'origine de l'aperçu, pour un BC rectificatif ; `schemas/corrections.py` : `PhaseCorrigeeIn` à sa place, répartition des JEH comprise — un intervenant à 0 JEH, que l'éditeur envoie, ne s'écrit pas dans le JSON d'une répartition juste (2026-10-21, `etude_json.v4.intervenants_ecrits`) ; `LivrableCorrigeIn` avec l'`id` servi, absent pour un ajout) | `manage` | GEN-17, GEN-16, MET-20, §5.7 — écrit les phases ou les livrables du JSON (PC, CE, BC, PVF), recalculés (MET-06), journalisé `json.correction`, précédé de MET-10 (`ACTION_CORRECTION` : un phasage incohérent seul n'est pas refusé, la correction le répare) ; rend `CorrectionGenerationOut` : l'**aperçu recalculé** et `incoherences_creees` (`IncoherencePrevue`), annoncées — la correction est enregistrée, et un phasage incohérent rend l'aperçu non générable jusqu'à concordance ; seule exception (décision du 2026-10-21), une répartition qui, à plusieurs intervenants, en omet un de la transaction relue est refusée avant d'écrire, `409 correction_incoherente` (`ecarts = ["repartition_a_saisir"]`, `etudes_json.refuser_repartition_non_couvrante`) : l'admin et la carte relancent l'aperçu, qui ajoute l'intervenant à l'éditeur, saisie gardée ; des JEH donnés à un contact qui n'est plus intervenant sont enregistrés puis signalés. `422` sur `confirmation`, `liste_non_corrigee`, refus du document d'origine (`document_parent_obligatoire`… comme la génération — type et document d'origine contrôlés avant MET-10, rien n'est écrit), `nombre_de_phases`, `json_schema_invalid` (identifiant de livrable inconnu) |
| `POST /api/v1/generation` (corps `{…, confirmation}` — `confirmation: true` exigé pour régénérer un document `envoye` ou `signe` — la demande `confirmation` de l'aperçu —, sinon `422` sur le champ, type `confirmation_requise` ; rend `DocumentGenereOut` : le document et ses `avertissements`, GEN-12) | `manage` | GEN-03 à GEN-07, ADM-06 — `409 signature_en_cours` avant la copie, confirmé ou non, si un document de la même cible a un dossier de signature ouvert (de même depuis la carte) |
| `POST /api/v1/carte/generation/simulation` · `POST /api/v1/carte/generation/acompte` · `POST /api/v1/carte/generation/type-client` · `POST /api/v1/carte/generation/correction` · `POST /api/v1/carte/generation` · `POST /api/v1/carte/documents/pdf` (corps `{hubspot_deal_id, …}`) | signature HubSpot + `write` | HUB-08 à HUB-10, GEN-03 à GEN-07, GEN-17, GEN-18 — la génération et l'export rendent le contexte complet (celui de la génération avec ses `avertissements`, GEN-12), l'aperçu et l'enregistrement de l'acompte ou du type de client la forme propre de l'aperçu, la correction `CorrectionGenerationOut` (aperçu recalculé et incohérences créées) |
| `POST /api/v1/carte/retribution/lecture` (corps `{hubspot_deal_id}`) · `POST /api/v1/carte/retribution` (corps `{hubspot_deal_id, taux: [{hubspot_contact_id, taux_pourcent}], confirmation}`) | signature HubSpot + `write` | GEN-08 — fenêtre « Rétribution » de « Gestion intervenants », sur le modèle des frais : un taux par intervenant ; un taux hors de 50–60 % est **accepté** et signalé `inhabituel`, jamais refusé. Seule voie d'écriture du taux hors de l'édition libre du JSON (MET-17) |
| `POST /api/v1/carte/frais/lecture` · `POST /api/v1/carte/frais` (corps `{hubspot_deal_id, frais_gestion, eco_participation}`, chaque frais `{mode, valeur}`) | signature HubSpot + `write` | HUB-11, §5.4.4 — frais saisis en % du prix total signé ou en euros, figés en euros dans `frais_saisis` ; `422 pourcentages_excessifs` / `prix_inconnu` |
| `POST /api/v1/carte/documents/signature/apercu` → `ApercuSignatureOut` · `POST /api/v1/carte/documents/signature` · `…/signature/annulation` · `…/signature/relance` → `CarteContexteOut` (corps `SignatureCarteIn` : `{hubspot_deal_id, document_id}`, comme `ExportPdfCarteIn` — base commune `schemas/etude.DocumentCarteIn`) | signature HubSpot + `write` (`CarteAction`) | SIG-02, SIG-04, SIG-08 — mêmes services et refus que l'admin ; document d'une autre étude : `404` (garde commune `_controler_document`, action par `_agir_signature`). Chaque `DocumentCarteOut` (comme `DocumentGestionOut`) porte `signature: SignatureDocumentOut \| null` — `statut`, `statut_libelle`, `signataires: [SuiviSignataireOut]` (`ordre`, `role`, `role_libelle`, `statut`, `statut_libelle`, `horodatage`), `motif_fin`, `lien_pdf_signe`, `actions` (`envoyer` \| `relancer` \| `annuler`, dans cet ordre, selon l'état seul — nature, origine, statut, envoi ouvert et `signature_disponible` ; la carte ne les montre qu'avec `write`, `ecritureOuverte`) ; nul pour un document non signable jamais envoyé. `DocumentGestionOut.transitions_possibles` est vide pendant un envoi ouvert |

Une transaction sans étude renvoie un **état vide explicite** (`etude: null`), pas une erreur (HUB-06).

Middlewares (`main.py`, du plus interne au plus externe) : limite de taille du corps (413 ;
1 Mo, et sur les seules routes de fichier `ROUTES_IMPORT` la taille du fichier admis plus 1 Mo
d'enveloppe multipart : 25 Mo pour `POST /api/v1/documents`, les 20 Mo de PHA-01 pour
`POST /api/v1/phasage` et `POST /api/v1/phasage/depot` — un phasage technique dépasse couramment
le mégaoctet, ce qui est précisément pourquoi il ne passe pas par `hubspot.fetch()`, §4.5 ; les
deux routes de dépôt ont donc un chemin **statique**, l'étude voyageant dans le formulaire ou le
jeton, ces plafonds étant indexés par `(méthode, chemin)` exact), limitation de débit (429,
§3.3), contrôle d'origine des écritures par cookie (403, `auth/origine.py` — `SameSite=Lax`
laisse partir le cookie depuis tout sous-domaine d'`etic-insa.com`, et un multipart n'a pas de
preflight), `CorrelationIdMiddleware`,
`SessionMiddleware`, CORS **restreint** aux origines du front, en-têtes de sécurité
(`Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: no-referrer`, CSP). HSTS est posé par l'application : le Traefik de Dokploy
redirige HTTP → HTTPS mais n'envoie pas cet en-tête. `/docs`, `/redoc`, `/openapi.json` **désactivés si `APP_ENV=prod`**.

---

## 8. Frontend admin (`docs.etic-insa.com`)

React 19 + TypeScript + **Vite**, **Tailwind CSS**, **TanStack Query v5**, `react-router-dom` v7
en **data router** (`createBrowserRouter`).

- Arborescence de routes : `Root` (providers) → routes publiques (`/login`, `/auth/callback`) →
  `ProtectedRoute` → `AccesAdmin` → `Layout` → `PageBoundary` (ErrorBoundary remontée à chaque
  changement de route : une page qui plante garde la navigation) → pages.
- Pages : `/etudes`, `/etudes/:id` (JSON d'étude, phasage et génération — **lien profond de
  HUB-05**, ADM-05, ADM-06), `/documents` (explorateur ADM-01), `/incoherences` (§5.1.1),
  `/types-document` (ADM-03 : liste allégée — code, libellé, état du template, nombre de balises,
  archivage et suppression dans le menu « ⋯ » de la ligne), `/types-document/:id` (page d'un type
  en trois onglets : Informations ; Balises — ajout en masse depuis le référentiel, comparaison au
  template ; Avenants — reçoit des avenants, en est un, ou aucun), `/balises` (référentiel des
  balises, ADM-03, §15.15), `/parametres` (ADM-04), `/correspondance-hubspot` (ADM-04, §15.12),
  `/audit` (NFR-04). Plus `/phasage/depot` (AUTH-09), **hors** `ProtectedRoute` : la page de dépôt
  n'a pas de session, son jeton signé fixe à lui seul l'étude et le membre. Seule page embarquable, dans une fenêtre HubSpot (§5).
- **Client HTTP unique** `api/client.ts` : `credentials: "include"`, parse l'enveloppe d'erreur et
  lève `ApiError { status, code, message, details }`, émet un événement global sur 401.
- Un hook TanStack Query par ressource (`useEtudes`, `useDocuments`…) au-dessus d'un module
  `api/*.ts`. `retry: 1`, `refetchOnWindowFocus: false`.
- `AuthContext` expose `me`, `peutAdministrer`, `isSuperadmin`, `logout`. `AccesAdmin` rend la
  page de profil (`ProfilPage` : identité, droits, déconnexion) à tout membre sans `eticdocs.manage`,
  quelle que soit l'URL (AUTH-08) : les pages n'ont **aucune** variante lecture seule ni garde de
  droit. **Cosmétique** : le serveur fait autorité.
- **Types dérivés de l'OpenAPI** : `npm run gen:api` interroge `create_app().openapi()` *sans
  démarrer de serveur* et produit `src/types/openapi.gen.ts`, **commité** ; `src/types/api.ts` est
  une façade qui ré-exporte sous des noms métier. La CI régénère et exige `git diff --exit-code`,
  puis le build du front (`tsc -b`) compile contre ce fichier — un champ Pydantic renommé devient
  une erreur de compilation, pas un `undefined` au runtime.
- État dégradé lisible partout (NFR-06) : composants `EmptyState` / `ErrorState` — jamais d'écran
  vide, jamais de spinner infini.
- **Charte (CHA-01)** : thème clair, moderne, sobre. Accent orange HubSpot `#FF7A59` défini en
  **un point unique** — le thème Tailwind (`--color-accent`) ; aucune valeur `#FF7A59` en dur
  ailleurs dans le code. Les **logos** (`src/assets/*.svg`) font exception : l'orange appartient à
  leur dessin, pas au thème.
- **Marques** : `components/Logo.tsx` est le point unique d'emploi des logos. `LogoEtic` (le logo
  de l'association) n'apparaît que sur l'écran de connexion — on y arrive sans session, avant
  d'entrer dans l'outil ; `LogoEticDocs` partout où c'est l'application qui parle (colonne de
  navigation, `ProfilPage`). L'onglet du navigateur porte la variante **sombre** :
  `public/favicon.svg` est une copie à l'identique d'`assets/etic-docs-sombre.svg` — un second
  fichier est inévitable, `index.html` le référençant en dur avant le bundle, hors de portée d'un
  import. Retoucher le logo, c'est donc toucher aux **deux** fichiers.
- **Cadrage : aucune marge dans le fichier.** Un `viewBox` épouse son dessin, la taille se règle
  en CSS. Les trois ETIC Docs partagent `56 64 400 400` : collé en haut et en bas, plus 40 unités
  de part et d'autre — non pas une marge, mais la **mise au carré** d'un dessin de 320 × 400, dont
  l'onglet, les favoris et les tuiles d'écran d'accueil ont besoin. Le logo ETIC, en paysage, est
  cadré au plus près (`26.16 73 200.84 107`). Les dimensions intrinsèques passées à `<img>` dans
  `Logo.tsx` suivent ces `viewBox` : changer l'un sans l'autre déforme le logo.
  La variante `etic-docs-sombre.svg` ne sert **que** de favicon — l'interface est en thème clair
  (CHA-01) et n'a pas d'emploi pour elle.

## 9. Carte HubSpot (`hubspot-card/`)

Projet développeur HubSpot : `hsproject.json`, app privée (`src/app/app-hsmeta.json`, scopes de
**lecture seule**, INT-02), UI Extension React sur la fiche **Transaction**, en **deux cartes** (§6.1, §15.31) :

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
C'est la source à consulter **avant** d'inventer un motif : structure de projet, `permittedUrls`,
appels `hubspot.fetch()`, popup iframe, tableaux, journalisation. La correspondance exigence par
exigence est tenue dans `hubspot-card/README.md`. Les fichiers de configuration s'appellent
`*-hsmeta.json` (`app-hsmeta.json` pour l'app, un par carte dans `src/app/cards/`) : sur la
plateforme 2026.03, un fichier dont le nom ne se termine pas par `-hsmeta.json` n'est pas lu comme
une configuration de composant.

La carte d'étude a quatre onglets (§7.1) : **Documents**, **Intervenants**, **Phasage**,
**Trésorerie**, sous un en-tête qui porte **« Rafraîchir la synchro »** (HUB-04), **« Ouvrir
l'admin »** (HUB-05, lien profond `ADMIN_BASE_URL/etudes/{id}`) et le bandeau des incohérences.
Chaque onglet a un emplacement d'actions : le Lot 2 y a placé les siennes (HUB-07 à HUB-12, cahier
§7.3), le Lot 3 y ajoute les siennes (§7.4), sans refonte : l'envoi en signature, sa relance et
son annulation dans le menu « … » d'un document, confirmés par une fenêtre, le suivi des
signataires sous son statut (SIG-04, SIG-08, SIG-09 ; `hubspot-card/README.md`). L'admin porte les
mêmes actions sur la ligne d'un document (`components/documents/LigneDocument.tsx`,
`ModaleSignature.tsx`, dont l'en-tête — fichier, étude, intervenant — est celui de `ModaleStatut`,
`EnTeteDocument.tsx`). Côté carte, un seul appel, `api/client.ts::agirSignature(action, …)` ; la
fenêtre de confirmation (`FenetreSignature`) tient elle-même son état d'action et son refus.

Tous les appels passent par **`hubspot.fetch()`** vers `/api/v1/carte/*` (AUTH-03). **CHA-02** : la
carte n'utilise **que** des composants du SDK `@hubspot/ui-extensions` — pas de CSS maison, pas de
composant hors SDK.

Les réponses de la carte ont des schémas **propres** (`schemas/carte.py`), qui ne portent que ce
qu'elle lit : un JSON d'étude non conforme ne la fait donc plus échouer (seuls ses intervenants
lisibles sont servis), et `tests/test_contrat_carte.py` vérifie l'accord dans les deux sens avec
`hubspot-card/src/app/cards/api/types.ts`. Chaque écriture rend le contexte complet, que la carte
applique sans le relire.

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
fait foi, et `DATABASE.md` §4.7 l'énumère. Il couvre l'import, le statut, la génération et l'export
PDF d'un document, la confirmation des rétributions, l'édition et la resynchronisation du JSON, les
six actions de l'analyse de phasage, les référentiels des types et des balises, les paramètres, la
création et l'alignement d'une étude, les incohérences et le liage de compte. Il n'est **pas recopié
ici** : une liste recopiée à la main est précisément ce que §13.1 met en garde de faire.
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
nécessaire, suite complète en quelques secondes. `tests/__init__.py` pose l'environnement **avant**
tout import de `app.*` (moteur et singleton de settings capturés à l'import ; un paquet s'initialise
avant ses modules, ce que ruff ne peut pas réordonner). `conftest.py` construit l'app et ouvre
son `TestClient` (donc son `lifespan`) **une fois par session** ; la fixture `client` rejoue
`check_startup_configuration` à chaque test, vide les cookies et ferme le pool HTTP partagé.
Entre chaque test, il vide les tables et purge les états globaux (cache de settings, caches
d'introspection et de droits, compteurs de la limitation de débit). Les tests qui lisent les
sources du front ou de la carte portent le marqueur `croise` (`tests/test_marqueur_croise.py`) :
`scripts/verifier.sh` ne rejoue qu'eux quand seuls le front ou la carte changent. Des
**fabriques** en fixtures (`make_etude`, `make_document`, `make_type_document` — types libres
seulement, dont `accepte_avenants` —, `type_reference` — un type de référence semé, modifié par
attribut, liens d'avenant de départ compris —, `principal_manage`, `principal_write`, `principal_read`, `entetes_carte`) :
un test lisible ne construit pas ses lignes à la main. Les appels externes sont mockés avec `respx`
— **aucun test ne sort sur le réseau** ; pour les balises sur une propriété du portail (§15.15),
`definitions_hubspot` déclare les définitions d'un objet (`GET /crm/properties/2026-09/{objet}`)
et `lecture_groupee_hubspot` sa lecture groupée (`POST /crm/objects/2026-09/{objet}/batch/read`).
La route de la transaction (`MOTIF_TRANSACTION_HUBSPOT`) n'accepte que son chemin exact : celui
de ses associations le prolonge.
`tests/aides.py` porte les aides partagées : `rattacher_balise` (balise du référentiel, créée au
besoin, rattachée à un type) et `appels` (appels reçus par un service simulé, par méthode et
préfixe de chemin) et `sources_front` (sources du front ou de la carte lues par les tests croisés,
`node_modules` élagué, tests écartés sur demande). Le référentiel des balises a sa suite, `tests/test_balises.py`. Les
planificateurs de `services/rendus/` (§5.7) ont les leurs, `tests/test_rendus_*.py`, nommées par
exigence (`test_gen11_…`) : fonctions pures, ni fixture, ni mock — sauf les exécuteurs Docs et
Slides (`test_rendus_executeur_docs.py`, `test_rendus_executeur_slides.py`), joués sur le modèle
en mémoire du faux service et relus structurés.
`tests/faux_elements.py` porte `FauxElements`, un `FournisseurElements` donné par le test ;
`tests/test_generation_composee.py` joue la génération composée d'un PVF de bout en bout,
`tests/test_generation_composee_slides.py` celle d'une PC réduite. Les tests visent la **couche service et l'API**, pas les détails
d'implémentation.

Couverture minimale du squelette : MET-13/14 (extraction du numéro), MET-03 (mapping des rôles),
MET-06/07 (validation et recalcul du JSON), DATA-03 (transitions de statut), AUTH-01/02/08
(401 sans session, 403 en `read` sur toute route de l'admin), AUTH-03 (signature altérée → 401, valide → traitement),
AUTH-04 (rapprochement à la première requête), NFR-04 (une entrée d'audit exacte par action),
NFR-06 (service externe indisponible → état dégradé, aucune écriture partielle), INT-06 (abstraction
signature avec l'implémentation factice), INT-08 (abstraction IA avec l'implémentation factice) et
PHA-02 (extraction complète sans manque, extraction lacunaire sans valeur inventée, résultat hors
schéma rejeté), `/health`.

**Frontend** — `vitest` sur les utilitaires, hooks et composants — environnement `node` pour la
logique pure (`*.test.ts`), `jsdom` pour les composants et les rares utilitaires qui lisent le
navigateur —, `oxlint`, `tsc -b`.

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
   sans le paquet local (absent de PyPI) ; job joué aussi un matin sur deux sur `main` (`schedule`),
   avec le job 6 — toute exception documentée en commentaire avec sa justification
   d'atteignabilité ;
   3 bis. **carte HubSpot** : `npm ci`, `lint`, `typecheck`, `format:check`, `vitest` ;
4. **front admin** : `oxlint`, `vitest`, puis `npm run build` (`tsc -b` + `vite build`, la commande
   même du `Dockerfile`) ;
5. **migrations** : sur un service `postgres:18` (majeure d'ETIC Data) provisionné comme ETIC Data
   (propriétaire non superutilisateur, rôle `eticdocs_app` créé d'avance), `alembic upgrade head`,
   comparaison du catalogue aux modèles, dans les deux sens (tables, colonnes et nullabilité,
   contraintes, `ON DELETE` des clés étrangères, index, listes fermées), plus les trois index
   en SQL brut, éprouvé du référentiel des balises (clé unique, rattachements en cascade),
   tentative réelle
   d'`UPDATE`/`DELETE`/`TRUNCATE` sur `evenements_audit` avec le rôle applicatif (doit échouer),
   seed deux fois, `alembic downgrade base` (schéma vide exigé), puis `upgrade head` et contrôles
   rejoués (`.github/scripts/migrations_postgres.py`) ;
6. **images Docker** : `docker build` de `backend/Dockerfile` et de `frontend/Dockerfile`, aux
   contextes de `docker-compose.yml`, sans cache ni publication, **scan Trivy** des deux images
   (failles HIGH et CRITICAL qui ont un correctif, système comme Python :
   `.github/scripts/scanner-images.sh`, Trivy épinglé par digest dans `.github/trivy/Dockerfile`)
   et **cycles de vie** des images de base (`.github/scripts/cycles-images.sh` ; pourquoi :
   `EXPLOITATION.md` §5),
   puis démarrage des deux conteneurs : le backend contre un service `postgres:18` provisionné
   comme au job 5 (son entrypoint migre et seede, puis le lifespan contrôle la configuration) et
   sonde `/health` (90 s au plus), le frontend et sonde `/healthz` (30 s au plus). Seul job qui
   exerce les images : une montée d'image de base (PR `deps(docker)`) échappe aux autres. Joué
   aussi un matin sur deux sur `main`, sur les images de base du jour.

Chaque job a un `timeout-minutes` ; dans un job à plusieurs contrôles, chacun tourne dès que
l'installation a réussi. Sur `main`, un groupe de concurrence par commit : aucun run n'en annule un
autre. Aucune règle GitHub n'impose le verdict, et aucune n'est prévue : il ne conditionne pas
encore le déploiement (`EXPLOITATION.md` §4, action 12).

## 12. Déploiement

`docker-compose.yml` : `api` et `frontend` (nginx) en permanence, plus `postgres` et `backup`
**réservés au développement local** — les deux portent le profil Compose `dev` et ne démarrent pas
sans lui. Déploiement en **projet Dokploy**, comme ETIC Members. `api` et `frontend` se
construisent sans cache et sur les images de base du jour (`build.pull`, `build.no_cache`) :
la production porte les mêmes versions que l'image scannée par le job 6 (`EXPLOITATION.md` §5).

En production, la base `eticdocs` vit sur **ETIC Data**, l'instance PostgreSQL mutualisée du VPS
(`docs/etic-data/README.md`, cahier §10.1) — hôte `etic-data-cb7s2d:5432`, rôles `eticdocs_owner`
(migrations) et `eticdocs_app` (runtime) provisionnés le 2026-08-30. Le service `postgres` y est
désactivé (profil Compose) et seul l'hôte de `DATABASE_URL` change. Mutualiser l'instance, c'est
aussi mutualiser les sauvegardes — ne pas maintenir un dispositif parallèle est une exigence, pas un
raccourci : `eticdocs` est couverte par le service backup d'ETIC Members (rôle `etic_backup`), qui
sauvegarde toute l'instance. La procédure de restauration est documentée dans `EXPLOITATION.md` §3 et
**testée avant mise en production** (DEP-03).

**Réseau** : `api` et `frontend` sont rattachés à `dokploy-network`, déclaré `external`. C'est le
seul réseau depuis lequel `etic-data-cb7s2d` se résout, et celui par lequel le Traefik de Dokploy
atteint les conteneurs. **TLS et routage assurés par ce Traefik** — la stack n'embarque pas son
propre reverse proxy (DEP-01). Ce proxy doit **écraser** `X-Forwarded-Proto` et
`X-Forwarded-Host` : la signature HubSpot v3 porte sur l'URL publique, et des en-têtes simplement
relayés seraient forgeables, donc la vérification contournable (AUTH-03, NFR-01).

Migrations Alembic et seed idempotent joués au démarrage du conteneur `api`. Limites de ressources
déclarées (risque 14.5, VPS mutualisé avec ETIC Members). Configuration du front à l'exécution via
`window.__ENV__` écrit par l'entrypoint nginx : la **même image** sert dev/staging/prod.

**Contrainte : un seul worker uvicorn** (`backend/Dockerfile`, sans `--workers`). Plusieurs états
vivent en mémoire du processus et ne sont justes que s'il est unique :

- les verrous de rafraîchissement de session (`auth/deps.py`) — sans eux, deux workers rejouent le
  même jeton de rotation, à usage unique, et ETIC Members révoque toute la chaîne ;
- les caches d'introspection et de droits, avec leurs registres d'appels en vol
  (`auth/etic_members.py`), et le cache des officiers (`integrations/annuaire.py`) — dupliqués, ils
  multiplient les appels amont sans rien casser ;
- les compteurs de la limitation de débit — répartis sur N workers, chaque plafond est multiplié
  par N ;
- les analyses de phasage `en_cours` (`services/analyse_phasage.py`) : leur tâche de fond vit dans
  le processus, et le `lifespan` ferme au démarrage **toutes** les lignes `en_cours`, tenues pour
  orphelines. Un second worker, ou un déploiement qui démarre le nouveau conteneur avant d'arrêter
  l'ancien, ferait échouer les analyses en vol de l'autre processus. Une ligne `en_cours` restée
  sans tâche hors redémarrage est fermée à la lecture de l'état au-delà de `DUREE_MAX_EN_COURS`
  (échéance de l'appel au fournisseur d'IA plus une marge pour le Drive et HubSpot : 15 min).

Passer à plusieurs workers ou réplicas exige d'abord de déplacer ces états dans un stockage partagé
(PostgreSQL, ou un Redis à ajouter) — à défaut, une affinité de session ne couvre que les verrous,
pas les plafonds.

---

## 13. Règles de maintenance de ce document

- Un symbole listé ici est un **contrat** : le renommer met à jour ce document dans le même commit.
- Une migration qui change le schéma met à jour `DATABASE.md` dans le même commit.
- Un changement de contrat externe met à jour `INTEGRATIONS.md` dans le même commit.
- Les commentaires du code expliquent le **pourquoi**, surtout devant un contournement ou un
  compromis assumé — le **quoi** se lit dans le code.

### 13.1 Invariants — à ne pas casser

Vérifiés code en main par l'audit du Lot 1 (2026-09-06) et son contre-audit (2026-09-17). Un
changement qui en dégrade un est une régression, même s'il ferme un autre point.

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
- **Signature électronique** : interface neutre et implémentation factice ; aucun code LiveConsent.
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
