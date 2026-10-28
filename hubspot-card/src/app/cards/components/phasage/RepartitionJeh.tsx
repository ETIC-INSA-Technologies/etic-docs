/**
 * Saisie de la répartition des JEH entre les intervenants (PHA-05), issue de l'attente. Sur une
 * analyse prête, la répartition se corrige avec la phase elle-même, dans l'éditeur des phases et
 * des livrables (`phasage/CorrectionApercu.tsx`, GEN-17).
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
 * phase), affiché sous les actions de l'onglet comme tout refus.
 *
 * Les intervenants sont nommés depuis HubSpot (HUB-03, MET-18), à défaut par leur identifiant. La
 * saisie est remise à zéro par le parent, qui donne au composant la version de l'analyse pour
 * clé : un refus laisse l'analyse intacte, et la saisie survit à la relecture qui le suit.
 */

import {
  Divider,
  Flex,
  LoadingButton,
  StepperInput,
  Text,
} from '@hubspot/ui-extensions';
import { useState } from 'react';

import type { JehIntervenant, RepartitionPhasage } from '../../api/types.ts';
import { entierOuNul, resteDePhase } from '../../corrections.ts';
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
      // Un champ vidé compte 0 : la somme de la phase reste lisible pendant la saisie.
      suivante[rangPhase][rangIntervenant] = entierOuNul(valeur) ?? 0;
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

      {/* En ligne : seul dans la colonne, le bouton en prendrait toute la largeur. */}
      <Flex direction="row">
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
    </Flex>
  );
}
