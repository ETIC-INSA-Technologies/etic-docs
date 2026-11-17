/**
 * Fenêtre de confirmation de la suppression d'un document non signé (HUB-13, DATA-04), ouverte
 * depuis son menu « … » (`TableauDocuments.tsx::MenuDocument`).
 *
 * Même conduite que les fenêtres de signature (`FenetreSignature.tsx`) : le refus du serveur reste
 * affiché dans la fenêtre, qui ne se referme qu'au succès — avant que son entrée ne disparaisse.
 */

import {
  Button,
  Flex,
  LoadingButton,
  Modal,
  ModalBody,
  ModalFooter,
  Text,
  useExtensionActions,
} from '@hubspot/ui-extensions';
import { useState } from 'react';

import type { ErreurApi } from '../../api/client.ts';
import {
  RAISON_NUMERO_EN_CIRCULATION,
  type DocumentCarte,
} from '../../api/types.ts';
import { AlerteErreur } from '../../components/erreurs.tsx';
import { useEtude } from '../../contexte/ContexteEtude.tsx';
import type { EmplacementOnglet } from '../../extension.ts';
import { LienAdmin } from '../Communs.tsx';

export const idFenetreSuppression = (documentId: number) =>
  `etic-docs-suppression-${documentId}`;

interface ProprietesFenetreSuppression {
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: DocumentCarte;
}

/** La fenêtre de confirmation de la suppression, à passer en `overlay` de son entrée. */
export function FenetreSuppression({ document }: ProprietesFenetreSuppression) {
  const { closeOverlay } = useExtensionActions<EmplacementOnglet>();
  const { supprimerDocument } = useEtude();
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  const id = idFenetreSuppression(document.id);

  return (
    <Modal
      id={id}
      title={`Supprimer — ${document.nom_fichier}`}
      width="md"
      onOpen={() => {
        setErreur(null);
      }}
    >
      <ModalBody>
        <Flex direction="column" gap="medium">
          <Text>
            Le document quitte ETIC Docs ; son fichier et son PDF partent à la
            corbeille du Drive, d’où ils restent récupérables 30 jours.
          </Text>
          {erreur ? <AlerteErreur erreur={erreur} /> : null}
          {/* Le refus renvoie à l'admin : son lien, pour qui peut y supprimer. */}
          {erreur?.details?.raison === RAISON_NUMERO_EN_CIRCULATION ? (
            <LienAdmin />
          ) : null}
        </Flex>
      </ModalBody>
      <ModalFooter>
        <LoadingButton
          variant="destructive"
          loading={enCours}
          onClick={async () => {
            setEnCours(true);
            setErreur(null);
            // Au succès, la fenêtre se referme avant que sa ligne ne disparaisse.
            const refus = await supprimerDocument(document.id, () => {
              closeOverlay(id);
            });
            setEnCours(false);
            if (refus !== null) {
              setErreur(refus);
            }
          }}
        >
          Supprimer
        </LoadingButton>
        <Button
          variant="secondary"
          disabled={enCours}
          onClick={() => {
            closeOverlay(id);
          }}
        >
          Fermer
        </Button>
      </ModalFooter>
    </Modal>
  );
}
