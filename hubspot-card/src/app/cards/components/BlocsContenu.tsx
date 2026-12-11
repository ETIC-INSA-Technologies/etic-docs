/**
 * Contenu d'un JSON d'étude — totaux, phases, livrables, éléments à fournir par le client,
 * synthèse —, rendu de la même façon par l'aperçu d'une analyse (`phasage/ApercuPhasage.tsx`) et
 * par l'onglet Contenu : les totaux en tags, puis un bloc dépliable fermé par liste.
 *
 * Le phasage ne nomme personne : les intervenants sont les contacts « Intervenant.e » de la
 * transaction, désignés par leur identifiant et nommés comme partout ailleurs dans la carte, par
 * le nom que HubSpot donne au contact (MET-18). Une phase est planifiée en semaines ; ses dates
 * ne sont calculées qu'une fois la signature connue.
 *
 * Une convention cadre n'a ni phase ni livrable (§5.6) : sa synthèse seule se rend, dépliée
 * (`SyntheseConventionCadre`).
 */

import {
  Accordion,
  Divider,
  Flex,
  List,
  Tag,
  Text,
} from '@hubspot/ui-extensions';

import type {
  ContenuEtude,
  ElementClientApercu,
  LivrableApercu,
  PhaseApercu,
  SyntheseApercu,
  TypeClient,
} from '../api/types.ts';
import { formaterDate, formaterMontant, nomIntervenant } from '../format.ts';
import { objectifsDe } from './ObjectifsCc.tsx';

/** Nom d'un contact : celui de HubSpot, sinon l'identifiant. */
export function nomContact(
  nomsIntervenants: ReadonlyMap<string, string>,
  hubspotContactId: string,
): string {
  return nomIntervenant(
    nomsIntervenants.get(hubspotContactId),
    hubspotContactId,
  );
}

/** Une ligne « champ : valeur », omise quand le document ne dit rien. */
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
export function phaseDuLivrable(
  livrable: Pick<LivrableApercu, 'phase'>,
): string {
  return livrable.phase === null
    ? 'Aucune phase de rattachement.'
    : `Phase ${livrable.phase}`;
}

/** Phases d'un élément à fournir par le client (GEN-16) : « Phases 1, 3 », ou l'absence dite. */
export function phasesDeLElement(
  element: Pick<ElementClientApercu, 'phases'>,
): string {
  if (element.phases.length === 0) {
    return 'Aucune phase de rattachement.';
  }
  const numeros = element.phases.join(', ');
  return element.phases.length === 1 ? `Phase ${numeros}` : `Phases ${numeros}`;
}

/** Un montant, ou « prix non connu » : un prix du JEH vide ne vaut pas 0 (GEN-16). */
function montantConnu(valeur: number | null): string {
  return valeur === null ? 'prix non connu' : formaterMontant(valeur);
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
      {'limites' in livrable ? (
        <LigneFacultative libelle="Limites" valeur={livrable.limites} />
      ) : null}
      <LigneFacultative libelle="Format" valeur={livrable.format} />
    </Flex>
  );
}

/** Semaines d'une phase, telles que le phasage les donne. */
export function semainesDePhase(
  phase: Pick<PhaseApercu, 'semaine_debut' | 'semaine_fin'>,
): string | null {
  // Le JSON d'étude ne sert jamais une semaine sans l'autre.
  const debut = phase.semaine_debut;
  const fin = phase.semaine_fin;
  if (debut === null || fin === null) {
    return null;
  }
  return debut === fin ? `Semaine ${debut}` : `Semaines ${debut} à ${fin}`;
}

/** Dates d'une phase, calculées depuis la signature — une date seule, jamais une heure. */
export function periodeDePhase(
  phase: Pick<PhaseApercu, 'date_debut' | 'date_fin'>,
): string | null {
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

/** Ce qui se vérifie d'un coup d'œil : les totaux calculés à partir des phases (MET-06). */
export function TotauxContenu({ contenu }: { contenu: ContenuEtude }) {
  const { phases, livrables, elements_client, totaux } = contenu;
  return (
    <Flex direction="row" gap="extra-small" wrap="wrap">
      <Tag inline>
        {phases.length} {phases.length > 1 ? 'phases' : 'phase'}
      </Tag>
      <Tag inline>{totaux.nb_jeh_total} JEH</Tag>
      <Tag inline>{montantConnu(totaux.prix_total)}</Tag>
      {livrables.length === 0 ? (
        <Tag inline variant="warning">
          Sans livrable client
        </Tag>
      ) : null}
      {elements_client.length === 0 ? (
        <Tag inline variant="warning">
          Sans élément client
        </Tag>
      ) : null}
    </Flex>
  );
}

/** Les types de client (GEN-14) et leur libellé, dans l'ordre où la carte les propose — la
 *  fenêtre de génération comme la correction de l'aperçu d'une convention cadre. */
export const OPTIONS_TYPE_CLIENT: readonly {
  label: string;
  value: TypeClient;
}[] = [
  { label: 'Particulier', value: 'particulier' },
  { label: 'Entreprise', value: 'entreprise' },
];

/** Libellé d'un type de client (GEN-14) ; `null` : non précisé. */
export function libelleTypeClient(typeClient: TypeClient | null): string {
  return (
    OPTIONS_TYPE_CLIENT.find((option) => option.value === typeClient)?.label ??
    'Non précisé'
  );
}

/**
 * La synthèse d'une convention cadre (§5.6), qui n'a ni phase ni livrable : sa description, ses
 * objectifs en liste et, sur l'aperçu d'une analyse, le type de client. Dépliée : c'est tout le
 * contenu de l'étude.
 */
export function SyntheseConventionCadre({
  synthese,
  typeClient,
}: {
  synthese: SyntheseApercu;
  /** Absent : non montré (l'onglet Contenu ne le lit pas). */
  typeClient?: TypeClient | null;
}) {
  const objectifs = objectifsDe(synthese);
  return (
    <Flex direction="column" gap="extra-small">
      <LigneFacultative libelle="Description" valeur={synthese.description} />
      {objectifs.length > 0 ? (
        <Flex direction="column" gap="flush">
          <Text variant="microcopy" format={{ fontWeight: 'demibold' }}>
            Objectifs
          </Text>
          <List variant="unordered-styled">
            {objectifs.map((objectif, rang) => (
              <Text key={`${rang}-${objectif}`} variant="microcopy">
                {objectif}
              </Text>
            ))}
          </List>
        </Flex>
      ) : null}
      {typeClient !== undefined ? (
        <LigneFacultative
          libelle="Client"
          valeur={libelleTypeClient(typeClient)}
        />
      ) : null}
    </Flex>
  );
}

/** Phases, livrables, éléments à fournir par le client et synthèse, chacun replié. */
export function BlocsContenu({
  contenu,
  nomsIntervenants,
}: {
  contenu: ContenuEtude;
  nomsIntervenants: ReadonlyMap<string, string>;
}) {
  const phases = contenu.phases;
  const livrables = contenu.livrables;
  const elementsClient = contenu.elements_client;
  const synthese = contenu.synthese;

  const aSynthese = Boolean(
    synthese.description || synthese.objectifs || synthese.limites,
  );

  return (
    <>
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
              {/* Une phase offerte est à 0 JEH (GEN-16) : sa marque suffit. */}
              {phase.offerte ? null : (
                <Text variant="microcopy">
                  {phase.nb_jeh} JEH × {montantConnu(phase.prix_jeh)} ={' '}
                  {montantConnu(phase.prix_phase)}
                </Text>
              )}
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
                  {nomContact(nomsIntervenants, intervenant.hubspot_contact_id)}{' '}
                  — {intervenant.nb_jeh} JEH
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
        {elementsClient.length === 0 ? (
          <Text variant="microcopy">Aucun élément.</Text>
        ) : (
          <Flex direction="column" gap="extra-small">
            {elementsClient.map((element, rang) => (
              <BlocLivrable
                key={`${element.nom}-${rang}`}
                livrable={element}
                phase={phasesDeLElement(element)}
              />
            ))}
          </Flex>
        )}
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
    </>
  );
}
