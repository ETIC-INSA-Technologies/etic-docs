/**
 * Aperçu d'une analyse `prete` (PHA-06) : **exactement** ce que la confirmation écrirait.
 *
 * L'aperçu porte les blocs du JSON d'étude que la confirmation remplace, et rien d'autre : le
 * serveur n'en sert pas plus à la carte. L'onglet montre d'emblée ce qui se vérifie d'un coup
 * d'œil — les totaux et les **JEH de chaque intervenant** — et range le reste dans des blocs
 * dépliables, rendus comme l'onglet Contenu les rend (`BlocsContenu.tsx`). Celui d'une convention
 * cadre se réduit à sa synthèse et à son type de client (§5.6).
 */

import {
  Accordion,
  Alert,
  Flex,
  Link,
  Tag,
  Text,
} from '@hubspot/ui-extensions';

import type {
  ApercuPhasage as Apercu,
  PrixJehDefaut,
} from '../../api/types.ts';
import { lienFicheContact } from '../../config.ts';
import {
  BlocsContenu,
  nomContact,
  SyntheseConventionCadre,
  TotauxContenu,
} from '../BlocsContenu.tsx';

/**
 * Le prix du JEH par défaut appliqué à des phases (PHA-04) : un avertissement, pas un blocage —
 * le message du serveur, tel quel. Rien quand toutes les phases ont leur prix.
 */
export function AvisPrixJehDefaut({
  prixJehDefaut,
}: {
  prixJehDefaut: PrixJehDefaut | null;
}) {
  if (prixJehDefaut === null) {
    return null;
  }
  return (
    <Alert title="Prix du JEH par défaut" variant="warning">
      {prixJehDefaut.message}
    </Alert>
  );
}

interface ProprietesApercuPhasage {
  apercu: Apercu;
  /** Le prix du JEH par défaut appliqué à des phases, dit en tête de l'aperçu. */
  prixJehDefaut: PrixJehDefaut | null;
  /** Identifiant du portail, pour ouvrir la fiche de chaque intervenant (HUB-03). */
  portalId: number;
  /** Noms lus dans HubSpot, par identifiant de contact (HUB-03). */
  nomsIntervenants: ReadonlyMap<string, string>;
  /**
   * Analyse d'une convention cadre (§5.6) : ni phase, ni intervenant, ni montant — la synthèse
   * et le type de client seuls.
   */
  conventionCadre?: boolean;
}

export function ApercuPhasage({
  apercu,
  prixJehDefaut,
  portalId,
  nomsIntervenants,
  conventionCadre = false,
}: ProprietesApercuPhasage) {
  if (conventionCadre) {
    return (
      <SyntheseConventionCadre
        synthese={apercu.synthese}
        typeClient={apercu.type_client}
      />
    );
  }
  const intervenants = apercu.totaux.jeh_par_intervenant;

  return (
    <Flex direction="column" gap="extra-small">
      <AvisPrixJehDefaut prixJehDefaut={prixJehDefaut} />
      <TotauxContenu contenu={apercu} />

      {/* Qui fait quoi : le point de contrôle de l'aperçu, ouvert d'emblée. */}
      <Accordion
        title={`Intervenants (${intervenants.length})`}
        size="extra-small"
        defaultOpen
      >
        {intervenants.length === 0 ? (
          <Text variant="microcopy">Aucun intervenant.</Text>
        ) : (
          <Flex direction="column" gap="extra-small">
            {intervenants.map((intervenant) => (
              <Flex
                key={intervenant.hubspot_contact_id}
                direction="row"
                justify="between"
                align="center"
                gap="small"
                wrap="wrap"
              >
                <Link
                  href={{
                    url: lienFicheContact(
                      portalId,
                      intervenant.hubspot_contact_id,
                    ),
                    external: true,
                  }}
                >
                  {nomContact(nomsIntervenants, intervenant.hubspot_contact_id)}
                </Link>
                <Tag inline>{intervenant.nb_jeh} JEH</Tag>
              </Flex>
            ))}
          </Flex>
        )}
      </Accordion>

      <BlocsContenu contenu={apercu} nomsIntervenants={nomsIntervenants} />
    </Flex>
  );
}
