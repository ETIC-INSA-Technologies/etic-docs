/**
 * Avis de liste incomplète : le serveur borne le nombre de documents rendus à la carte et
 * signale quand il en a écarté (`tronque`). Une liste coupée ne doit pas passer pour complète.
 *
 * Seuls les plus récents sont affichés ; la liste entière se consulte dans l'admin, dont le lien
 * n'est donné qu'aux comptes qui peuvent l'ouvrir (AUTH-08), comme dans l'en-tête.
 */

import { Alert, Link, Text } from '@hubspot/ui-extensions';

interface ProprietesAvisDocumentsTronques {
  affiches: number;
  total: number;
  /** Lien profond servi par l'API, `null` si le compte ne peut pas ouvrir l'admin. */
  lienAdmin: string | null;
}

export function AvisDocumentsTronques({
  affiches,
  total,
  lienAdmin,
}: ProprietesAvisDocumentsTronques) {
  return (
    <Alert title="Liste de documents incomplète" variant="info">
      <Text>
        Seuls les {affiches} documents les plus récents sont affichés, sur{' '}
        {total} référencés pour cette étude.{' '}
        {lienAdmin
          ? null
          : 'Un administrateur ETIC Docs peut consulter la liste complète dans l’admin.'}
      </Text>
      {lienAdmin ? (
        <Link href={{ url: lienAdmin, external: true }}>
          Voir tous les documents dans l’admin
        </Link>
      ) : null}
    </Alert>
  );
}
