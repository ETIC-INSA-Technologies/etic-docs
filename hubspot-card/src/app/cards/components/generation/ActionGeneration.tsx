/**
 * Création d'un document pré-rempli depuis la carte : **HUB-08** dans « Documents d'étude » et
 * **HUB-09** dans « Gestion intervenants » — même parcours, un seul composant, l'intervenant en
 * plus.
 *
 * Le parcours, de bout en bout, dans une barre latérale de quelques centaines de pixels :
 *
 * 1. un bouton dans l'emplacement d'actions de la section (§7.1) ouvre une **fenêtre** (`Modal` du
 *    SDK, `FenetreGeneration.tsx`) : la liste des types, les données manquantes et la
 *    confirmation ne tiennent pas dans la colonne sans repousser les documents hors de l'écran ;
 * 2. le choix du type **simule** aussitôt (GEN-04, GEN-06) : la fenêtre dit ce que la
 *    génération ferait avant qu'on la lance, et pose ce que le serveur demande (`Demandes.tsx`,
 *    §5.7) — un intervenant ou un livrable à désigner, dont la réponse resimule. Un utilisateur
 *    ne découvre jamais un refus après avoir cliqué sur « Générer » ;
 * 3. ce qui manque s'affiche avec l'endroit où le corriger, et « Revérifier » recontrôle après
 *    une correction dans HubSpot, sans rien générer. Un taux de rétribution manquant se règle
 *    dans la fenêtre « Rétribution » de « Gestion intervenants » (GEN-08) : la fenêtre de
 *    génération se rouvre ensuite, vierge, et resimule ;
 * 4. si un document de ce type existe déjà, la fenêtre annonce l'issue et, s'il est envoyé ou
 *    signé, **suggère l'avenant avant** de proposer de passer outre (GEN-06) ;
 * 5. « Générer » crée le document (GEN-03) et referme la fenêtre : la réponse est le contexte
 *    complet de la carte, appliqué tel quel — la nouvelle entrée apparaît dans sa section, ou sous
 *    son intervenant, au statut brouillon.
 *
 * Un avenant (§15.14) suit le même parcours, mais part de son document d'origine
 * (`ActionAvenant.tsx`) : les types d'avenant ne figurent pas dans les types générables.
 *
 * **Ce que voit un `eticdocs.read`** : rien de tout cela. Les trois routes de génération sont des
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
   * Livrable du document (PVFR, MET-20) : celui de la ligne de la section « Livrables » d'où part
   * l'action — la demande de livrable de l'aperçu est déjà répondue. Absent pour tout autre
   * document.
   */
  livrableId?: string | null;
  /**
   * Types que **cette** section propose : non archivés, dotés d'un template et de la cible de la
   * section. La liste est filtrée par l'appelant, qui sait quelle section il est.
   */
  typesProposables: TypeGenerable[];
  /** Identifiant unique de la fenêtre : une par section, une par intervenant. */
  idFenetre: string;
  titreFenetre: string;
  libelleBouton: string;
  /** Noms des intervenants, pour une demande d'intervenant que l'aperçu poserait (MET-16). */
  nomsIntervenants: ReadonlyMap<string, string>;
  onContexte: (contexte: ContexteCarte) => void;
  /** Relit le contexte de la carte : appelée à la fermeture après un refus pour incohérence. */
  onRafraichirContexte: () => void;
}

export function ActionGeneration({
  hubspotDealId,
  hubspotContactId,
  livrableId = null,
  typesProposables,
  idFenetre,
  titreFenetre,
  libelleBouton,
  nomsIntervenants,
  onContexte,
  onRafraichirContexte,
}: ProprietesActionGeneration) {
  const generation = useGeneration(hubspotDealId, {
    hubspotContactId,
    livrableId,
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
          nomsIntervenants={nomsIntervenants}
          onRafraichirContexte={onRafraichirContexte}
        />
      }
    >
      {libelleBouton}
    </Button>
  );
}
