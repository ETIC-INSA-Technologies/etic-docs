/**
 * Page de dépôt du phasage, ouverte depuis la carte (AUTH-09, §4.5).
 *
 * **Pourquoi une page et non un champ de fichier dans la carte.** `hubspot.fetch()` plafonne
 * chaque requête à 1 Mo, taille qu'un phasage technique dépasse couramment : le PDF ne peut pas
 * transiter par l'extension. Le backend émet donc un lien **signé, à usage unique et de courte
 * durée**, rattaché au membre qui l'a demandé et à cette étude seule.
 *
 * **Conséquence sur l'enchaînement**, la même qu'au liage de compte (AUTH-05) : un onglet ouvert
 * par un lien ne rend pas la main à l'extension. C'est donc l'utilisateur qui signale son
 * retour, et le backend — réinterrogé à ce moment — qui dit ce que le dépôt a produit. La carte
 * ne suppose jamais qu'un dépôt a eu lieu.
 */

import { Alert, Button, Flex, Link, Text } from '@hubspot/ui-extensions';

import type { LienDepot } from '../../api/types.ts';
import { formaterHorodatage } from '../../format.ts';

interface ProprietesLienDepotPhasage {
  lien: LienDepot;
  /** L'utilisateur déclare son retour : la carte relit l'état et oublie ce lien. */
  onRetour: () => void;
}

export function LienDepotPhasage({
  lien,
  onRetour,
}: ProprietesLienDepotPhasage) {
  return (
    <Alert title="Déposer le phasage technique" variant="info">
      <Flex direction="column" gap="extra-small">
        <Text>
          Le dépôt se fait sur une page d’ETIC Docs, qui s’ouvre dans un nouvel
          onglet : un phasage est trop volumineux pour passer par la carte.
          Revenez ensuite ici.
        </Text>
        <Link href={{ url: lien.url, external: true }}>
          Ouvrir la page de dépôt
        </Link>
        <Text variant="microcopy">
          Lien personnel, valable une seule fois et jusqu’à{' '}
          {formaterHorodatage(lien.expire_le)}. Passé ce délai, ou une fois
          utilisé, redemandez-en un depuis cette carte.
        </Text>
        <Button variant="primary" size="sm" onClick={onRetour}>
          J’ai déposé le phasage
        </Button>
      </Flex>
    </Alert>
  );
}
