/**
 * Un contexte rédigé en langage naturel, avec lequel l'analyse est relancée (PHA-05) : le
 * fournisseur d'IA reprend le résultat conservé, corrections comprises, et le document à sa
 * lumière. Sert l'attente (`IssuesAttente` : ce que le document ne dit pas) comme l'aperçu d'une
 * analyse prête (ce qu'il faut y changer, plutôt que de tout reprendre champ par champ).
 *
 * Les contextes déjà transmis sont relus au-dessus du champ, pour qu'on sache ce qui a déjà été
 * demandé (PHA-07). Un texte écrit et pas encore envoyé retient « Appliquer le phasage » : il
 * serait perdu sans un mot.
 */

import {
  Button,
  Flex,
  LoadingButton,
  Text,
  TextArea,
} from '@hubspot/ui-extensions';
import { useState } from 'react';

import { TAILLE_MAX_CONTEXTE, type ContextePhasage } from '../../api/types.ts';
import { formaterHorodatage } from '../../format.ts';
import type { ActionPhasage } from '../../hooks/usePhasage.ts';
import {
  MOTIF_SAISIE_EN_COURS,
  useSaisieSignalee,
} from '../../hooks/useSaisies.ts';

interface ProprietesContexteAnalyse {
  contextes: ContextePhasage[];
  actionEnCours: ActionPhasage | null;
  /** L'issue que le serveur met en avant : son bouton est le seul en primaire. */
  principale: boolean;
  /** Libellé du bouton derrière lequel le champ se replie ; absent, il s'affiche d'emblée. */
  replie?: string;
  placeholder: string;
  /** Une correction ouverte : la relance remplacerait l'aperçu et la perdrait sans un mot. */
  retenu?: boolean;
  onCompleter: (texte: string) => void;
}

export function ContexteAnalyse({
  contextes,
  actionEnCours,
  principale,
  replie,
  placeholder,
  retenu = false,
  onCompleter,
}: ProprietesContexteAnalyse) {
  const [texte, setTexte] = useState('');
  const [deplie, setDeplie] = useState(false);
  const contexte = texte.trim();
  useSaisieSignalee('contexte', contexte !== '');

  const longueur = texte.length;
  const envoyable = contexte !== '' && longueur <= TAILLE_MAX_CONTEXTE;
  // Une action en vol fige les autres : elles porteraient sur un état en train de changer.
  const occupe = actionEnCours !== null;

  if (replie !== undefined && !deplie) {
    // Les boutons de ce bloc sont mis en ligne : seuls dans une colonne, ils en prendraient
    // toute la largeur.
    return (
      <Flex direction="row">
        <Button
          variant="secondary"
          size="sm"
          disabled={occupe}
          onClick={() => {
            setDeplie(true);
          }}
        >
          {replie}
        </Button>
      </Flex>
    );
  }

  return (
    <Flex direction="column" gap="extra-small">
      {contextes.length > 0 ? (
        <Flex direction="column" gap="flush">
          <Text variant="microcopy" format={{ fontWeight: 'demibold' }}>
            Déjà transmis à l’analyse
          </Text>
          {/* Un contexte peut compter quelques paragraphes : `Text` ne rend pas les sauts de
              ligne, d'où un `Text` par paragraphe, la date sur le premier. */}
          {contextes.flatMap((contexte, rang) =>
            contexte.texte.split(/\n\s*\n/).map((paragraphe, numero) => (
              <Text key={`${rang}-${numero}`} variant="microcopy">
                {numero === 0
                  ? `${formaterHorodatage(contexte.ajoute_le)} — ${paragraphe}`
                  : paragraphe}
              </Text>
            )),
          )}
        </Flex>
      ) : null}

      <TextArea
        label="Contexte complémentaire"
        name="contexte-phasage"
        rows={4}
        resize="vertical"
        maxLength={TAILLE_MAX_CONTEXTE}
        placeholder={placeholder}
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
      <Flex direction="row">
        <LoadingButton
          variant={principale ? 'primary' : 'secondary'}
          size="sm"
          disabled={occupe || !envoyable || retenu}
          loading={actionEnCours === 'completion'}
          onClick={() => {
            onCompleter(contexte);
          }}
        >
          Relancer l’analyse avec ce contexte
        </LoadingButton>
      </Flex>
      {retenu ? <Text variant="microcopy">{MOTIF_SAISIE_EN_COURS}</Text> : null}
    </Flex>
  );
}
