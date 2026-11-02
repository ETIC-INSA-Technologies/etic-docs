/**
 * Le contexte de l'étude, en langage naturel, avec lequel l'analyse est relancée (PHA-05) : le
 * fournisseur d'IA part de la fiche actuelle, corrections comprises, et la modifie à sa lumière.
 * Sert l'attente (`IssuesAttente` : ce que le document ne dit pas) comme l'aperçu d'une analyse
 * prête (ce qu'il faut y changer, plutôt que de tout reprendre champ par champ).
 *
 * Un seul contexte, commun à tous : le champ est pré-rempli avec celui de l'étude, repart de lui
 * quand il change, et ce qui est envoyé le remplace. Une modification pas encore envoyée retient
 * « Appliquer le phasage » : elle serait perdue sans un mot.
 */

import {
  Button,
  Flex,
  LoadingButton,
  Text,
  TextArea,
} from '@hubspot/ui-extensions';
import { useState } from 'react';

import { TAILLE_MAX_CONTEXTE } from '../../api/types.ts';
import type { ActionPhasage } from '../../hooks/usePhasage.ts';
import {
  MOTIF_SAISIE_EN_COURS,
  useSaisieSignalee,
} from '../../hooks/useSaisies.ts';

interface ProprietesContexteAnalyse {
  /** Le contexte de l'étude, qui pré-remplit le champ ; `null` sans contexte. */
  contexteEtude: string | null;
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
  contexteEtude,
  actionEnCours,
  principale,
  replie,
  placeholder,
  retenu = false,
  onCompleter,
}: ProprietesContexteAnalyse) {
  const enregistre = contexteEtude ?? '';
  const [texte, setTexte] = useState(enregistre);
  // Le contexte enregistré a changé (envoyé ici ou ailleurs) : le champ repart de lui. Une
  // saisie en cours survit à toute autre évolution de l'analyse.
  const [base, setBase] = useState(enregistre);
  if (base !== enregistre) {
    setBase(enregistre);
    setTexte(enregistre);
  }
  const [deplie, setDeplie] = useState(false);
  const contexte = texte.trim();
  useSaisieSignalee('contexte', contexte !== enregistre.trim());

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
      <TextArea
        label="Contexte de l’étude"
        name="contexte-phasage"
        value={texte}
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
