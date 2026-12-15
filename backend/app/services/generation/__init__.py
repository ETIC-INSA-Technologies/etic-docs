"""Génération des documents — GEN-03 à GEN-07 (cahier §5.5).

La rétribution des intervenants (GEN-08) a sa fenêtre et son service, `services/retribution.py` :
un document qui imprime le taux le lit comme une autre donnée, et ne le règle pas.

Ce paquet **orchestre** ; il n'invente rien. Tout ce qu'il enchaîne existe déjà :
la resynchronisation à l'action (`synchronisation_action`, MET-10), l'agrégation du contexte
(`contexte_etude`, GEN-01 et GEN-07), la résolution des balises (`resolution_balises`, GEN-02),
la copie et la corbeille du Drive (`integrations/drive`), le remplissage d'un template
(`integrations/docs_slides`), l'écriture du JSON (`etudes_json`) et le journal (`audit`). Sa
seule matière propre est l'**ordre** de ces gestes, et ce qu'il faut défaire quand l'un échoue.

Un module par responsabilité :

- `preparation` — tout ce qui peut refuser, avant la copie : contrôles en base, template,
  contexte, résolution des balises → `Preparation`, partagée par l'aperçu et l'écriture ;
  l'aperçu, lui, rend un `Apercu`, arrêté à une désignation non répondue ;
- `demandes` — ce que la fenêtre de génération demande, décidé par le serveur d'après la
  cible, la nature et le template du type (§5.7) : désignations, type de client, acompte,
  corrections, puis confirmation ;
- `correction` — l'enregistrement de la fenêtre de correction des phases et des livrables
  (GEN-17), à part et avant la génération, qui rend l'aperçu recalculé ;
- `ecriture` — dossier de dépôt, copie, remplacement des balises et ses vérifications,
  référencement, compensation, corbeille d'après `commit` ;
- `export_pdf` — l'export PDF à la demande (GEN-05) ;
- `sorties` — les formes publiques (aperçu, donnée manquante, avenant suggéré) ;
- `acompte` — la fenêtre d'acompte d'une PC, CE ou BC (GEN-18), enregistrée avant la
  génération, qui rend l'aperçu recalculé ;
- `type_client` — la fenêtre du type de client (GEN-14), enregistrée de même ;
- `recettes` — les lignes de recette de l'échéancier (GEN-13), enregistrées de même ;
- `synthese_cc` — la fenêtre de synthèse d'une convention cadre (GEN-20), enregistrée de même ;
- `fenetre` — la séquence que ces fenêtres partagent : type, resynchronisation, écriture,
  aperçu recalculé.

Ce module réexporte ce que les routes et les tests appellent : `generation.preparer`,
`generation.generer`… restent les noms d'usage.

------------------------------------------------------------------------------------------
L'ordre, et pourquoi il est celui-là (NFR-06)
------------------------------------------------------------------------------------------

Tout ce qui peut refuser la génération est fait **avant** la copie du template : MET-10, le
type et son template, l'invariant des documents intervenants (MET-16), le contexte, la
résolution des balises (GEN-04) et la confirmation d'une régénération (GEN-06). C'est la
contrainte explicite du cahier : « Le refus intervient avant la copie : aucun fichier créé. »

Après la copie, il ne reste que des pannes et deux refus qui ne se constatent qu'à ce moment
(une balise que Google n'a pas pu remplacer, un brouillon changé entre-temps) — et chacun est
**compensé** : la copie part à la corbeille du Drive (`drive.supprimer`, idempotent) et la
transaction est annulée. C'est vrai du remplissage des balises, du référencement en base et
du `commit` lui-même, que ce service fait **explicitement** plutôt que de le laisser à la
dépendance de requête : sans cela, un `commit` refusé surviendrait après le retour du
service, hors de portée de toute compensation, et laisserait sur le Drive un document que
rien ne référence.

La mise à la corbeille du **fichier remplacé** (GEN-06) vient, elle, **après** le `commit` :
tant que la nouvelle référence n'est pas validée, l'ancien fichier est le seul que le document
possède, et le mettre à la corbeille avant reviendrait à faire dépendre son sort d'un `commit`
qui peut encore échouer. Dans cet ordre, un `commit` refusé ne laisse rien du tout — ni copie,
ni ligne, ni fichier perdu. Reste un résidu, borné et journalisé : si la corbeille échoue
*après* le `commit`, l'ancien fichier survit dans le dossier de l'étude sans être référencé.
C'est une panne Drive survenant juste après une copie Drive réussie, et le geste qui reste dû
est réversible : l'échec est journalisé avec l'identifiant du fichier, et la génération, elle,
a bien eu lieu. La faire échouer serait pire — l'utilisateur relancerait, et produirait une
copie de plus.

------------------------------------------------------------------------------------------
Données personnelles (MET-18, NFR-05)
------------------------------------------------------------------------------------------

Le contexte intervenant (GEN-07) porte une adresse, une date de naissance, une nationalité et
un numéro de sécurité sociale. **Rien n'en est écrit ni journalisé** : ni en base, ni dans
l'entrée d'audit, ni dans les logs. Le prénom et le nom ne servent qu'à nommer le dossier
Drive de l'intervenant (INT-03) et sont lus dans le contexte déjà agrégé, sans second appel au
CRM. Le **nom du fichier** généré n'en porte rien non plus : il est composé de l'identifiant
de l'étude et du type de document, et c'est le dossier qui désigne la personne — un nom de
fichier se recopie dans `documents.nom_fichier` et dans l'audit, conservés sans limite de
durée (`DATABASE.md` §10).
"""

from app.services.generation.acompte import enregistrer as enregistrer_acompte
from app.services.generation.ecriture import (
    RAISON_AVENANT_CONCURRENT,
    RAISON_BALISE_NON_REMPLACEE,
    RAISON_BROUILLON_CONCURRENT,
    RAISON_BROUILLON_MODIFIE,
    RAISON_DONNEES_MANQUANTES,
    generer,
)
from app.services.generation.export_pdf import (
    RAISON_DOCUMENT_ABSENT_DU_DRIVE,
    RAISON_EXPORT_IMPOSSIBLE,
    exporter_pdf,
    nom_fichier_pdf,
)
from app.services.generation.preparation import (
    RAISON_CONTRAT_INCOMPATIBLE,
    RAISON_TYPE_NON_GENERABLE,
    Apercu,
    Preparation,
    Regeneration,
    apercu,
    preparer,
    types_generables,
)
from app.services.generation.recettes import enregistrer as enregistrer_recettes
from app.services.generation.sorties import apercu_out, donnees_manquantes_out
from app.services.generation.synthese_cc import enregistrer as enregistrer_synthese_cc
from app.services.generation.type_client import enregistrer as enregistrer_type_client

__all__ = [
    "RAISON_AVENANT_CONCURRENT",
    "RAISON_BALISE_NON_REMPLACEE",
    "RAISON_BROUILLON_CONCURRENT",
    "RAISON_BROUILLON_MODIFIE",
    "RAISON_CONTRAT_INCOMPATIBLE",
    "RAISON_DOCUMENT_ABSENT_DU_DRIVE",
    "RAISON_DONNEES_MANQUANTES",
    "RAISON_EXPORT_IMPOSSIBLE",
    "RAISON_TYPE_NON_GENERABLE",
    "Apercu",
    "Preparation",
    "Regeneration",
    "apercu",
    "apercu_out",
    "donnees_manquantes_out",
    "enregistrer_acompte",
    "enregistrer_recettes",
    "enregistrer_synthese_cc",
    "enregistrer_type_client",
    "exporter_pdf",
    "generer",
    "nom_fichier_pdf",
    "preparer",
    "types_generables",
]
