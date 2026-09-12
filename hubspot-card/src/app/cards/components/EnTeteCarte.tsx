/**
 * En-tête de la carte : identité de l'étude, fraîcheur et actions globales.
 *
 * - **HUB-04** « Rafraîchir la synchro » : déclenche la resynchronisation du JSON d'étude
 *   (MET-09) et affiche la fraîcheur — date **et** provenance de la dernière synchronisation
 *   (MET-08).
 * - **HUB-05** « Ouvrir l'admin » : lien profond vers `/etudes/{id}` sur `docs.etic-insa.com`.
 *
 * **AUTH-06** : « Rafraîchir la synchro » est une action d'écriture ; elle est masquée pour un
 * utilisateur `eticdocs.read`. Ce masquage est **purement cosmétique** — le backend répond 403
 * de toute façon, et c'est lui qui fait autorité.
 */

import { Flex, Link, LoadingButton, Text } from '@hubspot/ui-extensions';

import type { EtudeCarte, Fraicheur } from '../api/types.ts';
import { lienAdminEtude } from '../config.ts';
import { formaterHorodatage, libelleProvenance } from '../format.ts';

interface ProprietesEnTeteCarte {
  etude: EtudeCarte;
  fraicheur: Fraicheur | null | undefined;
  peutEcrire: boolean;
  resynchronisationEnCours: boolean;
  onResynchroniser: () => void;
}

export function EnTeteCarte({
  etude,
  fraicheur,
  peutEcrire,
  resynchronisationEnCours,
  onResynchroniser,
}: ProprietesEnTeteCarte) {
  return (
    <Flex direction="column" gap="extra-small">
      <Text format={{ fontWeight: 'demibold' }}>
        Étude {etude.numero ?? '(numéro indisponible)'}
      </Text>

      {/* Fraîcheur (MET-08) : date ET provenance, exigées par HUB-04. */}
      <Text variant="microcopy">
        Dernière synchronisation : {formaterHorodatage(fraicheur?.sync_at)} —{' '}
        {libelleProvenance(fraicheur?.sync_source)}
      </Text>

      <Flex direction="row" gap="small" align="center" wrap="wrap">
        {peutEcrire ? (
          <LoadingButton
            variant="secondary"
            size="xs"
            loading={resynchronisationEnCours}
            onClick={onResynchroniser}
          >
            Rafraîchir la synchro
          </LoadingButton>
        ) : null}

        {/* HUB-05 — lien profond vers la vue de l'étude dans l'admin. */}
        <Link href={{ url: lienAdminEtude(etude.id), external: true }}>
          Ouvrir l’admin
        </Link>
      </Flex>
    </Flex>
  );
}
