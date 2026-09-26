/**
 * HUB-01 — « Documents d'étude » — et HUB-07, le **phasage technique** de l'étude.
 *
 * Liste les documents commerciaux (PC), contractuels (NDA, CE, CC, BC, AV) **et les autres
 * fichiers** référencés dans ETIC Docs pour l'étude, avec type, statut et lien d'ouverture Drive.
 * Deux familles en sont exclues, chacune ayant sa section : la trésorerie (HUB-02) et les
 * documents intervenants, affichés sous leur intervenant (HUB-03, MET-16).
 *
 * Sous cette liste vit le **parcours du phasage technique** (HUB-07, §5.6) : dépôt du PDF sur
 * la page dédiée (AUTH-09), suivi de l'analyse (PHA-03), manques et écarts (PHA-02, PHA-04),
 * issues de l'attente (PHA-05), aperçu et confirmation (PHA-06). Il est ici parce que le
 * phasage est un document d'étude — c'est d'ailleurs sous le type PT que le PDF déposé apparaît
 * dans la liste ci-dessus.
 */

import { LoadingButton } from '@hubspot/ui-extensions';

import { SectionCarte } from '../components/SectionCarte.tsx';
import { ListeDocuments } from '../components/ListeDocuments.tsx';
import { SuiviPhasage } from '../components/phasage/SuiviPhasage.tsx';
import type { DocumentCarte } from '../api/types.ts';
import type { EtatPhasageCarte } from '../hooks/usePhasage.ts';

interface ProprietesSectionDocumentsEtude {
  documents: DocumentCarte[];
  /**
   * AUTH-06 et §5.1.1 : le compte détient `eticdocs.write` et aucune incohérence n'est ouverte.
   * Masque les actions d'écriture de la section ; la consultation, elle, reste entière.
   */
  peutEcrire: boolean;
  /** État de l'analyse du phasage et ses actions (HUB-07). */
  phasage: EtatPhasageCarte;
  /** Identifiant du portail, pour les liens vers les fiches contact de l'aperçu (HUB-03). */
  portalId: number;
}

export function SectionDocumentsEtude({
  documents,
  peutEcrire,
  phasage,
  portalId,
}: ProprietesSectionDocumentsEtude) {
  /*
   * Emplacement d'actions de la section (§7.1).
   *
   * HUB-07 y place le dépôt du phasage : c'est l'entrée du parcours, et la seule action de la
   * section qui existe indépendamment d'une analyse en cours. Elle disparaît tant qu'une
   * analyse est ouverte (`depotPossible` faux) — la reprise se fait alors depuis le suivi
   * ci-dessous, qui abandonne l'analyse avant d'ouvrir un nouveau dépôt (PHA-05).
   *
   * TODO(Lot 2 — HUB-08, HUB-10, §7.3) : création de documents pré-remplis (GEN-03 à GEN-08,
   * dont la fenêtre de rétribution d'une PC) et export PDF (GEN-05).
   * TODO(Lot 3 — §7.4) : envoi en signature au contact de rôle « Signataire »
   * (`signataire_decideur`, INT-06, après synchronisation MET-10).
   */
  const actions =
    phasage.affichable &&
    peutEcrire &&
    phasage.depotPossible &&
    phasage.lienDepot === null ? (
      <LoadingButton
        variant="secondary"
        size="sm"
        loading={phasage.actionEnCours === 'lien'}
        disabled={phasage.actionEnCours !== null}
        onClick={phasage.ouvrirDepot}
      >
        {phasage.analyse ? 'Déposer un nouveau phasage' : 'Déposer le phasage'}
      </LoadingButton>
    ) : undefined;

  return (
    <SectionCarte titre="Documents d’étude" actions={actions}>
      {/* Les documents d'étude (CE, CC, BC…) sont des contrats destinés à la signature :
          l'illustration « signature électronique » du SDK est celle qui s'en rapproche le plus. */}
      <ListeDocuments
        documents={documents}
        imageVide="electronicSignature"
        messageVide="Aucun document d’étude référencé pour le moment. Les documents importés depuis l’admin ETIC Docs apparaîtront ici."
      />
      <SuiviPhasage
        phasage={phasage}
        ecritureOuverte={peutEcrire}
        portalId={portalId}
      />
    </SectionCarte>
  );
}
