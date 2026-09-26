/**
 * Les trois issues d'une analyse bloquée (PHA-05), proposées telles quelles pour une analyse
 * `incomplete` (des manques) comme pour une analyse `en_attente` (un écart avec HubSpot) :
 *
 * 1. **revérifier** — la transaction a été corrigée dans HubSpot ; la cohérence est recontrôlée
 *    sur le résultat conservé, sans le moindre appel au fournisseur d'IA ;
 * 2. **compléter** — l'utilisateur écrit ce que le document ne dit pas, en 1000 caractères au
 *    plus ; le fournisseur reprend le résultat et le document à la lumière de ce texte ;
 * 3. **reprendre de zéro** — un nouveau PDF ; l'analyse en cours est abandonnée.
 *
 * Aucune n'est cachée selon l'état : c'est l'utilisateur qui sait ce qui bloque, et le serveur
 * refuse ce qui n'a pas lieu d'être. Toutes sont des écritures (AUTH-06) : un `eticdocs.read`
 * ne voit pas ce bloc, et une incohérence ouverte le désactive (§5.1.1).
 *
 * Le texte déjà envoyé n'est pas perdu : les contextes précédents sont relus au-dessus du champ,
 * pour qu'on sache ce qui a déjà été demandé (PHA-07).
 */

import {
  Divider,
  Flex,
  LoadingButton,
  Text,
  TextArea,
} from '@hubspot/ui-extensions';
import { useState } from 'react';

import { TAILLE_MAX_CONTEXTE, type ContextePhasage } from '../../api/types.ts';
import type { ActionPhasage } from '../../hooks/usePhasage.ts';
import { formaterHorodatage } from '../../format.ts';
import { BoutonReprise } from './BoutonReprise.tsx';

interface ProprietesIssuesAttente {
  contextes: ContextePhasage[];
  actionEnCours: ActionPhasage | null;
  onReverifier: () => void;
  onCompleter: (texte: string) => void;
  onReprendre: () => void;
}

export function IssuesAttente({
  contextes,
  actionEnCours,
  onReverifier,
  onCompleter,
  onReprendre,
}: ProprietesIssuesAttente) {
  const [texte, setTexte] = useState('');

  const longueur = texte.length;
  const envoyable = texte.trim().length > 0 && longueur <= TAILLE_MAX_CONTEXTE;
  // Une action en vol fige les deux autres : elles porteraient sur un état en train de changer.
  const occupe = actionEnCours !== null;

  return (
    <Flex direction="column" gap="small">
      <Divider size="extra-small" />

      <Flex direction="column" gap="extra-small">
        <Text format={{ fontWeight: 'demibold' }}>
          Comment débloquer l’analyse
        </Text>
        <Text variant="microcopy">
          Le travail déjà fait est conservé dans les trois cas.
        </Text>
      </Flex>

      <Flex direction="column" gap="flush">
        <LoadingButton
          variant="primary"
          size="sm"
          disabled={occupe}
          loading={actionEnCours === 'reverification'}
          onClick={onReverifier}
        >
          Revérifier après correction dans HubSpot
        </LoadingButton>
        <Text variant="microcopy">
          Recontrôle le résultat déjà obtenu. Aucun nouvel appel à l’analyse
          automatique.
        </Text>
      </Flex>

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
                {contexte.ajoute_le
                  ? `${formaterHorodatage(contexte.ajoute_le)} — `
                  : ''}
                {contexte.texte}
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
          variant="secondary"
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

      <BoutonReprise actionEnCours={actionEnCours} onReprendre={onReprendre} />
    </Flex>
  );
}
