/**
 * La synthèse d'une analyse, corrigée dans son aperçu sans appel à l'IA (PHA-10) : description,
 * objectifs et limites, remplacés en entier — un champ vidé l'efface. Ses champs
 * (`ChampsSynthese`) servent aussi l'éditeur de l'onglet Contenu, qui la corrige avec les listes ;
 * la fenêtre de génération ne la porte pas.
 */

import {
  Button,
  Flex,
  LoadingButton,
  Text,
  TextArea,
} from '@hubspot/ui-extensions';
import { useState } from 'react';

import type { SyntheseCorrigee } from '../../api/client.ts';

const CHAMPS: readonly { cle: keyof SyntheseCorrigee; libelle: string }[] = [
  { cle: 'description', libelle: 'Description' },
  { cle: 'objectifs', libelle: 'Objectifs' },
  { cle: 'limites', libelle: 'Limites' },
];

/** La saisie des trois champs : du texte, vide pour un champ absent. */
export type SyntheseSaisie = Record<keyof SyntheseCorrigee, string>;

export function saisieSynthese(synthese: SyntheseCorrigee): SyntheseSaisie {
  return {
    description: synthese.description ?? '',
    objectifs: synthese.objectifs ?? '',
    limites: synthese.limites ?? '',
  };
}

/** Ce qui s'envoie : un champ vide ou blanc efface le texte. */
export function syntheseSaisie(saisie: SyntheseSaisie): SyntheseCorrigee {
  return {
    description: saisie.description.trim() || null,
    objectifs: saisie.objectifs.trim() || null,
    limites: saisie.limites.trim() || null,
  };
}

/** Les trois champs de la synthèse, sans bouton : à l'appelant d'enregistrer. */
export function ChampsSynthese({
  saisie,
  occupe,
  onModifier,
}: {
  saisie: SyntheseSaisie;
  occupe: boolean;
  /** Reçoit une mise à jour, pas une valeur : deux frappes rapprochées ne s'écrasent pas. */
  onModifier: (maj: (avant: SyntheseSaisie) => SyntheseSaisie) => void;
}) {
  return (
    <>
      {CHAMPS.map(({ cle, libelle }) => (
        <TextArea
          key={cle}
          label={libelle}
          name={`synthese-${cle}`}
          value={saisie[cle]}
          rows={3}
          readOnly={occupe}
          onInput={(texte) => {
            onModifier((avant) => ({ ...avant, [cle]: texte }));
          }}
        />
      ))}
    </>
  );
}

export function CorrectionSynthese({
  synthese,
  avertissement = 'Rien n’est appliqué à l’étude avant la confirmation.',
  enregistrement,
  occupe,
  onEnregistrer,
  onAnnuler,
}: {
  /** La synthèse en place : celle du résultat ou de l'aperçu d'une analyse prête. */
  synthese: SyntheseCorrigee;
  /** L'avertissement bref qui précède l'enregistrement. */
  avertissement?: string;
  enregistrement: boolean;
  occupe: boolean;
  onEnregistrer: (synthese: SyntheseCorrigee) => void;
  onAnnuler: () => void;
}) {
  const [saisie, setSaisie] = useState(() => saisieSynthese(synthese));
  return (
    <Flex direction="column" gap="small">
      <ChampsSynthese saisie={saisie} occupe={occupe} onModifier={setSaisie} />
      <Text variant="microcopy">{avertissement}</Text>
      <Flex direction="row" gap="small">
        <LoadingButton
          size="sm"
          variant="primary"
          loading={enregistrement}
          disabled={occupe}
          onClick={() => {
            onEnregistrer(syntheseSaisie(saisie));
          }}
        >
          Enregistrer
        </LoadingButton>
        <Button
          size="sm"
          variant="secondary"
          disabled={occupe}
          onClick={onAnnuler}
        >
          Annuler
        </Button>
      </Flex>
    </Flex>
  );
}
