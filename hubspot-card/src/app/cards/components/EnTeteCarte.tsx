/**
 * En-tête de la carte : identité de l'étude, fraîcheur et actions globales.
 *
 * - **HUB-04** « Rafraîchir la synchro » : déclenche la resynchronisation du JSON d'étude
 *   (MET-09) et affiche la fraîcheur — date **et** provenance de la dernière synchronisation
 *   (MET-08).
 * - **HUB-05** « Ouvrir l'admin » : lien profond vers la vue de l'étude, **servi par l'API**
 *   (`lien_admin`, construit depuis `ADMIN_BASE_URL`) : la carte ne connaît pas le domaine de
 *   l'admin, qui diffère entre dev, recette et production.
 *
 * **AUTH-06** : « Rafraîchir la synchro » est une action d'écriture ; elle est masquée pour un
 * utilisateur sans `eticdocs.write` — masquage **purement cosmétique**, le backend répond 403 de
 * toute façon. **AUTH-08** : l'admin est réservée à `eticdocs.manage` — un `read` ou un `write`
 * n'y verrait que sa page de profil —, et c'est le backend qui ne sert `lien_admin` qu'à ces
 * comptes : pas de lien, pas de bouton.
 */

import { Flex, Link, LoadingButton, Text } from '@hubspot/ui-extensions';

import type { EtudeCarte, Fraicheur } from '../api/types.ts';
import { formaterHorodatage } from '../format.ts';

interface ProprietesEnTeteCarte {
  etude: EtudeCarte;
  /** `null` : l'étude n'a pas encore de JSON d'étude. */
  fraicheur: Fraicheur | null;
  /** Lien profond servi par l'API aux seuls comptes `manage` ; `null` : pas de lien. */
  lienAdmin: string | null;
  peutEcrire: boolean;
  resynchronisationEnCours: boolean;
  onResynchroniser: () => void;
}

export function EnTeteCarte({
  etude,
  fraicheur,
  lienAdmin,
  peutEcrire,
  resynchronisationEnCours,
  onResynchroniser,
}: ProprietesEnTeteCarte) {
  return (
    <Flex direction="column" gap="extra-small">
      <Text format={{ fontWeight: 'demibold' }}>Étude {etude.numero}</Text>

      {/* Fraîcheur (MET-08) : date ET provenance, exigées par HUB-04. */}
      <Text variant="microcopy">
        Dernière synchronisation :{' '}
        {fraicheur
          ? `${formaterHorodatage(fraicheur.sync_at)} — ${fraicheur.sync_source_libelle}`
          : 'jamais synchronisé'}
      </Text>

      {peutEcrire || lienAdmin ? (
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

          {/* HUB-05 — lien profond vers la vue de l'étude dans l'admin (AUTH-08 : `manage`). */}
          {lienAdmin ? (
            <Link href={{ url: lienAdmin, external: true }}>
              Ouvrir l’admin
            </Link>
          ) : null}
        </Flex>
      ) : null}
    </Flex>
  );
}
