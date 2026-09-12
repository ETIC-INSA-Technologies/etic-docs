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

import {
  Flex,
  LoadingSpinner,
  EmptyState,
  Text,
  hubspot,
} from '@hubspot/ui-extensions';

import { ErreurApi } from './api/client.ts';
import { CODE_STUDY_NUMBER_MISMATCH } from './api/types.ts';
import { AlerteErreur, EtatErreurCarte } from './components/erreurs.tsx';
import { EnTeteCarte } from './components/EnTeteCarte.tsx';
import { EtatLiageRequis } from './components/EtatLiageRequis.tsx';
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
    intervenants,
    erreur,
    resynchronisationEnCours,
    erreurResynchronisation,
    peutEcrire,
    liageRequis,
    urlLiage,
    recharger,
    lancerResynchronisation,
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

  // HUB-06 — la transaction n'est associée à aucune étude ETIC Docs.
  // État vide explicite : un message, pas une erreur, et aucun appel en échec visible.
  if (!contexte?.etude) {
    return (
      <EmptyState
        title="Aucune étude ETIC Docs"
        layout="vertical"
        imageName="deals"
      >
        <Text>
          Cette transaction n’est rattachée à aucune étude dans ETIC Docs. Les
          documents et les intervenants s’afficheront ici une fois l’étude
          créée.
        </Text>
      </EmptyState>
    );
  }

  const ecart = contexte.ecart_numero;

  return (
    <Flex direction="column" gap="medium">
      <EnTeteCarte
        etude={contexte.etude}
        fraicheur={contexte.json_etude?.fraicheur}
        peutEcrire={peutEcrire}
        resynchronisationEnCours={resynchronisationEnCours}
        onResynchroniser={lancerResynchronisation}
      />

      {/*
       * MET-15 — écart entre le numéro dérivé du nom de la transaction et le numéro enregistré.
       * Signalé explicitement, sans renumérotation : la carte informe, elle ne corrige pas.
       * Le libellé est défini une seule fois, dans `components/erreurs.tsx`.
       */}
      {ecart ? (
        <AlerteErreur
          erreur={
            new ErreurApi(409, CODE_STUDY_NUMBER_MISMATCH, '', {
              numero_en_base: ecart.numero_en_base ?? null,
              numero_derive: ecart.numero_derive ?? null,
            })
          }
        />
      ) : null}

      {/* L'échec d'une resynchronisation est signalé sans effacer ce qui est déjà affiché. */}
      {erreurResynchronisation ? (
        <AlerteErreur erreur={erreurResynchronisation} />
      ) : null}

      <SectionDocumentsEtude
        documents={documentsEtude}
        peutEcrire={peutEcrire}
      />

      <SectionTresorerie
        documents={documentsTresorerie}
        peutEcrire={peutEcrire}
      />

      <SectionIntervenants
        intervenants={intervenants}
        portalId={context.portal.id}
        peutEcrire={peutEcrire}
      />
    </Flex>
  );
}
