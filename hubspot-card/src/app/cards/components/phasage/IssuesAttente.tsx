/**
 * Les issues d'une analyse bloquée (PHA-05), proposées telles quelles pour une analyse
 * `incomplete` (des manques) comme pour une analyse `en_attente` (un écart avec HubSpot) :
 *
 * 1. **revérifier** — la transaction a été corrigée dans HubSpot (prix du JEH, contacts
 *    « Intervenant.e ») ; la cohérence est recontrôlée sur le résultat conservé, sans le moindre
 *    appel au fournisseur d'IA ;
 * 2. **compléter** — l'utilisateur écrit ce que le document ne dit pas, en 1000 caractères au
 *    plus ; le fournisseur reprend le résultat et le document à la lumière de ce texte ;
 * 3. **reprendre de zéro** — un nouveau PDF ; l'analyse en cours est abandonnée ;
 * 4. **répartir** — seulement quand la transaction a plusieurs intervenants : l'utilisateur
 *    saisit les JEH de chaque phase pour chacun (`RepartitionJeh`), puis la cohérence est
 *    recontrôlée sans appel à l'IA. Proposée en tête : c'est la saisie qu'on attend de lui.
 *
 * Aucune n'est retirée selon l'état : c'est l'utilisateur qui sait ce qui bloque, et le serveur
 * refuse ce qui n'a pas lieu d'être. Mais le serveur désigne celles qui lèvent l'attente
 * (`issues`, la principale d'abord) : la principale porte le seul bouton mis en avant, et le
 * champ de contexte, quand rien ne l'appelle (un intervenant à associer dans HubSpot, par
 * exemple), se replie derrière un bouton secondaire plutôt que d'occuper le panneau. Toutes
 * sont des écritures (AUTH-06) : un `eticdocs.read` ne voit pas ce bloc, et une incohérence
 * ouverte le désactive (§5.1.1).
 *
 * Le texte déjà envoyé n'est pas perdu : les contextes précédents sont relus au-dessus du champ,
 * pour qu'on sache ce qui a déjà été demandé (PHA-07).
 */

import {
  Button,
  Divider,
  Flex,
  LoadingButton,
  Text,
  TextArea,
} from '@hubspot/ui-extensions';
import { useState } from 'react';

import {
  TAILLE_MAX_CONTEXTE,
  type ContextePhasage,
  type IssueAnalyse,
  type JehIntervenant,
  type RepartitionPhasage,
} from '../../api/types.ts';
import type { ActionPhasage } from '../../hooks/usePhasage.ts';
import { formaterHorodatage } from '../../format.ts';
import { BoutonReprise } from './BoutonReprise.tsx';
import { RepartitionJeh } from './RepartitionJeh.tsx';

interface ProprietesIssuesAttente {
  /** Issues qui lèvent l'attente, la principale d'abord — choisies par le serveur. */
  issues: IssueAnalyse[];
  contextes: ContextePhasage[];
  /** Saisie de la répartition des JEH ; `null` : un seul intervenant, rien à saisir. */
  repartition: RepartitionPhasage | null;
  /** Version de l'analyse servie : une nouvelle version remet la saisie à son pré-remplissage. */
  versionAnalyse: string;
  /** Noms lus dans HubSpot, par identifiant de contact (HUB-03). */
  nomsIntervenants: ReadonlyMap<string, string>;
  actionEnCours: ActionPhasage | null;
  onReverifier: () => void;
  onRepartir: (repartition: JehIntervenant[][]) => void;
  onCompleter: (texte: string) => void;
  onReprendre: () => void;
}

export function IssuesAttente({
  issues,
  contextes,
  repartition,
  versionAnalyse,
  nomsIntervenants,
  actionEnCours,
  onReverifier,
  onRepartir,
  onCompleter,
  onReprendre,
}: ProprietesIssuesAttente) {
  const [texte, setTexte] = useState('');
  const [contexteDeplie, setContexteDeplie] = useState(false);
  // Le champ s'ouvre de lui-même quand le document est en cause, ou pour relire un contexte
  // déjà transmis.
  const contexteOuvert =
    contexteDeplie || contextes.length > 0 || issues.includes('completer');

  const longueur = texte.length;
  const envoyable = texte.trim().length > 0 && longueur <= TAILLE_MAX_CONTEXTE;
  // Une action en vol fige les autres : elles porteraient sur un état en train de changer.
  const occupe = actionEnCours !== null;
  const principale = issues[0];

  return (
    <Flex direction="column" gap="small">
      <Divider size="extra-small" />

      <Text format={{ fontWeight: 'demibold' }}>
        Comment débloquer l’analyse
      </Text>

      {repartition ? (
        <RepartitionJeh
          key={versionAnalyse}
          repartition={repartition}
          nomsIntervenants={nomsIntervenants}
          actionEnCours={actionEnCours}
          onRepartir={onRepartir}
          principale={principale === 'repartir'}
        />
      ) : null}

      <LoadingButton
        variant={principale === 'reverifier' ? 'primary' : 'secondary'}
        size="sm"
        disabled={occupe}
        loading={actionEnCours === 'reverification'}
        onClick={onReverifier}
      >
        Revérifier après correction dans HubSpot
      </LoadingButton>

      {contexteOuvert ? (
        <Flex direction="column" gap="extra-small">
          {contextes.length > 0 ? (
            <Flex direction="column" gap="flush">
              <Text variant="microcopy" format={{ fontWeight: 'demibold' }}>
                Déjà transmis à l’analyse
              </Text>
              {contextes.map((contexte, rang) => (
                <Text
                  key={`${rang}-${contexte.texte.slice(0, 16)}`}
                  variant="microcopy"
                >
                  {`${formaterHorodatage(contexte.ajoute_le)} — ${contexte.texte}`}
                </Text>
              ))}
            </Flex>
          ) : null}

          <TextArea
            label="Contexte complémentaire"
            name="contexte-phasage"
            rows={4}
            resize="vertical"
            maxLength={TAILLE_MAX_CONTEXTE}
            placeholder="Ce que le document ne dit pas, ou ce qu’il faut corriger dans ce qui en a été lu."
            description={`${longueur} / ${TAILLE_MAX_CONTEXTE} caractères`}
            error={longueur > TAILLE_MAX_CONTEXTE}
            validationMessage={
              longueur > TAILLE_MAX_CONTEXTE
                ? `Le contexte est limité à ${TAILLE_MAX_CONTEXTE} caractères.`
                : undefined
            }
            // `onInput` tient le compteur à jour à la frappe ; `onChange` rattrape un collage ou
            // une validation au clavier, que le SDK ne remonte qu'à la sortie du champ.
            onInput={setTexte}
            onChange={setTexte}
          />
          <LoadingButton
            variant={principale === 'completer' ? 'primary' : 'secondary'}
            size="sm"
            disabled={occupe || !envoyable}
            loading={actionEnCours === 'completion'}
            onClick={() => {
              onCompleter(texte.trim());
            }}
          >
            Relancer l’analyse avec ce contexte
          </LoadingButton>
        </Flex>
      ) : (
        <Button
          variant="secondary"
          size="sm"
          disabled={occupe}
          onClick={() => {
            setContexteDeplie(true);
          }}
        >
          Corriger ce que l’analyse a lu du document
        </Button>
      )}

      <BoutonReprise actionEnCours={actionEnCours} onReprendre={onReprendre} />
    </Flex>
  );
}
