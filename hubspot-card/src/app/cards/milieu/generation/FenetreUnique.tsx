/**
 * Une seule génération pour toute la carte d'étude (HUB-08, HUB-09, §15.14) : un `useGeneration`,
 * ouvert avec la cible de son déclencheur — l'étude, un intervenant, un livrable ou le document
 * d'origine d'un avenant.
 *
 * Le SDK n'ouvre une fenêtre que par l'`overlay` d'un bouton : chaque déclencheur porte donc la
 * sienne, sous un identifiant propre. Seule la copie ouverte a un corps (`fermee`) ; toutes
 * partagent l'état de la même génération. La cible est fixée à l'**ouverture** de la fenêtre, puis
 * la simulation part une fois les options du hook à jour : un type imposé — l'avenant, ou le seul
 * type proposé (RM, PVFR) — est simulé sans liste à parcourir.
 *
 * Un taux de rétribution manquant mène à l'onglet Intervenants, où il se règle (GEN-08) — quand
 * ce réglage y est offert : une incohérence qui ne ferme que les écritures en place le retire.
 */

import { Button, Dropdown, useExtensionActions } from '@hubspot/ui-extensions';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react';

import type {
  Destination,
  DonneeManquante,
  TypeGenerable,
} from '../../api/types.ts';
import { FenetreGeneration } from '../../components/generation/FenetreGeneration.tsx';
import { useEtude } from '../../contexte/ContexteEtude.tsx';
import type { EmplacementOnglet } from '../../extension.ts';
import { useGeneration } from '../../hooks/useGeneration.ts';

/** Ce qu'un déclencheur fixe de la génération qu'il ouvre. */
export interface CibleFenetre {
  /** Unique par déclencheur : nomme sa fenêtre. */
  cle: string;
  titre: string;
  /** Types proposés dans la liste ; vide quand le type est imposé. */
  typesProposables: TypeGenerable[];
  typeImpose?: number;
  hubspotContactId: string | null;
  livrableId: string | null;
  documentParentId: number | null;
}

/**
 * Cible d'un déclencheur qui propose `types` : un seul type est imposé, sans liste à un seul
 * choix. `titre` nomme le document de la fenêtre (« Nouveau document » ou le libellé du type).
 */
export type BaseCible = Omit<
  CibleFenetre,
  'typesProposables' | 'typeImpose' | 'titre'
> & {
  /** Complément du titre : le nom de l'intervenant ou du livrable. */
  pour?: string;
};

function cibleDepuisTypes(
  base: BaseCible,
  types: TypeGenerable[],
): CibleFenetre {
  const { pour, ...cible } = base;
  const seul = types.length === 1 ? types[0] : undefined;
  const nom = seul ? seul.libelle : 'Nouveau document';
  return {
    ...cible,
    titre: pour ? `${nom} — ${pour}` : nom,
    typesProposables: seul ? [] : types,
    typeImpose: seul?.id,
  };
}

/** Libellé du bouton qui ouvre la génération : le code du type quand il n'y en a qu'un. */
function libelleNouveau(types: TypeGenerable[]): string {
  return types.length === 1
    ? `Nouveau ${types[0].code_affiche}`
    : 'Nouveau document';
}

export const idFenetre = (cible: CibleFenetre) =>
  `etic-docs-generation-${cible.cle}`;

type FenetrePour = (cible: CibleFenetre) => ReactNode;

const ContexteFenetre = createContext<FenetrePour | null>(null);

/** Une ouverture de fenêtre : un objet neuf à chacune, que son identité suffit à distinguer. */
interface Ouverture {
  cible: CibleFenetre;
}

export function FournisseurFenetreGeneration({
  onAller,
  children,
}: {
  /**
   * Mène à l'onglet où une donnée manquante se corrige (`destination` : l'analyse, la synthèse,
   * les taux) ; `null` pour un onglet qui n'y offre pas la correction : le bouton n'est alors
   * pas proposé.
   */
  onAller: (onglet: Destination['onglet']) => (() => void) | null;
  children: ReactNode;
}) {
  const {
    hubspotDealId,
    appliquerContexte,
    rafraichirContexte,
    nomsIntervenants,
  } = useEtude();
  const { closeOverlay } = useExtensionActions<EmplacementOnglet>();
  const [ouverte, setOuverte] = useState<Ouverture | null>(null);
  /** La dernière ouverture traitée : la simulation ne part qu'une fois par ouverture. */
  const traitee = useRef<Ouverture | null>(null);

  const generation = useGeneration(hubspotDealId, {
    hubspotContactId: ouverte?.cible.hubspotContactId ?? null,
    livrableId: ouverte?.cible.livrableId ?? null,
    documentParentId: ouverte?.cible.documentParentId ?? null,
    onContexte: appliquerContexte,
  });

  // La fenêtre ouverte vient de fixer sa cible : la génération repart de zéro, avec les options de
  // cette cible, et simule aussitôt un type imposé.
  const { reinitialiser, choisirType } = generation;
  useEffect(() => {
    if (ouverte === null || traitee.current === ouverte) {
      return;
    }
    traitee.current = ouverte;
    reinitialiser();
    if (ouverte.cible.typeImpose !== undefined) {
      choisirType(ouverte.cible.typeImpose);
    }
  }, [ouverte, reinitialiser, choisirType]);

  // La fenêtre se referme : l'onglet où corriger est dessous.
  const actionDonneeManquante = useCallback(
    (manquante: DonneeManquante) => {
      const destination = manquante.destination;
      const aller = destination ? onAller(destination.onglet) : null;
      if (destination === null || aller === null || ouverte === null) {
        return null;
      }
      return (
        <Button
          variant="secondary"
          size="xs"
          testId="aller-donnee-manquante"
          onClick={() => {
            closeOverlay(idFenetre(ouverte.cible));
            aller();
          }}
        >
          {destination.libelle}
        </Button>
      );
    },
    [closeOverlay, onAller, ouverte],
  );

  const fenetrePour = useCallback<FenetrePour>(
    (cible) => (
      <FenetreGeneration
        generation={generation}
        idFenetre={idFenetre(cible)}
        titreFenetre={cible.titre}
        typesProposables={cible.typesProposables}
        typeImpose={cible.typeImpose}
        nomsIntervenants={nomsIntervenants}
        onRafraichirContexte={rafraichirContexte}
        onOuverture={() => {
          setOuverte({ cible });
        }}
        onFermeture={() => {
          setOuverte(null);
        }}
        fermee={ouverte?.cible.cle !== cible.cle}
        actionDonneeManquante={actionDonneeManquante}
      />
    ),
    [
      actionDonneeManquante,
      generation,
      nomsIntervenants,
      ouverte,
      rafraichirContexte,
    ],
  );

  return (
    <ContexteFenetre.Provider value={fenetrePour}>
      {children}
    </ContexteFenetre.Provider>
  );
}

/** La fenêtre de génération d'une cible, à passer en `overlay` de son déclencheur. */
export function useFenetreGeneration(): FenetrePour {
  const fenetrePour = useContext(ContexteFenetre);
  if (fenetrePour === null) {
    throw new Error(
      'useFenetreGeneration() appelé hors d’un <FournisseurFenetreGeneration>.',
    );
  }
  return fenetrePour;
}

/** Bouton « Nouveau … » d'une ligne ou d'un onglet : rien sans type à proposer. */
export function BoutonNouveauDocument({
  types,
  cible,
  testId,
}: {
  types: TypeGenerable[];
  cible: BaseCible;
  testId?: string;
}) {
  const fenetrePour = useFenetreGeneration();
  if (types.length === 0) {
    return null;
  }
  return (
    <Button
      variant="secondary"
      size="sm"
      testId={testId}
      overlay={fenetrePour(cibleDepuisTypes(cible, types))}
    >
      {libelleNouveau(types)}
    </Button>
  );
}

/** La même génération, en entrée d'un menu « … » de ligne : rien sans type à proposer. */
export function MenuNouveauDocument({
  types,
  cible,
  testId,
}: {
  types: TypeGenerable[];
  cible: BaseCible;
  testId?: string;
}) {
  const fenetrePour = useFenetreGeneration();
  if (types.length === 0) {
    return null;
  }
  return (
    <Dropdown buttonText="…" buttonSize="xs" variant="transparent">
      <Dropdown.ButtonItem
        testId={testId}
        overlay={fenetrePour(cibleDepuisTypes(cible, types))}
      >
        {libelleNouveau(types)}
      </Dropdown.ButtonItem>
    </Dropdown>
  );
}
