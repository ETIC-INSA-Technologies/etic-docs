/**
 * HUB-03 — « Gestion intervenants ».
 *
 * Affiche les intervenants de l'étude, chacun avec un lien vers sa fiche contact HubSpot, ses
 * **JEH** et ses **documents rattachés** (RM, ARM — MET-16). Le serveur sert la section déjà
 * assemblée : la carte ne recoupe ni le JSON d'étude ni la liste des documents.
 *
 * **Aucun nom affiché** (MET-18, NFR-05) : le JSON d'étude ne porte que l'identifiant de contact,
 * et le nom vit dans HubSpot, au bout du lien. Un JSON non conforme ne vide pas la section pour
 * autant : le serveur n'en sert que les intervenants dont l'identifiant est lisible.
 *
 * **JEH absents ≠ défaut.** Ils viennent de l'analyse du phasage technique : tant qu'aucun
 * phasage n'est appliqué, aucun intervenant n'en porte, et la carte n'affiche alors rien à cet
 * endroit — un « 0 JEH » se lirait comme une répartition connue et nulle.
 *
 * La section est en **consultation seule** : un utilisateur `eticdocs.read` y voit exactement ce
 * que voit un `eticdocs.write`.
 */

import {
  Divider,
  Flex,
  Link,
  StatusTag,
  Tag,
  Text,
} from '@hubspot/ui-extensions';

import type { DocumentCarte, IntervenantCarte } from '../api/types.ts';
import { EtatVideSection } from '../components/EtatVideSection.tsx';
import { SectionCarte } from '../components/SectionCarte.tsx';
import { lienFicheContact } from '../config.ts';
import { varianteStatut } from '../format.ts';

interface ProprietesSectionIntervenants {
  intervenants: IntervenantCarte[];
  /** Identifiant du portail HubSpot, nécessaire au lien vers la fiche contact. */
  portalId: number;
  /** AUTH-06 — réservé à la génération d'un document intervenant (HUB-09, voir ci-dessous). */
  peutEcrire: boolean;
}

/**
 * Un document rattaché à un intervenant : nom, type et statut, avec son lien Drive (INT-04).
 *
 * Rendu en ligne plutôt qu'avec le tableau de `ListeDocuments` : celui-ci porte un en-tête de
 * colonnes, qui se répéterait sous chaque intervenant dans une barre latérale déjà étroite.
 */
function LigneDocumentIntervenant({ document }: { document: DocumentCarte }) {
  return (
    <Flex
      direction="row"
      justify="between"
      align="center"
      gap="small"
      wrap="wrap"
    >
      <Flex direction="column" gap="flush">
        <Link href={{ url: document.lien_drive, external: true }}>
          {document.nom_fichier}
        </Link>
        <Text variant="microcopy">{document.type_code}</Text>
      </Flex>
      <StatusTag variant={varianteStatut(document.statut)} hollow>
        {document.statut_libelle}
      </StatusTag>
    </Flex>
  );
}

export function SectionIntervenants({
  intervenants,
  portalId,
}: ProprietesSectionIntervenants) {
  return (
    <SectionCarte
      titre="Gestion intervenants"
      /*
       * Emplacement d'actions de la section (§7.1).
       * TODO(Lot 2 — HUB-09, §7.3) : créer un document intervenant (RM, ARM) pour l'intervenant
       * choisi — même parcours que HUB-08, livré avec la génération (GEN-03 à GEN-06).
       * Passer le bouton via `actions={…}` ; le masquer si `peutEcrire` est faux (AUTH-06).
       */
      actions={undefined}
    >
      {intervenants.length === 0 ? (
        <EtatVideSection
          image="contacts"
          message="Aucun intervenant sur cette étude. Rafraîchissez la synchro pour récupérer les contacts associés à la transaction."
        />
      ) : (
        <Flex direction="column" gap="small">
          {intervenants.map((intervenant, rang) => (
            <Flex
              key={intervenant.hubspot_contact_id}
              direction="column"
              gap="extra-small"
            >
              {rang > 0 ? <Divider size="extra-small" /> : null}

              <Flex direction="row" gap="small" align="center" wrap="wrap">
                {/* Le nom vit dans HubSpot, au bout du lien : on n'en affiche jamais un
                    inventé (MET-18). */}
                <Link
                  href={{
                    url: lienFicheContact(
                      portalId,
                      intervenant.hubspot_contact_id,
                    ),
                    external: true,
                  }}
                >
                  Contact {intervenant.hubspot_contact_id}
                </Link>
                {/* Pas de JEH connus : rien. Voir l'en-tête de ce fichier. */}
                {intervenant.nb_jeh === null ? null : (
                  <Tag inline>{intervenant.nb_jeh} JEH</Tag>
                )}
              </Flex>

              {intervenant.documents.length === 0 ? (
                <Text variant="microcopy">
                  Aucun document pour cet intervenant.
                </Text>
              ) : (
                intervenant.documents.map((document) => (
                  <LigneDocumentIntervenant
                    key={document.id}
                    document={document}
                  />
                ))
              )}
            </Flex>
          ))}
        </Flex>
      )}
    </SectionCarte>
  );
}
