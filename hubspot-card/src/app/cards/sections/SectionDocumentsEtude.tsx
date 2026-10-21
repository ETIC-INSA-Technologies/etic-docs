/**
 * HUB-01 — « Documents d'étude » —, HUB-07 le **phasage technique** de l'étude, HUB-08 la
 * **création** d'un document pré-rempli et HUB-10 l'**export PDF** de chaque document généré.
 *
 * Liste les documents commerciaux (PC), contractuels (NDA, CE, CC, BC, AV) **et les autres
 * fichiers** référencés dans ETIC Docs pour l'étude, avec type, statut et lien d'ouverture Drive.
 * Un avenant (AV) s'y range sous son document d'origine, et ne se crée que depuis celui-ci, une
 * fois signé (§15.14) : le menu « Créer un document » ne le propose pas.
 * Deux familles en sont exclues, chacune ayant sa section : la trésorerie (HUB-02) et les
 * documents intervenants, affichés sous leur intervenant (HUB-03, MET-16).
 *
 * Sous cette liste vit le **parcours du phasage technique** (HUB-07, §5.6) : dépôt du PDF sur
 * la page dédiée (AUTH-09), suivi de l'analyse (PHA-03), manques et écarts (PHA-02, PHA-04),
 * issues de l'attente (PHA-05), aperçu et confirmation (PHA-06). Le phasage n'est pas un
 * document d'étude (§15.11) — il n'apparaît pas dans la liste ci-dessus — mais il complète
 * l'étude, d'où sa place ici. La barre latérale en garde l'état, le lien vers le PDF déposé et
 * l'accès ; le détail s'ouvre dans un panneau (`components/phasage/AccesPhasage.tsx`).
 */

import { LoadingButton } from '@hubspot/ui-extensions';

import { SectionCarte } from '../components/SectionCarte.tsx';
import { ListeDocuments } from '../components/ListeDocuments.tsx';
import { ActionFrais } from '../components/frais/ActionFrais.tsx';
import { useContexteAvenant } from '../components/generation/ActionAvenant.tsx';
import { ActionGeneration } from '../components/generation/ActionGeneration.tsx';
import { AccesPhasage } from '../components/phasage/AccesPhasage.tsx';
import {
  CIBLE_ETUDE,
  type ContexteCarte,
  type DocumentCarte,
  type TypeGenerable,
} from '../api/types.ts';
import type { EtatPhasageCarte } from '../hooks/usePhasage.ts';

interface ProprietesSectionDocumentsEtude {
  documents: DocumentCarte[];
  /**
   * AUTH-06 et §5.1.1 : le compte détient `eticdocs.write` et aucune incohérence n'est ouverte.
   * Masque les actions d'écriture de la section ; la consultation, elle, reste entière.
   */
  peutEcrire: boolean;
  /**
   * Les fenêtres de génération s'ouvrent (`useCarte.generationOuverte`) : un phasage incohérent
   * les laisse ouvertes, puisque leur correction le répare (MET-10, GEN-17).
   */
  generationOuverte: boolean;
  /**
   * Les actions de phasage sont proposées (`useCarte.phasageOuvert`) : un phasage incohérent
   * les laisse ouvertes, c'est en le reprenant qu'on le corrige (MET-10).
   */
  phasageOuvert: boolean;
  /** État de l'analyse du phasage et ses actions (HUB-07). */
  phasage: EtatPhasageCarte;
  /** Identifiant du portail, pour les liens vers les fiches contact de l'aperçu (HUB-03). */
  portalId: number;
  /** Transaction affichée : la génération et l'export ne connaissent que HubSpot (HUB-08, HUB-10). */
  hubspotDealId: string;
  /** Types générables servis avec le contexte ; la section n'en propose que les siens (HUB-08). */
  typesGenerables: TypeGenerable[];
  /** Applique le contexte rendu par une génération : la nouvelle entrée apparaît ici même. */
  onContexte: (contexte: ContexteCarte) => void;
  /** Relit le contexte après un refus pour incohérence (MET-10). */
  onRafraichirContexte: () => void;
  /** Noms des intervenants lus dans HubSpot, pour l'aperçu du phasage (HUB-03). */
  nomsIntervenants: ReadonlyMap<string, string>;
  /** HUB-10 — export PDF d'un document généré (GEN-05). */
  onExporterPdf: (documentId: number) => void;
  exportPdfEnCours: number | null;
}

export function SectionDocumentsEtude({
  documents,
  peutEcrire,
  generationOuverte,
  phasageOuvert,
  phasage,
  portalId,
  hubspotDealId,
  typesGenerables,
  onContexte,
  onRafraichirContexte,
  nomsIntervenants,
  onExporterPdf,
  exportPdfEnCours,
}: ProprietesSectionDocumentsEtude) {
  /*
   * Emplacement d'actions de la section (§7.1).
   *
   * HUB-07 y place le dépôt du phasage : c'est l'entrée du parcours, et la seule action de la
   * section qui existe indépendamment d'une analyse en cours. Elle disparaît tant qu'une
   * analyse est ouverte (`depotPossible` faux) — la reprise se fait alors depuis le panneau de
   * phasage, qui abandonne l'analyse avant d'ouvrir un nouveau dépôt (PHA-05).
   *
   * Le bouton qui ouvre ce panneau n'est pas ici mais dans le corps de la section, accolé à
   * l'état de l'analyse qu'il détaille (`components/phasage/AccesPhasage.tsx`).
   *
   * HUB-08 y place la création d'un document d'étude : elle ne dépend d'aucun état de la section,
   * et la fenêtre qu'elle ouvre porte tout le parcours (aperçu, confirmation).
   *
   * TODO(Lot 3 — §7.4) : envoi en signature au contact de rôle « Signataire »
   * (`signataire_decideur`, INT-06, après synchronisation MET-10).
   */
  const avenant = useContexteAvenant(generationOuverte, {
    hubspotDealId,
    onContexte,
    onRafraichirContexte,
  });

  const depotPhasage =
    phasage.affichable && phasageOuvert && phasage.depotPossible ? (
      <LoadingButton
        variant="secondary"
        size="sm"
        loading={phasage.actionEnCours === 'lien'}
        disabled={phasage.actionEnCours !== null}
        onClick={phasage.ouvrirDepot}
      >
        {phasage.analyse ? 'Déposer un nouveau phasage' : 'Déposer le phasage'}
      </LoadingButton>
    ) : null;

  /*
   * HUB-08 — la section propose les types dont la cible est l'étude seule : un document
   * intervenant se crée sur la ligne de son intervenant (HUB-09), un document de livrable avec
   * les livrables (MET-20). Les factures ne sont jamais servies : le serveur ne les génère pas.
   */
  const typesProposables = typesGenerables.filter(
    (type) => type.cible === CIBLE_ETUDE,
  );

  // Aucun type proposable : aucune action, et surtout pas une rangée de boutons vide sous le titre
  // (`ActionGeneration` ne rendrait rien).
  const creation =
    generationOuverte && typesProposables.length > 0 ? (
      <ActionGeneration
        hubspotDealId={hubspotDealId}
        hubspotContactId={null}
        typesProposables={typesProposables}
        idFenetre="etic-docs-generation-etude"
        titreFenetre="Créer un document d’étude"
        libelleBouton="Créer un document"
        nomsIntervenants={nomsIntervenants}
        onContexte={onContexte}
        onRafraichirContexte={onRafraichirContexte}
      />
    ) : null;

  // §5.4.4 — frais de gestion et éco-participation, que les documents d'étude impriment.
  const frais = peutEcrire ? (
    <ActionFrais
      hubspotDealId={hubspotDealId}
      onRafraichirContexte={onRafraichirContexte}
    />
  ) : null;

  // `SectionCarte` range déjà les actions dans un `ButtonRow` : le fragment n'est rendu que
  // lorsqu'au moins une action existe, pour ne pas laisser une rangée vide sous le titre.
  const actions =
    depotPhasage || creation || frais ? (
      <>
        {creation}
        {depotPhasage}
        {frais}
      </>
    ) : undefined;

  return (
    <SectionCarte titre="Documents d’étude" actions={actions}>
      {/* Les documents d'étude (CE, CC, BC…) sont des contrats destinés à la signature :
          l'illustration « signature électronique » du SDK est celle qui s'en rapproche le plus. */}
      <ListeDocuments
        documents={documents}
        imageVide="electronicSignature"
        messageVide="Aucun document d’étude pour le moment."
        onExporterPdf={peutEcrire ? onExporterPdf : undefined}
        exportPdfEnCours={exportPdfEnCours}
        avenant={avenant}
      />
      <AccesPhasage
        phasage={phasage}
        ecritureOuverte={phasageOuvert}
        portalId={portalId}
        nomsIntervenants={nomsIntervenants}
      />
    </SectionCarte>
  );
}
