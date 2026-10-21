/**
 * Carte ETIC Docs — fiche Transaction HubSpot (cahier des charges §7).
 *
 * Point d'entrée déclaré dans `etic-docs-card-hsmeta.json`.
 *
 * ## Ce que fait cette carte
 * Trois sections (§7.1) : « Documents d'étude » (HUB-01), « Gestion trésorerie » (HUB-02),
 * « Gestion intervenants » (HUB-03) ; deux actions globales : « Rafraîchir la synchro »
 * (HUB-04) et « Ouvrir l'admin » (HUB-05).
 *
 * Le Lot 2 ajoute, dans les emplacements d'actions des sections : le phasage technique du dépôt à
 * l'application (HUB-07), la création d'un document d'étude (HUB-08) ou intervenant (HUB-09) et
 * l'export PDF d'un document généré (HUB-10). Toutes sont des écritures : masquées à un
 * `eticdocs.read` et retirées tant qu'une incohérence est ouverte (§7.1, §5.1.1).
 *
 * ## Contraintes structurantes respectées ici
 * - **CHA-02** : uniquement des composants du SDK `@hubspot/ui-extensions`. Aucun CSS, aucune
 *   balise HTML, aucun composant hors SDK. La charte (§12) s'applique dans les limites du SDK :
 *   le SDK impose ses couleurs et sa typographie, l'accent orange `#FF7A59` de CHA-01 ne
 *   s'applique donc pas ici et n'est écrit nulle part dans ce dossier.
 * - **AUTH-03** : tout appel réseau passe par `hubspot.fetch()` (voir `api/client.ts`), qui est
 *   le seul module autorisé à sortir de la carte.
 * - **NFR-06** : chaque état — chargement, vide, dégradé, erreur — a un rendu explicite. Il
 *   n'existe aucun chemin menant à un écran vide ou à une erreur brute.
 */

import {
  Alert,
  Flex,
  LoadingSpinner,
  Text,
  hubspot,
} from '@hubspot/ui-extensions';
import { useCallback } from 'react';

import { AvisDocumentsTronques } from './components/AvisDocumentsTronques.tsx';
import { BandeauIncoherences } from './components/BandeauIncoherences.tsx';
import { AlerteErreur, EtatErreurCarte } from './components/erreurs.tsx';
import { EnTeteCarte } from './components/EnTeteCarte.tsx';
import { EtatLiageRequis } from './components/EtatLiageRequis.tsx';
import { EtatSansEtude } from './components/EtatSansEtude.tsx';
import { ID_PANNEAU_PHASAGE } from './components/phasage/AccesPhasage.tsx';
import type { EmplacementCarte, ProprietesExtension } from './extension.ts';
import { useCarte } from './hooks/useCarte.ts';
import { usePhasage } from './hooks/usePhasage.ts';
import { SectionDocumentsEtude } from './sections/SectionDocumentsEtude.tsx';
import { SectionIntervenants } from './sections/SectionIntervenants.tsx';
import { SectionLivrables } from './sections/SectionLivrables.tsx';
import { SectionTresorerie } from './sections/SectionTresorerie.tsx';

/**
 * L'emplacement passé en paramètre de type n'a d'effet qu'à la compilation : il donne à `actions`
 * le contrat exact de la barre latérale (voir `extension.ts`).
 *
 * `actions` sert à ouvrir la page de dépôt du phasage dans une fenêtre HubSpot
 * (`openIframeModal`, AUTH-09). Le liage, lui, passe par un onglet : le SSO n'est pas
 * embarquable (voir `EtatLiageRequis.tsx`).
 */
hubspot.extend<EmplacementCarte>(({ context, actions }) => (
  <CarteEticDocs context={context} actions={actions} />
));

/** Exportée pour les tests (`EticDocsCard.test.tsx`) ; HubSpot ne monte que `hubspot.extend`. */
export function CarteEticDocs({ context, actions }: ProprietesExtension) {
  // La transaction affichée. `objectTypes` du fichier de configuration garantit que la carte
  // n'est montée que sur une fiche Transaction.
  const hubspotDealId = String(context.crm.objectId);

  const {
    statut,
    contexte,
    documentsEtude,
    documentsTresorerie,
    documentsTronques,
    intervenants,
    nomsIntervenants,
    typesGenerables,
    erreur,
    resynchronisationEnCours,
    erreurResynchronisation,
    erreurRafraichissement,
    incoherences,
    creationEnCours,
    erreurCreation,
    correction,
    correctionEnCours,
    erreurCorrection,
    exportPdfEnCours,
    erreurExportPdf,
    peutEcrire,
    ecritureOuverte,
    generationOuverte,
    phasageOuvert,
    liageRequis,
    urlLiage,
    recharger,
    rafraichirContexte,
    appliquerContexte,
    lancerResynchronisation,
    lancerExportPdf,
    lancerCreation,
    lancerCorrection,
    finaliserLiaison,
  } = useCarte(hubspotDealId);

  /*
   * AUTH-09 — la page de dépôt s'ouvre dans une fenêtre HubSpot : elle n'a pas de session, son
   * jeton à usage unique lui suffit, et l'admin l'autorise sous `app.hubspot.com`
   * (`frontend/nginx.conf`). Le panneau du phasage est refermé d'abord — « reprendre de zéro »
   * s'y déclenche — plutôt que d'empiler deux fenêtres modales. Sa fermeture rend la main à la
   * carte, qui relit l'état de l'analyse.
   */
  const ouvrirPageDepot = useCallback(
    (url: string, auRetour: () => void) => {
      actions.closeOverlay(ID_PANNEAU_PHASAGE);
      actions.openIframeModal(
        {
          uri: url,
          title: 'Déposer le phasage technique',
          width: 720,
          height: 640,
        },
        auRetour,
      );
    },
    [actions],
  );

  /*
   * HUB-07 — l'analyse du phasage a son propre appel, et c'est voulu : la carte ne doit jamais
   * attendre après elle (NFR-10). Il n'est lancé qu'une fois l'étude connue — sans étude, la
   * route répondrait 404, et l'écran de liage (AUTH-05) ne montre rien d'autre que lui-même.
   */
  const phasage = usePhasage(hubspotDealId, {
    actif: statut === 'pret' && Boolean(contexte?.etude),
    // L'application d'une analyse réécrit le JSON d'étude : les JEH par intervenant de la
    // section « Gestion intervenants » (HUB-03) viennent d'en changer. Un refus pour
    // incohérence fait aussi relire le contexte, pour afficher le bandeau.
    rafraichirContexte,
    ouvrirPageDepot,
  });

  if (statut === 'chargement') {
    return <LoadingSpinner label="Chargement des documents ETIC Docs…" />;
  }

  // AUTH-05 — aucun compte ETIC Members associé : proposer le liage.
  // Traité avant les autres erreurs : ce n'est pas une panne, c'est une action à faire.
  if (liageRequis) {
    return (
      <EtatLiageRequis urlLiage={urlLiage} onRetourLiage={finaliserLiaison} />
    );
  }

  if (statut === 'erreur' && erreur) {
    return <EtatErreurCarte erreur={erreur} onReessayer={recharger} />;
  }

  // §5.1.1, MET-15 — bloc commun aux deux états : incohérences ouvertes, correction proposée
  // (servie aux seuls comptes `write`, et offerte même quand les écritures sont bloquées : c'est
  // précisément l'action qui les débloque) et son échec.
  const blocIncoherences = (
    <BandeauIncoherences
      incoherences={incoherences}
      correction={correction}
      correctionEnCours={correctionEnCours}
      erreurCorrection={erreurCorrection}
      onCorriger={lancerCorrection}
    />
  );

  // Relecture du contexte qui échoue après une écriture (ou un refus de création) : signalée
  // sans rien effacer, dans les deux états.
  const alerteRafraichissement = erreurRafraichissement ? (
    <AlerteErreur erreur={erreurRafraichissement} />
  ) : null;

  // HUB-06 — la transaction n'est associée à aucune étude ETIC Docs : état vide explicite,
  // avec la création de l'étude pour un gestionnaire (§5.1.1).
  if (!contexte?.etude) {
    return (
      <EtatSansEtude
        peutEcrire={peutEcrire}
        ecritureOuverte={ecritureOuverte}
        correctionProposee={correction !== null}
        creationEnCours={creationEnCours}
        erreurCreation={erreurCreation}
        onCreer={lancerCreation}
      >
        {blocIncoherences}
        {alerteRafraichissement}
      </EtatSansEtude>
    );
  }

  // HUB-05 — lien servi par l'API aux seuls comptes `manage` (AUTH-08), `null` pour les autres.
  const lienAdmin = contexte.lien_admin;

  return (
    <Flex direction="column" gap="medium">
      <EnTeteCarte
        etude={contexte.etude}
        fraicheur={contexte.fraicheur}
        lienAdmin={lienAdmin}
        // §5.1.1 — tant qu'une incohérence est ouverte, la carte reste consultable mais
        // n'offre plus d'écriture : la correction se fait dans HubSpot.
        peutEcrire={ecritureOuverte}
        resynchronisationEnCours={resynchronisationEnCours}
        onResynchroniser={lancerResynchronisation}
      />

      {blocIncoherences}

      {/* L'échec d'une resynchronisation est signalé sans effacer ce qui est déjà affiché. */}
      {erreurResynchronisation ? (
        <AlerteErreur erreur={erreurResynchronisation} />
      ) : null}

      {alerteRafraichissement}

      {/* GEN-12 — la génération a abouti, mais une diapositive est à reprendre à la main. */}
      {contexte.avertissements.length > 0 ? (
        <Alert title="Document généré, à reprendre" variant="warning">
          {contexte.avertissements.map((avertissement) => (
            <Text key={avertissement.message}>{avertissement.message}</Text>
          ))}
        </Alert>
      ) : null}

      {/* HUB-10 — même règle pour un export PDF refusé : les listes restent à l'écran. */}
      {erreurExportPdf ? <AlerteErreur erreur={erreurExportPdf} /> : null}

      {documentsTronques ? (
        <AvisDocumentsTronques
          affiches={documentsTronques.affiches}
          total={documentsTronques.total}
          lienAdmin={lienAdmin}
        />
      ) : null}

      {/* Les fenêtres de génération et le phasage suivent leur propre drapeau : un phasage
          incohérent ferme les autres écritures, pas eux — ils le réparent (MET-10, GEN-17). */}
      <SectionDocumentsEtude
        documents={documentsEtude}
        peutEcrire={ecritureOuverte}
        generationOuverte={generationOuverte}
        phasageOuvert={phasageOuvert}
        phasage={phasage}
        portalId={context.portal.id}
        hubspotDealId={hubspotDealId}
        typesGenerables={typesGenerables}
        onContexte={appliquerContexte}
        onRafraichirContexte={rafraichirContexte}
        nomsIntervenants={nomsIntervenants}
        onExporterPdf={lancerExportPdf}
        exportPdfEnCours={exportPdfEnCours}
      />

      <SectionTresorerie
        documents={documentsTresorerie}
        peutEcrire={ecritureOuverte}
      />

      <SectionIntervenants
        intervenants={intervenants}
        portalId={context.portal.id}
        peutEcrire={ecritureOuverte}
        generationOuverte={generationOuverte}
        hubspotDealId={hubspotDealId}
        typesGenerables={typesGenerables}
        onContexte={appliquerContexte}
        onRafraichirContexte={rafraichirContexte}
        nomsIntervenants={nomsIntervenants}
        onExporterPdf={lancerExportPdf}
        exportPdfEnCours={exportPdfEnCours}
      />

      <SectionLivrables
        livrables={contexte.livrables}
        peutEcrire={ecritureOuverte}
        generationOuverte={generationOuverte}
        hubspotDealId={hubspotDealId}
        typesGenerables={typesGenerables}
        onContexte={appliquerContexte}
        onRafraichirContexte={rafraichirContexte}
        nomsIntervenants={nomsIntervenants}
        onExporterPdf={lancerExportPdf}
        exportPdfEnCours={exportPdfEnCours}
      />
    </Flex>
  );
}
