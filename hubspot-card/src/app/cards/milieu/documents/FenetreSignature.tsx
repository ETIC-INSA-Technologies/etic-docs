/**
 * Fenêtres de confirmation des actions de signature électronique d'un document (SIG-04, SIG-08),
 * ouvertes depuis son menu « … » (`TableauDocuments.tsx::MenuDocument`) :
 *
 * - **Envoyer en signature** : les signataires que l'envoi retiendrait sont lus à l'ouverture
 *   (`useApercuSignature`) et affichés dans l'ordre de signature, nom et e-mail, ou ce qui manque
 *   pour chacun. « Envoyer » n'est proposé que si le serveur dit l'aperçu `envoyable`.
 * - **Annuler l'envoi** : la demande est abandonnée, le document revient en brouillon.
 * - **Relancer les signataires** : une notification part vers des personnes extérieures, d'où
 *   la confirmation elle aussi.
 *
 * Le refus d'une action (message rédigé par le serveur) reste affiché dans la fenêtre, qui ne se
 * referme qu'au succès. Comme la fenêtre de génération, chaque déclencheur porte la sienne, et
 * seule la fenêtre ouverte a un corps : le contenu d'un `overlay` est transmis même fermé.
 */

import {
  Alert,
  Button,
  Flex,
  LoadingButton,
  LoadingSpinner,
  Modal,
  ModalBody,
  ModalFooter,
  Text,
  useExtensionActions,
} from '@hubspot/ui-extensions';
import { useState } from 'react';

import type { ErreurApi } from '../../api/client.ts';
import type {
  ActionSignature,
  ApercuSignature,
  DocumentCarte,
} from '../../api/types.ts';
import { AlerteErreur } from '../../components/erreurs.tsx';
import { useEtude } from '../../contexte/ContexteEtude.tsx';
import type { EmplacementOnglet } from '../../extension.ts';
import { useApercuSignature } from '../../hooks/useApercuSignature.ts';

/** Libellé de l'entrée du menu « … », titre de la fenêtre et bouton de confirmation. */
export const LIBELLES_SIGNATURE: Record<
  ActionSignature,
  { entree: string; confirmation: string; explication: string }
> = {
  envoyer: {
    entree: 'Envoyer en signature',
    confirmation: 'Envoyer',
    explication:
      'Le PDF à jour est exporté puis envoyé aux signataires, qui signent chacun à son tour, dans cet ordre. Le document passe au statut « Envoyé ».',
  },
  relancer: {
    entree: 'Relancer les signataires',
    confirmation: 'Relancer',
    explication:
      'Une nouvelle notification est envoyée aux signataires qui n’ont pas encore signé, et la demande reste valable plus longtemps.',
  },
  annuler: {
    entree: 'Annuler l’envoi en signature',
    confirmation: 'Annuler l’envoi',
    explication:
      'La demande est abandonnée chez le prestataire et le document revient en brouillon. Les signatures déjà apposées sont perdues.',
  },
};

export const idFenetreSignature = (
  action: ActionSignature,
  documentId: number,
) => `etic-docs-signature-${action}-${documentId}`;

/**
 * Les signataires de l'aperçu, dans l'ordre de signature : nom et e-mail, ou, dans une alerte
 * rouge, le refus qui empêche l'envoi et la correction à faire.
 */
function SignatairesPrevus({ apercu }: { apercu: ApercuSignature }) {
  const signataires = [...apercu.signataires].sort((a, b) => a.ordre - b.ordre);
  return (
    <Flex direction="column" gap="small">
      {signataires.map((signataire) => {
        const titre = `${signataire.ordre}. ${signataire.role_libelle}`;
        return signataire.refus !== null ? (
          <Alert key={signataire.role} title={titre} variant="danger">
            {signataire.refus}
          </Alert>
        ) : (
          <Flex key={signataire.role} direction="column" gap="flush">
            <Text format={{ fontWeight: 'demibold' }}>{titre}</Text>
            <Text>
              {[signataire.nom, signataire.email]
                .filter((partie) => partie !== null && partie !== '')
                .join(' · ')}
            </Text>
          </Flex>
        );
      })}
    </Flex>
  );
}

interface ProprietesFenetreSignature {
  action: ActionSignature;
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: DocumentCarte;
}

/** La fenêtre de confirmation d'une action de signature, à passer en `overlay` de son entrée. */
export function FenetreSignature({
  action,
  document,
}: ProprietesFenetreSignature) {
  // Seul `closeOverlay` referme la fenêtre (cf. `FenetreGeneration`).
  const { closeOverlay } = useExtensionActions<EmplacementOnglet>();
  const { hubspotDealId, agirSignature } = useEtude();
  const apercu = useApercuSignature(hubspotDealId);
  const [ouverte, setOuverte] = useState(false);
  // L'action et son refus sont propres à cette fenêtre : rouverte, elle repart vierge.
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  const id = idFenetreSignature(action, document.id);
  const libelles = LIBELLES_SIGNATURE[action];
  // L'envoi attend l'aperçu, et ne part que s'il est envoyable ; les autres actions, d'emblée.
  const confirmable =
    action !== 'envoyer' || (apercu.apercu?.envoyable ?? false);

  const proprietes = {
    id,
    title: `${libelles.entree} — ${document.nom_fichier}`,
    width: 'md' as const,
    onOpen: () => {
      setOuverte(true);
      setErreur(null);
      if (action === 'envoyer') {
        apercu.lire(document.id);
      }
    },
    onClose: () => {
      setOuverte(false);
      apercu.oublier();
    },
  };

  if (!ouverte) {
    return (
      <Modal {...proprietes}>
        <ModalBody>
          <LoadingSpinner label="Ouverture…" size="extra-small" />
        </ModalBody>
      </Modal>
    );
  }

  return (
    <Modal {...proprietes}>
      <ModalBody>
        <Flex direction="column" gap="medium">
          <Text>{libelles.explication}</Text>

          {action === 'envoyer' && apercu.chargement ? (
            <LoadingSpinner
              label="Lecture des signataires…"
              size="extra-small"
              showLabel
            />
          ) : null}
          {action === 'envoyer' && apercu.apercu ? (
            <SignatairesPrevus apercu={apercu.apercu} />
          ) : null}
          {action === 'envoyer' &&
          apercu.apercu !== null &&
          !apercu.apercu.envoyable ? (
            <Text variant="microcopy">
              L’envoi n’est pas possible tant que ce qui est indiqué ci-dessus
              n’est pas corrigé.
            </Text>
          ) : null}
          {apercu.erreur ? (
            <Flex direction="column" gap="small">
              <AlerteErreur erreur={apercu.erreur} />
              <Flex direction="row">
                <LoadingButton
                  variant="secondary"
                  size="sm"
                  loading={apercu.chargement}
                  onClick={() => {
                    apercu.lire(document.id);
                  }}
                >
                  Réessayer
                </LoadingButton>
              </Flex>
            </Flex>
          ) : null}

          {erreur ? <AlerteErreur erreur={erreur} /> : null}
        </Flex>
      </ModalBody>
      <ModalFooter>
        {confirmable ? (
          <LoadingButton
            variant={action === 'annuler' ? 'destructive' : 'primary'}
            loading={enCours}
            onClick={async () => {
              setEnCours(true);
              setErreur(null);
              // Au succès, la fenêtre se referme avant que son entrée de menu ne disparaisse.
              const refus = await agirSignature(action, document.id, () => {
                closeOverlay(id);
              });
              setEnCours(false);
              if (refus !== null) {
                setErreur(refus);
              }
            }}
          >
            {libelles.confirmation}
          </LoadingButton>
        ) : null}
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
