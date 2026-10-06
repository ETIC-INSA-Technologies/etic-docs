/**
 * Création d'un document pré-rempli depuis la carte : **HUB-08** dans « Documents d'étude » et
 * **HUB-09** dans « Gestion intervenants » — même parcours, un seul composant, l'intervenant en
 * plus.
 *
 * Le parcours, de bout en bout, dans une barre latérale de quelques centaines de pixels :
 *
 * 1. un bouton dans l'emplacement d'actions de la section (§7.1) ouvre une **fenêtre** (`Modal` du
 *    SDK, `FenetreGeneration.tsx`) : la liste des types, les données manquantes, la rétribution et
 *    la confirmation ne tiennent pas dans la colonne sans repousser les documents hors de l'écran ;
 * 2. le choix du type **simule** aussitôt (GEN-04, GEN-06, GEN-08) : la fenêtre dit ce que la
 *    génération ferait avant qu'on la lance. Un utilisateur ne découvre jamais un refus après
 *    avoir cliqué sur « Générer » ;
 * 3. ce qui manque s'affiche avec l'endroit où le corriger, et « Revérifier » recontrôle après
 *    correction dans HubSpot, sans rien générer ;
 * 4. pour une proposition commerciale, la fenêtre de rétribution fixe les taux (GEN-08) ;
 * 5. si un document de ce type existe déjà, la fenêtre annonce l'issue et, s'il est envoyé ou
 *    signé, **suggère l'avenant avant** de proposer de passer outre (GEN-06) ;
 * 6. « Générer » crée le document (GEN-03) et referme la fenêtre : la réponse est le contexte
 *    complet de la carte, appliqué tel quel — la nouvelle entrée apparaît dans sa section, ou sous
 *    son intervenant, au statut brouillon.
 *
 * Un avenant (§15.14) suit le même parcours, mais part de son document d'origine
 * (`ActionAvenant.tsx`) : les types d'avenant ne figurent pas dans les types générables.
 *
 * **Ce que voit un `eticdocs.read`** : rien de tout cela. Les quatre routes de génération sont des
 * écritures (§7.1) et répondent `403` à un lecteur ; le bouton n'est donc pas rendu. Une
 * incohérence ouverte le retire aussi, la consultation restant entière (§5.1.1).
 */

import { Button } from '@hubspot/ui-extensions';

import type { ContexteCarte, TypeGenerable } from '../../api/types.ts';
import { useGeneration } from '../../hooks/useGeneration.ts';
import { FenetreGeneration } from './FenetreGeneration.tsx';

interface ProprietesActionGeneration {
  hubspotDealId: string;
  /**
   * Intervenant du document (HUB-09, MET-16) ; `null` pour un document d'étude (HUB-08). Il vient
   * de la ligne d'où part l'action : le choix est fait, il n'est pas redemandé.
   */
  hubspotContactId: string | null;
  /**
   * Types que **cette** section propose : non archivés, dotés d'un template et de la bonne famille. La
   * liste est filtrée par l'appelant, qui sait quelle section il est.
   */
  typesProposables: TypeGenerable[];
  /** Identifiant unique de la fenêtre : une par section, une par intervenant. */
  idFenetre: string;
  titreFenetre: string;
  libelleBouton: string;
  /** Identifiant du portail, pour les liens vers les fiches contact de la rétribution. */
  portalId: number;
  /** Noms des intervenants lus dans HubSpot, pour nommer chaque taux de la rétribution. */
  nomsIntervenants: ReadonlyMap<string, string>;
  onContexte: (contexte: ContexteCarte) => void;
  /** Relit le contexte de la carte : appelée à la fermeture après un refus pour incohérence. */
  onRafraichirContexte: () => void;
}

export function ActionGeneration({
  hubspotDealId,
  hubspotContactId,
  typesProposables,
  idFenetre,
  titreFenetre,
  libelleBouton,
  portalId,
  nomsIntervenants,
  onContexte,
  onRafraichirContexte,
}: ProprietesActionGeneration) {
  const generation = useGeneration(hubspotDealId, {
    hubspotContactId,
    documentParentId: null,
    onContexte,
  });

  // Aucun type non archivé doté d'un template pour cette section : il n'y a rien à proposer, et un
  // bouton ouvrant une liste vide serait un piège (GEN-03).
  if (typesProposables.length === 0) {
    return null;
  }

  return (
    <Button
      variant="secondary"
      size="sm"
      overlay={
        <FenetreGeneration
          generation={generation}
          idFenetre={idFenetre}
          titreFenetre={titreFenetre}
          typesProposables={typesProposables}
          portalId={portalId}
          nomsIntervenants={nomsIntervenants}
          onRafraichirContexte={onRafraichirContexte}
        />
      }
    >
      {libelleBouton}
    </Button>
  );
}
