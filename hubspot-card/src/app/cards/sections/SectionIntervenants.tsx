/**
 * HUB-03 — « Gestion intervenants ».
 *
 * Affiche les intervenants de l'étude **issus du bloc Personnes du JSON d'étude** (§5.4.1),
 * chacun avec un lien vers sa fiche contact HubSpot. MET-11 garantit que chaque personne porte
 * son identifiant de contact HubSpot ; d'un JSON non conforme, le serveur ne sert que les
 * intervenants dont l'identifiant est lisible.
 *
 * Le Lot 1 s'en tient à cet affichage. §15.2 est tranchée : la section portera aussi les JEH et
 * les documents de chaque intervenant (HUB-03 amendée), puis leur génération (HUB-09).
 */

import { Flex, Link } from '@hubspot/ui-extensions';

import type { PersonneEtude } from '../api/types.ts';
import { EtatVideSection } from '../components/EtatVideSection.tsx';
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
       * TODO(Lot 2 — HUB-03, HUB-09, §7.3) : JEH et documents par intervenant (MET-16), puis
       * création d'un document intervenant (RM, ARM) pour l'intervenant choisi.
       */
      actions={undefined}
    >
      {intervenants.length === 0 ? (
        <EtatVideSection
          image="contacts"
          message="Aucun intervenant dans le JSON d’étude. Rafraîchissez la synchro pour récupérer les contacts associés à la transaction."
        />
      ) : (
        <Flex direction="column" gap="extra-small">
          {/* NFR-05 — le JSON d'étude ne porte que l'identifiant de contact : le nom vit dans
              HubSpot, au bout du lien. On n'affiche donc jamais un nom inventé. */}
          {intervenants.map((intervenant) => (
            <Link
              key={intervenant.hubspot_contact_id}
              href={{
                url: lienFicheContact(portalId, intervenant.hubspot_contact_id),
                external: true,
              }}
            >
              Contact {intervenant.hubspot_contact_id}
            </Link>
          ))}
        </Flex>
      )}
    </SectionCarte>
  );
}
