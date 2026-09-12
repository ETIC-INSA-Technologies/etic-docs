/**
 * HUB-03 — « Gestion intervenants ».
 *
 * Affiche les intervenants de l'étude **issus du bloc Personnes du JSON d'étude** (§5.4.1),
 * chacun avec un lien vers sa fiche contact HubSpot. MET-11 garantit que chaque personne porte
 * son identifiant de contact HubSpot ; la carte le lit malgré tout défensivement.
 *
 * L'affichage est volontairement **minimal** : le contenu au-delà de cet affichage est un point
 * ouvert (§15.2 — affichage seul vs indicateurs simples comme des compteurs ou la fraîcheur).
 * Rien n'est supposé ici ; la section est structurée pour accueillir ce complément sans refonte.
 */

import { EmptyState, Flex, Link, Text } from '@hubspot/ui-extensions';

import type { PersonneEtude } from '../api/types.ts';
import { SectionCarte } from '../components/SectionCarte.tsx';
import { lienFicheContact } from '../config.ts';

interface ProprietesSectionIntervenants {
  intervenants: PersonneEtude[];
  /** Identifiant du portail HubSpot, nécessaire au lien vers la fiche contact. */
  portalId: number;
  peutEcrire: boolean;
}

export function SectionIntervenants({
  intervenants,
  portalId,
}: ProprietesSectionIntervenants) {
  return (
    <SectionCarte
      titre="Gestion intervenants"
      /*
       * Emplacement d'actions de la section (§7.1), vide au Lot 1.
       * TODO(Lot 2 — §7.3) : actions liées aux intervenants, à cadrer.
       * TODO(Lot 1 — §15.2) : contenu au-delà de l'affichage minimal non tranché ; ne rien
       * ajouter ici tant que la question n'est pas arbitrée. Voir CAHIER_DES_CHARGES.md §15.
       */
      actions={undefined}
    >
      {intervenants.length === 0 ? (
        <EmptyState layout="vertical" imageName="contacts" flush>
          <Text variant="microcopy">
            Aucun intervenant dans le JSON d’étude. Rafraîchissez la synchro
            pour récupérer les contacts associés à la transaction.
          </Text>
        </EmptyState>
      ) : (
        <Flex direction="column" gap="extra-small">
          {intervenants.map((intervenant, index) => {
            const contactId = intervenant.hubspot_contact_id;
            // NFR-05 — le JSON d'étude ne porte que l'identifiant de contact : le nom vit
            // dans HubSpot, au bout du lien. On n'affiche donc jamais un nom inventé.
            const libelle = contactId ? `Contact ${contactId}` : 'Intervenant';
            return (
              <Flex
                key={contactId ?? `intervenant-${index}`}
                direction="row"
                justify="between"
                align="center"
                gap="small"
              >
                {contactId ? (
                  <Link
                    href={{
                      url: lienFicheContact(portalId, contactId),
                      external: true,
                    }}
                  >
                    {libelle}
                  </Link>
                ) : (
                  // MET-11 impose l'identifiant ; s'il manque, on le signale sans masquer la ligne.
                  <Text>
                    {libelle}{' '}
                    <Text inline variant="microcopy">
                      (sans identifiant de contact)
                    </Text>
                  </Text>
                )}
              </Flex>
            );
          })}
        </Flex>
      )}
    </SectionCarte>
  );
}
