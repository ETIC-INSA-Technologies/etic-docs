/**
 * Contexte React de l'étude affichée par la carte d'étude : ce que ses onglets, ses tableaux de
 * documents et sa génération lisent sans se le faire passer de main en main — drapeaux, types
 * générables, export PDF et son échec par onglet, actions de signature, lien de l'admin.
 *
 * Fourni par `milieu/EtudeMilieu.tsx` autour de l'état nominal (étude connue), une fois les hooks
 * de la carte montés ; un composant le lit par `useEtude()`. Modèle : `contexts/` de
 * `legacy-card-converter` (HubSpot/ui-extensions-examples). Les fenêtres d'action de
 * `components/` restent nourries par props.
 */

import { createContext, useContext, type ReactNode } from 'react';

import type { ErreurApi } from '../api/client.ts';
import type {
  ActionSignature,
  ContexteCarte,
  TypeGenerable,
} from '../api/types.ts';
import type { DrapeauxEcriture } from '../drapeaux.ts';
import type { AuSucces } from '../hooks/useEcrituresCarte.ts';

export type Onglet =
  'documents' | 'intervenants' | 'contenu' | 'phasage' | 'tresorerie';

export interface ValeurEtude extends Omit<
  DrapeauxEcriture,
  'peutEcrire' | 'verificationEnCours'
> {
  /** Transaction affichée : la génération et l'export ne connaissent que HubSpot. */
  hubspotDealId: string;
  /** Identifiant du portail, pour les liens vers les fiches contact (HUB-03). */
  portalId: number;
  /**
   * HUB-08, HUB-09, MET-20 — types générables de la cible d'un déclencheur (`CIBLE_…`) ; aucun
   * tant que la génération est fermée (`generationOuverte`).
   */
  typesPour: (cible: string) => TypeGenerable[];
  /** Noms des intervenants lus dans HubSpot, par identifiant de contact (HUB-03). */
  nomsIntervenants: ReadonlyMap<string, string>;
  /** Applique le contexte rendu par une génération : la nouvelle entrée apparaît aussitôt. */
  appliquerContexte: (contexte: ContexteCarte) => void;
  /** Relit le contexte sans masquer la carte, après un refus pour incohérence (MET-10). */
  rafraichirContexte: () => void;
  /** HUB-10 — exporte un document généré en PDF (GEN-05) depuis l'onglet affiché. */
  exporterPdf: (documentId: number) => void;
  /** Identifiant du document dont l'export tourne, pour n'animer que son bouton. */
  exportPdfEnCours: number | null;
  /** Échec du dernier export, et l'onglet d'où il est parti : il s'y affiche. */
  erreurExport: { onglet: Onglet; erreur: ErreurApi } | null;
  /**
   * SIG-04, SIG-08 — envoie, annule ou relance la signature d'un document, depuis sa fenêtre
   * de confirmation ; `null` au succès, l'erreur sinon, qu'elle affiche.
   *
   * Au succès, `auSucces` referme la fenêtre et n'applique le nouveau contexte qu'une fois
   * celle-ci fermée : l'état du document change l'entrée du menu qui porte la fenêtre
   * (« Envoyer » devient « Relancer », « Annuler »), et une `Modal` démontée encore ouverte
   * laisse le voile de l'hôte sur toute la fiche.
   */
  agirSignature: (
    action: ActionSignature,
    documentId: number,
    auSucces: AuSucces,
  ) => Promise<ErreurApi | null>;
  /**
   * HUB-13 — supprime un document non signé depuis sa fenêtre de confirmation ; même contrat
   * que `agirSignature` : la ligne ne disparaît qu'une fois la fenêtre fermée.
   */
  supprimerDocument: (
    documentId: number,
    auSucces: AuSucces,
  ) => Promise<ErreurApi | null>;
  /** MET-20 — rattache les documents d'un orphelin à un livrable, tout ou rien ; `null` au succès. */
  rattacherLivrable: (
    documentIds: readonly number[],
    livrableId: string,
  ) => Promise<ErreurApi | null>;
  /** HUB-05 — lien de l'étude dans l'admin, servi aux seuls comptes `manage` ; `null` sinon. */
  lienAdmin: string | null;
}

const ContexteEtude = createContext<ValeurEtude | null>(null);

interface ProprietesFournisseurEtude {
  /** Mémoïsée par l'appelant : chaque nouvelle valeur refait le rendu de tous ses lecteurs. */
  valeur: ValeurEtude;
  children: ReactNode;
}

export function FournisseurEtude({
  valeur,
  children,
}: ProprietesFournisseurEtude) {
  return (
    <ContexteEtude.Provider value={valeur}>{children}</ContexteEtude.Provider>
  );
}

/** L'étude affichée ; lève hors d'un `FournisseurEtude`, faute de transaction à désigner. */
export function useEtude(): ValeurEtude {
  const valeur = useContext(ContexteEtude);
  if (valeur === null) {
    throw new Error('useEtude() appelé hors d’un <FournisseurEtude>.');
  }
  return valeur;
}
