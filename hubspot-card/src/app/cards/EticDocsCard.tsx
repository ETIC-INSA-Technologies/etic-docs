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

import { Flex, LoadingSpinner, hubspot } from '@hubspot/ui-extensions';

import { BandeauIncoherences } from './components/BandeauIncoherences.tsx';
import { AvisDocumentsTronques } from './components/AvisDocumentsTronques.tsx';
import { AlerteErreur, EtatErreurCarte } from './components/erreurs.tsx';
import { EnTeteCarte } from './components/EnTeteCarte.tsx';
import { EtatLiageRequis } from './components/EtatLiageRequis.tsx';
import { EtatSansEtude } from './components/EtatSansEtude.tsx';
import type { EmplacementCarte, ProprietesExtension } from './extension.ts';
import { useCarte } from './hooks/useCarte.ts';
import { SectionDocumentsEtude } from './sections/SectionDocumentsEtude.tsx';
import { SectionIntervenants } from './sections/SectionIntervenants.tsx';
import { SectionTresorerie } from './sections/SectionTresorerie.tsx';

/**
 * L'emplacement passé en paramètre de type n'a d'effet qu'à la compilation : il donne à `actions`
 * le contrat exact de la barre latérale (voir `extension.ts`).
 *
 * `actions` est transmis sans être consommé aujourd'hui : le liage passe par un lien vers un
 * onglet et non par `openIframeModal` (voir `EtatLiageRequis.tsx`). Le prop reste au contrat de
 * l'emplacement, que les actions de section du Lot 2 utiliseront.
 */
hubspot.extend<EmplacementCarte>(({ context, actions }) => (
  <CarteEticDocs context={context} actions={actions} />
));

function CarteEticDocs({ context }: ProprietesExtension) {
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
    erreur,
    resynchronisationEnCours,
    erreurResynchronisation,
    incoherences,
    ecrituresBloquees,
    creationEnCours,
    erreurCreation,
    correction,
    correctionEnCours,
    erreurCorrection,
    peutEcrire,
    peutAdministrer,
    liageRequis,
    urlLiage,
    recharger,
    lancerResynchronisation,
    lancerCreation,
    lancerCorrection,
    finaliserLiaison,
  } = useCarte(hubspotDealId);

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

  // HUB-06 — la transaction n'est associée à aucune étude ETIC Docs : état vide explicite,
  // avec la création de l'étude pour un gestionnaire (§5.1.1).
  if (!contexte?.etude) {
    return (
      <EtatSansEtude
        peutEcrire={peutEcrire}
        ecrituresBloquees={ecrituresBloquees}
        creationEnCours={creationEnCours}
        erreurCreation={erreurCreation}
        incoherences={incoherences}
        onCreer={lancerCreation}
        correction={peutEcrire ? correction : null}
        correctionEnCours={correctionEnCours}
        erreurCorrection={erreurCorrection}
        onCorriger={lancerCorrection}
      />
    );
  }

  // HUB-05 — lien servi par l'API, montré aux seuls comptes `manage` (AUTH-08).
  const lienAdmin = peutAdministrer ? (contexte.lien_admin ?? null) : null;

  return (
    <Flex direction="column" gap="medium">
      <EnTeteCarte
        etude={contexte.etude}
        fraicheur={contexte.json_etude?.fraicheur}
        lienAdmin={lienAdmin}
        // §5.1.1 — tant qu'une incohérence est ouverte, la carte reste consultable mais
        // n'offre plus d'écriture : la correction se fait dans HubSpot.
        peutEcrire={peutEcrire && !ecrituresBloquees}
        peutOuvrirAdmin={peutAdministrer}
        resynchronisationEnCours={resynchronisationEnCours}
        onResynchroniser={lancerResynchronisation}
      />

      {/*
       * §5.1.1, MET-15 — incohérences ouvertes entre l'étude et sa transaction. Quand HubSpot
       * est juste, le serveur propose de faire suivre l'étude. `peutEcrire` seul, sans
       * `ecrituresBloquees` : c'est précisément l'action qui les débloque.
       */}
      <BandeauIncoherences
        incoherences={incoherences}
        correction={peutEcrire ? correction : null}
        correctionEnCours={correctionEnCours}
        onCorriger={lancerCorrection}
      />
      {erreurCorrection ? <AlerteErreur erreur={erreurCorrection} /> : null}

      {/* L'échec d'une resynchronisation est signalé sans effacer ce qui est déjà affiché. */}
      {erreurResynchronisation ? (
        <AlerteErreur erreur={erreurResynchronisation} />
      ) : null}

      {documentsTronques ? (
        <AvisDocumentsTronques
          affiches={documentsTronques.affiches}
          total={documentsTronques.total}
          lienAdmin={lienAdmin}
        />
      ) : null}

      <SectionDocumentsEtude
        documents={documentsEtude}
        peutEcrire={peutEcrire && !ecrituresBloquees}
      />

      <SectionTresorerie
        documents={documentsTresorerie}
        peutEcrire={peutEcrire && !ecrituresBloquees}
      />

      <SectionIntervenants
        intervenants={intervenants}
        portalId={context.portal.id}
        peutEcrire={peutEcrire && !ecrituresBloquees}
      />
    </Flex>
  );
}
