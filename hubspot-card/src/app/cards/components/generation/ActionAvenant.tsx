/**
 * « + → Faire un avenant » sur un document signé (§5.3, §15.14).
 *
 * Un avenant se rattache toujours à son document d'origine, jamais à un autre avenant : il ne se
 * génère donc que depuis la ligne de ce document, qui fixe `document_parent_id`. Le serveur seul
 * dit si l'action existe — `types_avenant_possibles` est vide pour un document non signé, pour un
 * avenant, ou quand aucun type d'avenant ne complète ce type — et la carte n'y ajoute aucune
 * règle. La ligne ne monte ce composant que si la liste n'est pas vide. Un type possible donne
 * une entrée du menu ; plusieurs, une entrée chacun.
 *
 * Chaque entrée ouvre la fenêtre de génération ordinaire (`FenetreGeneration.tsx`) avec son type
 * déjà choisi : aperçu, données manquantes et « Générer » sont ceux de tout document. Un ARM
 * reprend l'intervenant de son RM côté serveur : aucun intervenant n'est envoyé.
 */

import { Dropdown } from '@hubspot/ui-extensions';
import { useMemo } from 'react';

import type { ContexteCarte, DocumentCarte } from '../../api/types.ts';
import { useGeneration } from '../../hooks/useGeneration.ts';
import { FenetreGeneration } from './FenetreGeneration.tsx';

/**
 * Ce qu'il faut à une liste de documents pour proposer l'avenant. Omis par une section qui n'en
 * génère pas (la trésorerie) ou pour un utilisateur qui ne peut pas écrire.
 */
export interface ContexteAvenant {
  hubspotDealId: string;
  /** Identifiant du portail, pour les liens vers les fiches contact de la rétribution. */
  portalId: number;
  /** Noms des intervenants lus dans HubSpot, pour nommer chaque taux de la rétribution. */
  nomsIntervenants: ReadonlyMap<string, string>;
  /** Applique le contexte rendu par la génération : l'avenant apparaît sous son document. */
  onContexte: (contexte: ContexteCarte) => void;
  /** Relit le contexte de la carte : appelée à la fermeture après un refus pour incohérence. */
  onRafraichirContexte: () => void;
}

/**
 * Le contexte d'avenant d'une section, `undefined` si l'utilisateur ne peut pas écrire. Mémoïsé :
 * il descend jusqu'à chaque ligne de document.
 */
export function useContexteAvenant(
  peutEcrire: boolean,
  {
    hubspotDealId,
    portalId,
    nomsIntervenants,
    onContexte,
    onRafraichirContexte,
  }: ContexteAvenant,
): ContexteAvenant | undefined {
  return useMemo(
    () =>
      peutEcrire
        ? {
            hubspotDealId,
            portalId,
            nomsIntervenants,
            onContexte,
            onRafraichirContexte,
          }
        : undefined,
    [
      peutEcrire,
      hubspotDealId,
      portalId,
      nomsIntervenants,
      onContexte,
      onRafraichirContexte,
    ],
  );
}

interface ProprietesActionAvenant {
  /* Même nom que dans les listes de documents ; aucun accès au DOM n'est en jeu. */
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: DocumentCarte;
  contexte: ContexteAvenant;
}

export function ActionAvenant({ document, contexte }: ProprietesActionAvenant) {
  const generation = useGeneration(contexte.hubspotDealId, {
    hubspotContactId: null,
    documentParentId: document.id,
    onContexte: contexte.onContexte,
  });

  const types = document.types_avenant_possibles;
  return (
    <Dropdown buttonText="+" buttonSize="xs" variant="secondary">
      {types.map((type) => {
        const idFenetre = `etic-docs-avenant-${document.id}-${type.id}`;
        return (
          <Dropdown.ButtonItem
            key={type.id}
            overlay={
              <FenetreGeneration
                generation={generation}
                idFenetre={idFenetre}
                titreFenetre={`${type.libelle} — ${document.nom_fichier}`}
                typesProposables={[]}
                typeImpose={type.id}
                portalId={contexte.portalId}
                nomsIntervenants={contexte.nomsIntervenants}
                onRafraichirContexte={contexte.onRafraichirContexte}
              />
            }
          >
            {types.length === 1
              ? 'Faire un avenant'
              : `Faire un avenant ${type.code}`}
          </Dropdown.ButtonItem>
        );
      })}
    </Dropdown>
  );
}
