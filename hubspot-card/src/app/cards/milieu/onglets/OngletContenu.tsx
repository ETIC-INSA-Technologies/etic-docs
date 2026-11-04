/**
 * Onglet « Contenu » de la carte d'étude : ce que l'étude porte **en vigueur** — phases,
 * livrables, éléments à fournir par le client, synthèse —, en lecture seule.
 *
 * Même présentation que l'aperçu d'une analyse (`BlocsContenu.tsx`) : les totaux en tags, puis
 * un bloc dépliable fermé par liste, pour que l'onglet reste court. Les intervenants et leurs
 * JEH sont dans leur onglet, les PVFR des livrables dans l'onglet Documents. L'onglet n'existe
 * pas pour une convention cadre, qui n'a pas de phases.
 */

import { Button, Flex, LoadingSpinner } from '@hubspot/ui-extensions';

import { AlerteErreur } from '../../components/erreurs.tsx';
import { EtatVide } from '../../components/EtatVide.tsx';
import { BlocsContenu, TotauxContenu } from '../../components/BlocsContenu.tsx';
import { useEtude } from '../../contexte/ContexteEtude.tsx';
import type { EtatContenu } from '../../hooks/useContenu.ts';

export function OngletContenu({ contenu }: { contenu: EtatContenu }) {
  const { nomsIntervenants } = useEtude();
  const lu = contenu.contenu;
  // `undefined` : rien de lu encore ; `null` : pas de JSON — vide, comme un JSON sans phasage.
  const affiche =
    lu &&
    (lu.phases.length > 0 ||
      lu.livrables.length > 0 ||
      lu.elements_client.length > 0 ||
      lu.synthese.description ||
      lu.synthese.objectifs ||
      lu.synthese.limites)
      ? lu
      : null;

  return (
    <Flex direction="column" gap="extra-small">
      {contenu.erreur ? <AlerteErreur erreur={contenu.erreur} /> : null}
      {/* Sans contenu lu, l'échec est celui de la première lecture : la relancer. */}
      {contenu.erreur && lu === undefined ? (
        <Flex direction="row">
          <Button
            variant="secondary"
            size="sm"
            testId="relire-contenu"
            onClick={contenu.relire}
          >
            Réessayer
          </Button>
        </Flex>
      ) : null}

      {contenu.chargement ? (
        <LoadingSpinner
          label="Lecture du contenu…"
          size="extra-small"
          showLabel
        />
      ) : null}

      {affiche ? (
        <>
          <TotauxContenu contenu={affiche} />
          <BlocsContenu contenu={affiche} nomsIntervenants={nomsIntervenants} />
        </>
      ) : lu !== undefined ? (
        <EtatVide
          image="task"
          message="Aucune phase, aucun livrable : aucune analyse n’a encore été appliquée."
        />
      ) : null}
    </Flex>
  );
}
