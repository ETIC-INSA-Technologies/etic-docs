/**
 * Aperçu d'une analyse `prete` (PHA-06) : **exactement** ce que la confirmation écrirait.
 *
 * L'aperçu porte les blocs du JSON d'étude que la confirmation remplace, et rien d'autre : le
 * serveur n'en sert pas plus à la carte. L'onglet montre d'emblée ce qui se vérifie d'un coup
 * d'œil — les totaux et les **JEH de chaque intervenant** — et range le reste dans des blocs
 * dépliables.
 *
 * Le phasage ne nomme personne : les intervenants sont les contacts « Intervenant.e » de la
 * transaction, désignés par leur identifiant et nommés comme partout ailleurs dans la carte, par
 * le nom que HubSpot donne au contact (MET-18). Une phase est planifiée en semaines ; ses dates
 * ne sont calculées qu'une fois la signature connue.
 */

import {
  Accordion,
  Alert,
  Divider,
  Flex,
  Link,
  Tag,
  Text,
} from '@hubspot/ui-extensions';

import type {
  ApercuPhasage as Apercu,
  ElementClientApercu,
  LivrableApercu,
  PhaseApercu,
  PrixJehDefaut,
} from '../../api/types.ts';
import { lienFicheContact } from '../../config.ts';
import { formaterDate, formaterMontant, nomIntervenant } from '../../format.ts';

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

/** Phase de rattachement d'un livrable : « Phase 2 », ou l'absence dite. */
function phaseDuLivrable(livrable: LivrableApercu): string {
  return livrable.phase === null
    ? 'Aucune phase de rattachement.'
    : `Phase ${livrable.phase}`;
}

/** Phases d'un élément à fournir par le client (GEN-16) : « Phases 1, 3 », ou l'absence dite. */
function phasesDeLElement(element: ElementClientApercu): string {
  if (element.phases.length === 0) {
    return 'Aucune phase de rattachement.';
  }
  const numeros = element.phases.join(', ');
  return element.phases.length === 1 ? `Phase ${numeros}` : `Phases ${numeros}`;
}

/** Marque d'une phase hors des phases facturées : offerte, ou en option. */
function marqueDePhase(phase: PhaseApercu): string | null {
  if (phase.offerte) {
    return 'Offerte';
  }
  return phase.optionnelle ? 'Option' : null;
}

/**
 * Un livrable ou un élément à fournir par le client : mêmes champs, mêmes règles d'affichage ;
 * chacun dit en plus sa ou ses phases de rattachement.
 */
function BlocLivrable({
  livrable,
  phase = null,
}: {
  livrable: LivrableApercu | ElementClientApercu;
  phase?: string | null;
}) {
  return (
    <Flex direction="column" gap="flush">
      <Text>{livrable.nom}</Text>
      {phase ? <Text variant="microcopy">{phase}</Text> : null}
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

/** Semaines d'une phase, telles que le phasage les donne. */
function semainesDePhase(phase: PhaseApercu): string | null {
  // Le JSON d'étude ne sert jamais une semaine sans l'autre.
  const debut = phase.semaine_debut;
  const fin = phase.semaine_fin;
  if (debut === null || fin === null) {
    return null;
  }
  return debut === fin ? `Semaine ${debut}` : `Semaines ${debut} à ${fin}`;
}

/** Dates d'une phase, calculées depuis la signature — une date seule, jamais une heure. */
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
  prixJehDefaut,
  portalId,
  nomsIntervenants,
}: ProprietesApercuPhasage) {
  const phases = apercu.phases;
  const livrables = apercu.livrables;
  const elementsClient = apercu.elements_client;
  const totaux = apercu.totaux;
  const synthese = apercu.synthese;
  const intervenants = totaux.jeh_par_intervenant;

  const aSynthese = Boolean(
    synthese.description || synthese.objectifs || synthese.limites,
  );

  /** Nom d'un contact : celui de HubSpot, sinon l'identifiant. */
  const nomContact = (hubspotContactId: string): string =>
    nomIntervenant(nomsIntervenants.get(hubspotContactId), hubspotContactId);

  return (
    <Flex direction="column" gap="extra-small">
      <AvisPrixJehDefaut prixJehDefaut={prixJehDefaut} />
      {/* Ce qui se vérifie d'un coup d'œil : les totaux calculés à partir des phases (MET-06). */}
      <Flex direction="row" gap="extra-small" wrap="wrap">
        <Tag inline>
          {phases.length} {phases.length > 1 ? 'phases' : 'phase'}
        </Tag>
        <Tag inline>{totaux.nb_jeh_total} JEH</Tag>
        <Tag inline>{formaterMontant(totaux.prix_total)}</Tag>
        {livrables.length === 0 ? <Tag inline>Sans livrable client</Tag> : null}
      </Flex>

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
                  {nomContact(intervenant.hubspot_contact_id)}
                </Link>
                <Tag inline>{intervenant.nb_jeh} JEH</Tag>
              </Flex>
            ))}
          </Flex>
        )}
      </Accordion>

      <Accordion title={`Phases (${phases.length})`} size="extra-small">
        <Flex direction="column" gap="small">
          {phases.map((phase, rang) => (
            <Flex key={phase.numero} direction="column" gap="flush">
              {rang > 0 ? <Divider size="extra-small" /> : null}
              <Flex
                direction="row"
                gap="extra-small"
                align="center"
                wrap="wrap"
              >
                <Text format={{ fontWeight: 'demibold' }}>
                  {phase.numero}. {phase.titre}
                </Text>
                {marqueDePhase(phase) ? (
                  <Tag inline>{marqueDePhase(phase)}</Tag>
                ) : null}
              </Flex>
              <Text variant="microcopy">
                {phase.nb_jeh} JEH × {formaterMontant(phase.prix_jeh)} ={' '}
                {formaterMontant(phase.prix_phase)}
              </Text>
              <LigneFacultative
                libelle="Calendrier"
                valeur={semainesDePhase(phase)}
              />
              <LigneFacultative
                libelle="Dates"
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
        {livrables.length === 0 ? (
          <Text variant="microcopy">Aucun livrable.</Text>
        ) : (
          <Flex direction="column" gap="extra-small">
            {livrables.map((livrable, rang) => (
              <BlocLivrable
                key={`${livrable.nom}-${rang}`}
                livrable={livrable}
                phase={phaseDuLivrable(livrable)}
              />
            ))}
          </Flex>
        )}
      </Accordion>

      <Accordion
        title={`Éléments à fournir par le client (${elementsClient.length})`}
        size="extra-small"
      >
        <Flex direction="column" gap="extra-small">
          {elementsClient.map((element, rang) => (
            <BlocLivrable
              key={`${element.nom}-${rang}`}
              livrable={element}
              phase={phasesDeLElement(element)}
            />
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
