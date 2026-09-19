/**
 * HUB-02 — « Gestion trésorerie ».
 *
 * Liste les documents de trésorerie référencés (FA, FI, FS…), avec statut et liens d'ouverture.
 *
 * **Aucune action de génération, et il n'y en aura pas** : la comptabilité et la génération des
 * factures sont opérées par **Pennylane**, qui dispose de sa propre extension HubSpot
 * (§3.3, §6.5, INT-07). ETIC Docs se limite au référencement et à la visualisation. Ajouter ici
 * un bouton « Générer une facture » contredirait une décision explicite du cahier.
 */

import { SectionCarte } from '../components/SectionCarte.tsx';
import { ListeDocuments } from '../components/ListeDocuments.tsx';
import type { DocumentCarte } from '../api/types.ts';

interface ProprietesSectionTresorerie {
  documents: DocumentCarte[];
  peutEcrire: boolean;
}

export function SectionTresorerie({ documents }: ProprietesSectionTresorerie) {
  return (
    <SectionCarte
      titre="Gestion trésorerie"
      /*
       * Emplacement d'actions de la section (§7.1), vide aux Lots 1 et 2 (§15.2 tranchée).
       * TODO(Lot 3 — §7.4) : formulaire de demande liée à la trésorerie, adossé aux **devis
       * HubSpot** existants (la gestion des devis reste native à HubSpot, §3.3).
       * Aucune action de génération de facture ne doit être ajoutée ici (§6.5, INT-07).
       */
      actions={undefined}
    >
      {/* Le SDK n'a pas d'illustration « facture » : le panier de produits est celle du
          catalogue qui évoque l'achat et la facturation (Commerce Hub). */}
      <ListeDocuments
        documents={documents}
        imageVide="productsShoppingCart"
        messageVide="Aucun document de trésorerie référencé. Les factures sont générées par Pennylane ; elles apparaissent ici une fois importées dans ETIC Docs."
      />
    </SectionCarte>
  );
}
