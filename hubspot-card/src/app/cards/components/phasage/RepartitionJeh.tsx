/**
 * Saisie de la répartition des JEH entre les intervenants (PHA-05).
 *
 * Un phasage ne nomme pas les intervenants : ils sont pris parmi les contacts « Intervenant.e » de
 * la transaction. Seul, un intervenant réalise tous les JEH sans saisie ; à plusieurs, c'est
 * l'utilisateur qui dit qui fait quoi, phase par phase. Le serveur ne sert cette saisie
 * (`AnalysePhasage.repartition`) que dans ce second cas.
 *
 * Un champ par intervenant et par phase, pré-rempli de la saisie précédente ou de la répartition
 * établie au dernier contrôle. Chaque champ est un `StepperInput` à pas de 1, sans décimale : ses
 * boutons remontent la valeur aussitôt, si bien que la somme de la phase se contrôle à mesure ; une
 * valeur tapée au clavier ne remonte qu'à la sortie du champ (comportement du SDK). L'envoi reste
 * désactivé tant qu'une phase ne tombe pas juste ; le serveur refait le contrôle (422 qui nomme la
 * phase), affiché sous les actions du panneau comme tout refus.
 *
 * Les intervenants sont nommés depuis HubSpot (HUB-03, MET-18), à défaut par leur identifiant. La
 * saisie est remise à zéro par le parent, qui donne au composant la version de l'analyse pour
 * clé : un refus laisse l'analyse intacte, et la saisie survit à la relecture qui le suit.
 */

import {
  Button,
  Divider,
  Flex,
  LoadingButton,
  StepperInput,
  Text,
} from '@hubspot/ui-extensions';
import { useState } from 'react';

import type { JehIntervenant, RepartitionPhasage } from '../../api/types.ts';
import { nomIntervenant } from '../../format.ts';
import type { ActionPhasage } from '../../hooks/usePhasage.ts';

interface ProprietesRepartitionJeh {
  repartition: RepartitionPhasage;
  /** Noms lus dans HubSpot, par identifiant de contact ; un contact absent garde son identifiant. */
  nomsIntervenants: ReadonlyMap<string, string>;
  actionEnCours: ActionPhasage | null;
  onRepartir: (repartition: JehIntervenant[][]) => void;
  /** Faux quand une autre issue lève l'attente : le bouton n'est alors pas mis en avant. */
  principale?: boolean;
}

/** JEH pré-remplis, par phase puis par intervenant : le serveur sert une valeur par colonne. */
function saisieInitiale(repartition: RepartitionPhasage): number[][] {
  return repartition.phases.map((phase) =>
    phase.intervenants.map((jeh) => jeh.nb_jeh),
  );
}

/** Une valeur saisie ramenée à un nombre entier de JEH, positif ou nul. */
function jehSaisi(valeur: number): number {
  return Number.isFinite(valeur) ? Math.max(0, Math.round(valeur)) : 0;
}

/** Ce qu'il reste à répartir sur une phase, dit en une ligne ; `null` quand elle tombe juste. */
function resteDePhase(attendu: number, saisi: number): string | null {
  if (saisi < attendu) {
    return `Reste ${attendu - saisi} JEH à répartir.`;
  }
  if (saisi > attendu) {
    return `${saisi - attendu} JEH de trop.`;
  }
  return null;
}

export function RepartitionJeh({
  repartition,
  nomsIntervenants,
  actionEnCours,
  onRepartir,
  principale = true,
}: ProprietesRepartitionJeh) {
  const [saisie, setSaisie] = useState(() => saisieInitiale(repartition));
  const occupe = actionEnCours !== null;

  const sommes = saisie.map((ligne) => ligne.reduce((a, b) => a + b, 0));
  const juste = repartition.phases.every(
    (phase, rang) => sommes[rang] === phase.nb_jeh,
  );

  const regler = (
    rangPhase: number,
    rangIntervenant: number,
    valeur: number,
  ) => {
    setSaisie((precedente) => {
      const suivante = precedente.map((ligne) => [...ligne]);
      suivante[rangPhase][rangIntervenant] = jehSaisi(valeur);
      return suivante;
    });
  };

  const envoyer = () => {
    onRepartir(
      saisie.map((ligne) =>
        ligne.map((nbJeh, colonne) => ({
          hubspot_contact_id: repartition.intervenants[colonne],
          nb_jeh: nbJeh,
        })),
      ),
    );
  };

  return (
    <Flex direction="column" gap="small">
      <Text format={{ fontWeight: 'demibold' }}>Répartition des JEH</Text>

      {repartition.phases.map((phase, rangPhase) => {
        const reste = resteDePhase(phase.nb_jeh, sommes[rangPhase]);
        return (
          <Flex key={phase.numero} direction="column" gap="extra-small">
            {rangPhase > 0 ? <Divider size="extra-small" /> : null}
            <Flex direction="column" gap="flush">
              <Text>
                {phase.numero}. {phase.titre}
              </Text>
              <Text variant="microcopy">{phase.nb_jeh} JEH</Text>
            </Flex>
            {repartition.intervenants.map((id, rangIntervenant) => (
              <StepperInput
                key={id}
                label={nomIntervenant(nomsIntervenants.get(id), id)}
                name={`jeh-${phase.numero}-${id}`}
                value={saisie[rangPhase][rangIntervenant]}
                min={0}
                max={phase.nb_jeh}
                precision={0}
                stepSize={1}
                readOnly={occupe}
                error={reste !== null}
                onChange={(valeur) => {
                  regler(rangPhase, rangIntervenant, valeur);
                }}
              />
            ))}
            {reste ? <Text variant="microcopy">{reste}</Text> : null}
          </Flex>
        );
      })}

      <LoadingButton
        variant={principale ? 'primary' : 'secondary'}
        size="sm"
        disabled={occupe || !juste}
        loading={actionEnCours === 'repartition'}
        onClick={envoyer}
      >
        Enregistrer la répartition
      </LoadingButton>
    </Flex>
  );
}

/**
 * Une analyse prête dont la transaction a plusieurs intervenants : la répartition reste
 * modifiable, derrière un bouton pour ne pas encombrer l'aperçu.
 */
export function ModificationRepartition(props: ProprietesRepartitionJeh) {
  const [ouverte, setOuverte] = useState(false);

  if (!ouverte) {
    return (
      <Button
        variant="secondary"
        size="sm"
        disabled={props.actionEnCours !== null}
        onClick={() => {
          setOuverte(true);
        }}
      >
        Modifier la répartition des JEH
      </Button>
    );
  }

  return (
    <Flex direction="column" gap="extra-small">
      <RepartitionJeh {...props} />
      <Button
        variant="secondary"
        size="sm"
        disabled={props.actionEnCours !== null}
        onClick={() => {
          setOuverte(false);
        }}
      >
        Annuler
      </Button>
    </Flex>
  );
}
