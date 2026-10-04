/**
 * Aperçu d'une analyse `prete` (PHA-06) : **exactement** ce que la confirmation écrirait.
 *
 * L'aperçu porte les blocs du JSON d'étude que la confirmation remplace, et rien d'autre : le
 * serveur n'en sert pas plus à la carte. Celle-ci vit dans une barre latérale étroite : elle
 * montre d'emblée ce qui se vérifie d'un coup d'œil — les totaux et le **rapprochement des
 * intervenants**, qui est le seul endroit où un nom du document rencontre un contact HubSpot —
 * et range le reste dans des blocs dépliables. Tout déplier ferait une page de deux mètres
 * dans une colonne de 300 pixels.
 *
 * `apercu.intervenants` ne sert qu'ici : le nom qu'il porte est celui que le **document** écrit,
 * il n'est jamais persisté (MET-18, NFR-05) et disparaît avec l'aperçu. Il est mis en regard du
 * nom que **HubSpot** donne au contact retenu, lu par le serveur avec le contexte de la carte.
 */

import {
  Accordion,
  Divider,
  Flex,
  Link,
  Tag,
  Text,
} from '@hubspot/ui-extensions';

import type {
  ApercuPhasage as Apercu,
  LivrableApercu,
  PhaseApercu,
} from '../../api/types.ts';
import { lienFicheContact } from '../../config.ts';
import { nomIntervenant } from '../../format.ts';
import { formaterDate, formaterMontant } from '../../phasage.ts';

interface ProprietesApercuPhasage {
  apercu: Apercu;
  /** Identifiant du portail, pour ouvrir la fiche du contact rapproché (HUB-03). */
  portalId: number;
  /** Noms lus dans HubSpot, par identifiant de contact (HUB-03). */
  nomsIntervenants: ReadonlyMap<string, string>;
}

/** Une ligne « champ : valeur » de l'aperçu, omise quand le document ne dit rien. */
function LigneFacultative({
  libelle,
  valeur,
}: {
  libelle: string;
  valeur: string | null | undefined;
}) {
  if (!valeur) {
    return null;
  }
  return (
    <Flex direction="column" gap="flush">
      <Text variant="microcopy" format={{ fontWeight: 'demibold' }}>
        {libelle}
      </Text>
      <Text variant="microcopy">{valeur}</Text>
    </Flex>
  );
}

/** Un livrable ou un élément à fournir par le client : mêmes champs, mêmes règles d'affichage. */
function BlocLivrable({ livrable }: { livrable: LivrableApercu }) {
  return (
    <Flex direction="column" gap="flush">
      <Text>{livrable.nom}</Text>
      <LigneFacultative
        libelle="Fonctionnalités"
        valeur={livrable.fonctionnalites}
      />
      <LigneFacultative libelle="Utilisation" valeur={livrable.utilisation} />
      <LigneFacultative libelle="Ressources" valeur={livrable.ressources} />
      <LigneFacultative libelle="Format" valeur={livrable.format} />
    </Flex>
  );
}

/** Période d'une phase, telle que le document la donne — une date seule, jamais une heure. */
function periodeDePhase(phase: PhaseApercu): string | null {
  if (phase.date_debut && phase.date_fin) {
    return `${formaterDate(phase.date_debut)} → ${formaterDate(phase.date_fin)}`;
  }
  if (phase.date_debut) {
    return `À partir du ${formaterDate(phase.date_debut)}`;
  }
  if (phase.date_fin) {
    return `Jusqu’au ${formaterDate(phase.date_fin)}`;
  }
  return null;
}

export function ApercuPhasage({
  apercu,
  portalId,
  nomsIntervenants,
}: ProprietesApercuPhasage) {
  const phases = apercu.phases;
  const livrables = apercu.livrables;
  const elementsClient = apercu.elements_client;
  const totaux = apercu.totaux;
  const synthese = apercu.synthese;
  const rapproches = apercu.intervenants;

  /** Nom écrit par le document, par identifiant de contact : repli des phases. */
  const nomsDocument = new Map(
    rapproches.map((intervenant) => [
      intervenant.hubspot_contact_id,
      intervenant.nom_document,
    ]),
  );
  const jehParContact = new Map(
    totaux.jeh_par_intervenant.map((entree) => [
      entree.hubspot_contact_id,
      entree.nb_jeh,
    ]),
  );

  const aSynthese = Boolean(
    synthese.description || synthese.objectifs || synthese.limites,
  );

  /** Nom d'un contact : celui de HubSpot, sinon celui du document, sinon l'identifiant. */
  const nomContact = (hubspotContactId: string): string =>
    nomsIntervenants.get(hubspotContactId) ??
    nomIntervenant(nomsDocument.get(hubspotContactId), hubspotContactId);

  return (
    <Flex direction="column" gap="extra-small">
      {/* Ce qui se vérifie d'un coup d'œil : les totaux calculés à partir des phases (MET-06). */}
      <Flex direction="row" gap="extra-small" wrap="wrap">
        <Tag inline>
          {phases.length} {phases.length > 1 ? 'phases' : 'phase'}
        </Tag>
        <Tag inline>{totaux.nb_jeh_total} JEH</Tag>
        <Tag inline>{formaterMontant(totaux.prix_total)}</Tag>
      </Flex>

      {/* Le rapprochement est le point de contrôle de l'aperçu : il est ouvert d'emblée. */}
      <Accordion
        title={`Intervenants rapprochés (${rapproches.length})`}
        size="extra-small"
        defaultOpen
      >
        {rapproches.length === 0 ? (
          <Text variant="microcopy">Le phasage ne cite aucun intervenant.</Text>
        ) : (
          <Flex direction="column" gap="extra-small">
            <Text variant="microcopy">
              Vérifiez le contact retenu pour chaque nom du document.
            </Text>
            {rapproches.map((intervenant) => {
              const jeh = jehParContact.get(intervenant.hubspot_contact_id);
              return (
                <Flex
                  key={intervenant.hubspot_contact_id}
                  direction="row"
                  justify="between"
                  align="center"
                  gap="small"
                  wrap="wrap"
                >
                  <Flex direction="column" gap="flush">
                    <Text>{intervenant.nom_document}</Text>
                    <Link
                      href={{
                        url: lienFicheContact(
                          portalId,
                          intervenant.hubspot_contact_id,
                        ),
                        external: true,
                      }}
                    >
                      {nomIntervenant(
                        nomsIntervenants.get(intervenant.hubspot_contact_id),
                        intervenant.hubspot_contact_id,
                      )}
                    </Link>
                  </Flex>
                  {jeh === undefined ? null : <Tag inline>{jeh} JEH</Tag>}
                </Flex>
              );
            })}
          </Flex>
        )}
      </Accordion>

      <Accordion title={`Phases (${phases.length})`} size="extra-small">
        <Flex direction="column" gap="small">
          {phases.map((phase, rang) => (
            <Flex key={phase.numero} direction="column" gap="flush">
              {rang > 0 ? <Divider size="extra-small" /> : null}
              <Text format={{ fontWeight: 'demibold' }}>
                {phase.numero}. {phase.titre}
              </Text>
              <Text variant="microcopy">
                {phase.nb_jeh} JEH × {formaterMontant(phase.prix_jeh)} ={' '}
                {formaterMontant(phase.prix_phase)}
              </Text>
              <LigneFacultative
                libelle="Période"
                valeur={periodeDePhase(phase)}
              />
              <LigneFacultative
                libelle="Description"
                valeur={phase.description}
              />
              {phase.intervenants.map((intervenant) => (
                <Text key={intervenant.hubspot_contact_id} variant="microcopy">
                  {nomContact(intervenant.hubspot_contact_id)} —{' '}
                  {intervenant.nb_jeh} JEH
                </Text>
              ))}
            </Flex>
          ))}
        </Flex>
      </Accordion>

      <Accordion title={`Livrables (${livrables.length})`} size="extra-small">
        <Flex direction="column" gap="extra-small">
          {livrables.map((livrable, rang) => (
            <BlocLivrable key={`${livrable.nom}-${rang}`} livrable={livrable} />
          ))}
        </Flex>
      </Accordion>

      <Accordion
        title={`Éléments à fournir par le client (${elementsClient.length})`}
        size="extra-small"
      >
        <Flex direction="column" gap="extra-small">
          {elementsClient.map((element, rang) => (
            <BlocLivrable key={`${element.nom}-${rang}`} livrable={element} />
          ))}
        </Flex>
      </Accordion>

      {aSynthese ? (
        <Accordion title="Synthèse" size="extra-small">
          <Flex direction="column" gap="extra-small">
            <LigneFacultative
              libelle="Description"
              valeur={synthese.description}
            />
            <LigneFacultative libelle="Objectifs" valeur={synthese.objectifs} />
            <LigneFacultative libelle="Limites" valeur={synthese.limites} />
          </Flex>
        </Accordion>
      ) : null}
    </Flex>
  );
}
