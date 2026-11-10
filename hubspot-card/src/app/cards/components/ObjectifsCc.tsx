/**
 * Les objectifs d'une convention cadre (GEN-20, §5.6) : un champ par objectif, chacun une puce du
 * document, qu'on ajoute ou retire. Un objectif tient sur une ligne : un retour à la ligne collé
 * devient une espace. Partagé par la fenêtre de génération (`generation/Demandes.tsx`) et la
 * correction de l'aperçu d'une analyse de CC (`phasage/CorrectionConventionCadre.tsx`).
 */

import { Button, Flex, Input } from '@hubspot/ui-extensions';
import { useRef, useState } from 'react';

import type { SyntheseApercu } from '../api/types.ts';

/** Nombre d'objectifs que le serveur accepte pour une convention cadre. */
export const OBJECTIFS_CC_MAXIMUM = 15;

/** Longueur d'un objectif que le serveur accepte. */
const LONGUEUR_MAX_OBJECTIF = 1000;

/** Un objectif en cours de saisie : `id` garde la ligne stable quand une autre est retirée. */
interface ObjectifSaisi {
  id: number;
  texte: string;
}

export interface SaisieObjectifs {
  objectifs: readonly ObjectifSaisi[];
  /** Les textes, sans espaces de bord, dans l'ordre de la saisie. */
  textes: string[];
  /** Chaque objectif est non vide et tient dans la borne du serveur. */
  valides: boolean;
  /** Nombre d'objectifs en deçà duquel « Retirer » disparaît. */
  minimum: number;
  modifier: (id: number, texte: string) => void;
  ajouter: () => void;
  retirer: (id: number) => void;
}

function invalide(texte: string): boolean {
  const net = texte.trim();
  return net === '' || net.length > LONGUEUR_MAX_OBJECTIF;
}

/** Les objectifs d'une synthèse, un par ligne du JSON — ceux que l'éditeur pré-remplit et que
 *  l'onglet Contenu et l'aperçu d'une analyse montrent. */
export function objectifsDe(synthese: SyntheseApercu): string[] {
  return (synthese.objectifs ?? '')
    .split('\n')
    .map((objectif) => objectif.trim())
    .filter((objectif) => objectif !== '');
}

/** Un retour à la ligne collé devient une espace : un objectif est une puce, sur une ligne. */
function surUneLigne(texte: string): string {
  return texte.replace(/[ \t]*[\r\n]+[ \t]*/g, ' ');
}

/**
 * Saisie des objectifs, pré-remplie avec `initiaux` — complétés de champs vides jusqu'au
 * `minimum`.
 */
export function useObjectifsCc(
  initiaux: readonly string[],
  minimum: number,
): SaisieObjectifs {
  const [objectifs, setObjectifs] = useState<ObjectifSaisi[]>(() =>
    [
      ...initiaux,
      ...Array.from(
        { length: Math.max(0, minimum - initiaux.length) },
        () => '',
      ),
    ].map((texte, id) => ({ id, texte })),
  );
  const prochainId = useRef(objectifs.length);
  const textes = objectifs.map((objectif) => objectif.texte.trim());
  return {
    objectifs,
    textes,
    valides: objectifs.every((objectif) => !invalide(objectif.texte)),
    minimum,
    modifier: (id, texte) => {
      setObjectifs((avant) =>
        avant.map((objectif) =>
          objectif.id === id
            ? { ...objectif, texte: surUneLigne(texte) }
            : objectif,
        ),
      );
    },
    ajouter: () => {
      const id = prochainId.current++;
      setObjectifs((avant) => [...avant, { id, texte: '' }]);
    },
    retirer: (id) => {
      setObjectifs((avant) => avant.filter((objectif) => objectif.id !== id));
    },
  };
}

/** Un champ par objectif, chacun avec « Retirer » tant que le minimum est dépassé. */
export function ChampsObjectifs({
  saisie,
  nom,
  occupe,
}: {
  saisie: SaisieObjectifs;
  /** Préfixe du `name` de chaque champ, propre au formulaire qui les porte. */
  nom: string;
  occupe: boolean;
}) {
  const retirable = saisie.objectifs.length > saisie.minimum;
  return (
    <>
      {saisie.objectifs.map((objectif, rang) => (
        <Flex key={objectif.id} direction="row" gap="small" align="end">
          <Input
            label={`Objectif ${rang + 1}`}
            name={`${nom}-objectif-${objectif.id}`}
            required
            value={objectif.texte}
            readOnly={occupe}
            error={invalide(objectif.texte)}
            validationMessage={
              objectif.texte.trim().length > LONGUEUR_MAX_OBJECTIF
                ? `${LONGUEUR_MAX_OBJECTIF} caractères au plus.`
                : undefined
            }
            onInput={(texte) => {
              saisie.modifier(objectif.id, texte);
            }}
          />
          {retirable ? (
            <Button
              size="sm"
              variant="secondary"
              disabled={occupe}
              onClick={() => {
                saisie.retirer(objectif.id);
              }}
            >
              Retirer
            </Button>
          ) : null}
        </Flex>
      ))}
    </>
  );
}

/** « Ajouter un objectif », absent une fois le nombre maximal atteint. */
export function BoutonAjouterObjectif({
  saisie,
  occupe,
}: {
  saisie: SaisieObjectifs;
  occupe: boolean;
}) {
  if (saisie.objectifs.length >= OBJECTIFS_CC_MAXIMUM) {
    return null;
  }
  return (
    <Button
      size="sm"
      variant="secondary"
      disabled={occupe}
      onClick={saisie.ajouter}
    >
      Ajouter un objectif
    </Button>
  );
}
