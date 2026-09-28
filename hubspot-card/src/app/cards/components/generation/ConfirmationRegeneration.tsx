/**
 * Régénération d'un document déjà présent (GEN-06), telle que l'aperçu l'annonce **avant** la
 * génération.
 *
 * Deux issues, servies par le serveur :
 *
 * - `remplacement` — le document existant est un brouillon généré : le nouveau fichier prend sa
 *   place et l'ancien part à la corbeille du Drive, récupérable. Rien à confirmer, mais il faut le
 *   dire : c'est un fichier qui bouge ;
 * - `confirmation` — le document est envoyé ou signé : il est **conservé**, et un second document
 *   ne sera créé qu'après un accord explicite.
 *
 * **L'ordre compte** : la suggestion d'avenant vient d'abord, la porte de sortie ensuite. Le
 * cahier veut que la confirmation *suggère* l'avenant (AV pour une CE ou un BC, ARM pour un RM) ;
 * c'est un conseil, pas un obstacle — d'où le bouton qui bascule la fenêtre sur le type d'avenant,
 * puis, en dessous, la case qui assume la régénération.
 *
 * Le message est rédigé par le serveur : la carte n'en écrit pas un second.
 */

import {
  Alert,
  Button,
  Checkbox,
  Flex,
  Link,
  StatusTag,
  Text,
} from '@hubspot/ui-extensions';

import type { Regeneration, TypeGenerable } from '../../api/types.ts';
import { varianteStatut } from '../../format.ts';

interface ProprietesConfirmationRegeneration {
  regeneration: Regeneration;
  /** Types que cette section peut générer : l'avenant n'est suggéré que s'il en fait partie. */
  typesProposables: TypeGenerable[];
  /** Vrai quand l'utilisateur a accepté de régénérer malgré la suggestion d'avenant. */
  accepte: boolean;
  /** Bascule la fenêtre sur le type d'avenant suggéré, aperçu compris. */
  onChoisirType: (typeDocumentId: number) => void;
  onAccepter: (accepte: boolean) => void;
  /** Vrai pendant une écriture : ni la bascule ni la case ne doivent partir en double. */
  occupe: boolean;
}

export function ConfirmationRegeneration({
  regeneration,
  typesProposables,
  accepte,
  onChoisirType,
  onAccepter,
  occupe,
}: ProprietesConfirmationRegeneration) {
  // Lu tel qu'il est servi (`regeneration.document`) : le document déjà présent, celui que la
  // génération remplacerait ou doublerait.
  const existant = regeneration.document;
  // L'avenant n'est suggéré que si cette section peut le générer : un type inactif ou sans
  // template n'est pas proposable, et un bouton menant à un refus ne vaut pas mieux que rien.
  const codeAvenant = regeneration.avenant_code ?? null;
  const avenant =
    codeAvenant === null
      ? undefined
      : typesProposables.find((type) => type.code === codeAvenant);

  return (
    <Alert
      title={
        regeneration.issue === 'remplacement'
          ? 'Un brouillon sera remplacé'
          : 'Un document existe déjà'
      }
      variant={regeneration.issue === 'remplacement' ? 'info' : 'warning'}
    >
      <Flex direction="column" gap="extra-small">
        <Text>{regeneration.message}</Text>

        <Flex direction="row" gap="small" align="center" wrap="wrap">
          <Link href={{ url: existant.lien_drive, external: true }}>
            {existant.nom_fichier}
          </Link>
          <StatusTag variant={varianteStatut(existant.statut)} hollow>
            {existant.statut_libelle}
          </StatusTag>
        </Flex>

        {regeneration.confirmation_requise ? (
          <Flex direction="column" gap="extra-small">
            {avenant ? (
              <Flex direction="column" gap="flush">
                <Button
                  variant="primary"
                  size="sm"
                  disabled={occupe}
                  onClick={() => {
                    onChoisirType(avenant.id);
                  }}
                >
                  Créer plutôt un {avenant.libelle} ({avenant.code})
                </Button>
                <Text variant="microcopy">
                  L’avenant s’ajoute au document existant sans le remplacer.
                </Text>
              </Flex>
            ) : null}
            <Checkbox
              name="confirmation-regeneration"
              checked={accepte}
              onChange={onAccepter}
              readOnly={occupe}
            >
              Régénérer quand même : le document existant est conservé, un
              nouveau document est créé.
            </Checkbox>
          </Flex>
        ) : null}
      </Flex>
    </Alert>
  );
}
