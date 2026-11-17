/**
 * L'aperçu de l'analyse d'une convention cadre se corrige avant sa confirmation (§5.6) : la
 * description, les objectifs — un champ par objectif, sur une ligne, comme la fenêtre de
 * génération (`ObjectifsCc.tsx`) — et le type de client. La correction part entière ; une
 * description ou des objectifs laissés vides se saisiront à la génération.
 *
 * Même conduite que `CorrectionApercu.tsx` : rien n'est écrit au JSON d'étude, l'analyse servie
 * en retour porte l'aperçu corrigé. Le parent donne la version de l'analyse pour clé : une
 * correction enregistrée referme l'éditeur, un refus le laisse ouvert avec la saisie.
 */

import {
  Button,
  Divider,
  Flex,
  LoadingButton,
  Select,
  Text,
  TextArea,
} from '@hubspot/ui-extensions';
import { useState } from 'react';

import type { CorrectionAnalyseEnvoyee } from '../../api/client.ts';
import type { ApercuPhasage, TypeClient } from '../../api/types.ts';
import type { ActionPhasage } from '../../hooks/usePhasage.ts';
import { useSaisieSignalee } from '../../hooks/useSaisies.ts';
import { libelleTypeClient, OPTIONS_TYPE_CLIENT } from '../BlocsContenu.tsx';
import {
  BoutonAjouterObjectif,
  ChampsObjectifs,
  objectifsDe,
  useObjectifsCc,
} from '../ObjectifsCc.tsx';

/** Longueur d'une description que le serveur accepte. */
const LONGUEUR_MAX_DESCRIPTION = 20_000;

/** Option « non précisé » du type de client : le `Select` du SDK ne prend pas `null`. */
const NON_PRECISE = 'non_precise';

const OPTIONS_CLIENT = [
  ...OPTIONS_TYPE_CLIENT,
  { label: libelleTypeClient(null), value: NON_PRECISE },
];

function typeClientDe(valeur: unknown): TypeClient | null {
  return (
    OPTIONS_TYPE_CLIENT.find((option) => option.value === valeur)?.value ?? null
  );
}

interface ProprietesCorrection {
  apercu: ApercuPhasage;
  actionEnCours: ActionPhasage | null;
  onCorriger: (corrections: CorrectionAnalyseEnvoyee) => void;
}

/** L'éditeur ouvert — par « Corriger la synthèse… » comme par une ligne « À compléter » de la
 *  synthèse d'une CC (`ACompleter`). */
export function EditeurConventionCadre({
  apercu,
  actionEnCours,
  onCorriger,
  onAnnuler,
}: ProprietesCorrection & { onAnnuler: () => void }) {
  const occupe = actionEnCours !== null;
  const [description, setDescription] = useState(
    apercu.synthese.description ?? '',
  );
  const objectifs = useObjectifsCc(objectifsDe(apercu.synthese), 0);
  const [typeClient, setTypeClient] = useState<TypeClient | null>(
    apercu.type_client ?? null,
  );
  const valide =
    description.trim().length <= LONGUEUR_MAX_DESCRIPTION && objectifs.valides;

  return (
    <Flex direction="column" gap="small">
      <TextArea
        label="Description"
        name="correction-cc-description"
        value={description}
        rows={4}
        maxLength={LONGUEUR_MAX_DESCRIPTION}
        readOnly={occupe}
        onInput={setDescription}
      />
      <ChampsObjectifs saisie={objectifs} nom="correction-cc" occupe={occupe} />
      {objectifs.objectifs.length === 0 ? (
        <Text variant="microcopy">Aucun objectif.</Text>
      ) : null}
      <Flex direction="row">
        <BoutonAjouterObjectif saisie={objectifs} occupe={occupe} />
      </Flex>
      <Select
        label="Client"
        name="correction-cc-type-client"
        value={typeClient ?? NON_PRECISE}
        readOnly={occupe}
        options={OPTIONS_CLIENT}
        onChange={(valeur) => {
          setTypeClient(typeClientDe(valeur));
        }}
      />

      <Divider distance="flush" />
      <Flex direction="column" gap="small">
        <Text variant="microcopy">
          Rien n’est écrit au JSON d’étude avant la confirmation.
        </Text>
        <Flex direction="row" gap="small" wrap="wrap">
          <LoadingButton
            variant="primary"
            size="sm"
            testId="corriger-convention-cadre"
            disabled={occupe || !valide}
            loading={actionEnCours === 'correction'}
            onClick={() => {
              const net = description.trim();
              onCorriger({
                convention_cadre: {
                  description: net === '' ? null : net,
                  objectifs: objectifs.textes,
                  type_client: typeClient,
                },
              });
            }}
          >
            Corriger l’aperçu
          </LoadingButton>
          <Button
            variant="secondary"
            size="sm"
            disabled={occupe}
            onClick={onAnnuler}
          >
            Annuler
          </Button>
        </Flex>
      </Flex>
    </Flex>
  );
}

export function CorrectionConventionCadre(props: ProprietesCorrection) {
  const [ouverte, setOuverte] = useState(false);
  // Ouverte, la correction retient « Appliquer » : la saisie serait perdue sans un mot.
  useSaisieSignalee('correction', ouverte);

  if (!ouverte) {
    // Dans une ligne : seul dans la colonne de l'onglet, le bouton en prendrait toute la largeur.
    return (
      <Flex direction="row">
        <Button
          variant="secondary"
          size="sm"
          disabled={props.actionEnCours !== null}
          onClick={() => {
            setOuverte(true);
          }}
        >
          Corriger la synthèse et le type de client
        </Button>
      </Flex>
    );
  }

  return (
    <EditeurConventionCadre
      {...props}
      onAnnuler={() => {
        setOuverte(false);
      }}
    />
  );
}
