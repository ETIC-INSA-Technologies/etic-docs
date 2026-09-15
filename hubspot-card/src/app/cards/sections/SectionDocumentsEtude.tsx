/**
 * HUB-01 — « Documents d'étude ».
 *
 * Liste les documents contractuels (CE, CC, BC) **et les autres fichiers** référencés dans
 * ETIC Docs pour l'étude, avec type, statut et lien d'ouverture Drive. Les documents de
 * trésorerie sont exclus : ils ont leur propre section (HUB-02).
 */

import { SectionCarte } from '../components/SectionCarte.tsx';
import { ListeDocuments } from '../components/ListeDocuments.tsx';
import type { DocumentCarte } from '../api/types.ts';

interface ProprietesSectionDocumentsEtude {
  documents: DocumentCarte[];
  /** AUTH-06 — réservé aux actions d'écriture du Lot 2 (voir l'emplacement d'actions ci-dessous). */
  peutEcrire: boolean;
}

export function SectionDocumentsEtude({
  documents,
}: ProprietesSectionDocumentsEtude) {
  return (
    <SectionCarte
      titre="Documents d’étude"
      /*
       * Emplacement d'actions de la section (§7.1), vide au Lot 1.
       * TODO(Lot 2 — §7.3) : création de documents pré-remplis (référentiel des types et
       * balises §8.3, contexte d'étude agrégé GEN-01) et envoi en signature au contact de rôle
       * « Signataire » (`signataire_decideur`, INT-06, après contrôle de fraîcheur MET-10).
       * Passer les boutons via `actions={…}` ; les masquer si `peutEcrire` est faux (AUTH-06).
       */
      actions={undefined}
    >
      {/* Les documents d'étude (CE, CC, BC…) sont des contrats destinés à la signature :
          l'illustration « signature électronique » du SDK est celle qui s'en rapproche le plus. */}
      <ListeDocuments
        documents={documents}
        imageVide="electronicSignature"
        messageVide="Aucun document d’étude référencé pour le moment. Les documents importés depuis l’admin ETIC Docs apparaîtront ici."
      />
    </SectionCarte>
  );
}
