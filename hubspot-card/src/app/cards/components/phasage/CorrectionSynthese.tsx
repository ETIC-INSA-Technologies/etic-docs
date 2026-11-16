/**
 * La synthèse d'une analyse, corrigée dans son aperçu sans appel à l'IA (PHA-10) : description,
 * objectifs et limites, remplacés en entier — un champ vidé l'efface. Sert aussi l'onglet
 * Contenu, une fois l'analyse appliquée ; la fenêtre de génération ne la porte pas.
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

export function CorrectionSynthese({
  synthese,
  avertissement = 'Rien n’est appliqué à l’étude avant la confirmation.',
  enregistrement,
  occupe,
  onEnregistrer,
  onAnnuler,
}: {
  /** La synthèse en place : celle du résultat, de l'aperçu d'une analyse prête, ou du JSON
   *  d'étude (onglet Contenu). */
  synthese: SyntheseCorrigee;
  /** L'avertissement bref qui précède l'enregistrement. */
  avertissement?: string;
  enregistrement: boolean;
  occupe: boolean;
  onEnregistrer: (synthese: SyntheseCorrigee) => void;
  onAnnuler: () => void;
}) {
  const [saisie, setSaisie] = useState<Record<keyof SyntheseCorrigee, string>>({
    description: synthese.description ?? '',
    objectifs: synthese.objectifs ?? '',
    limites: synthese.limites ?? '',
  });
  return (
    <Flex direction="column" gap="small">
      {CHAMPS.map(({ cle, libelle }) => (
        <TextArea
          key={cle}
          label={libelle}
          name={`synthese-${cle}`}
          value={saisie[cle]}
          rows={3}
          readOnly={occupe}
          onInput={(texte) => {
            setSaisie((avant) => ({ ...avant, [cle]: texte }));
          }}
        />
      ))}
      <Text variant="microcopy">{avertissement}</Text>
      <Flex direction="row" gap="small">
        <LoadingButton
          size="sm"
          variant="primary"
          loading={enregistrement}
          disabled={occupe}
          onClick={() => {
            onEnregistrer({
              description: saisie.description.trim() || null,
              objectifs: saisie.objectifs.trim() || null,
              limites: saisie.limites.trim() || null,
            });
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
