/**
 * Onglet « Analyse » de la carte d'étude (HUB-07, §5.6) : tout le parcours dans l'onglet — dépôt (AUTH-09), suivi de l'analyse (PHA-03), manques et écarts (PHA-02, PHA-04),
 * issues de l'attente (PHA-05), aperçu et application (PHA-06).
 *
 * Une étape (`StepIndicator`) situe l'analyse : Dépôt → Analyse → À vérifier → Appliqué. Le suivi
 * tourne dans `usePhasage`, monté par la carte : l'onglet peut être quitté pendant l'analyse.
 *
 * Les actions suivent `phasageOuvert` : un phasage incohérent seul les laisse ouvertes, c'est en
 * le reprenant qu'on le corrige (MET-10). Sans droit d'écriture, l'état et l'aperçu restent
 * lisibles, sans bouton.
 *
 * Une convention cadre, qui n'a pas de phases, suit un parcours réduit (§5.6) : sa CC seule se
 * dépose ou s'analyse, l'aperçu n'en montre que la synthèse et le type de client, et sa
 * correction a son propre éditeur (`CorrectionConventionCadre`). Rien n'y bloque : ni écart, ni
 * manque bloquant.
 */

import {
  Alert,
  Button,
  Divider,
  Flex,
  LoadingButton,
  LoadingSpinner,
  StatusTag,
  StepIndicator,
  Text,
} from '@hubspot/ui-extensions';

import {
  ERREUR_ANALYSE_HUBSPOT_INDISPONIBLE,
  ETAT_ANALYSE_APPLIQUEE,
  ETAT_ANALYSE_ECHOUEE,
  ETAT_ANALYSE_EN_ATTENTE,
  ETAT_ANALYSE_EN_COURS,
  ETAT_ANALYSE_INCOMPLETE,
  ETAT_ANALYSE_PRETE,
  type AnalysePhasage,
} from '../../api/types.ts';
import { AlerteErreur } from '../../components/erreurs.tsx';
import {
  ApercuPhasage,
  AvisPrixJehDefaut,
} from '../../components/phasage/ApercuPhasage.tsx';
import { BoutonReprise } from '../../components/phasage/BoutonReprise.tsx';
import { ContexteAnalyse } from '../../components/phasage/ContexteAnalyse.tsx';
import { CorrectionApercu } from '../../components/phasage/CorrectionApercu.tsx';
import { CorrectionConventionCadre } from '../../components/phasage/CorrectionConventionCadre.tsx';
import { EcartsPhasage } from '../../components/phasage/EcartsPhasage.tsx';
import { FichierPhasage } from '../../components/phasage/FichierPhasage.tsx';
import { IssuesAttente } from '../../components/phasage/IssuesAttente.tsx';
import { ACompleter } from '../../components/phasage/ACompleter.tsx';
import {
  CeQuiChange,
  MisAJourHubSpot,
} from '../../components/phasage/ChangementsApercu.tsx';
import { DocumentsAnalysables } from '../../components/phasage/DocumentsAnalysables.tsx';
import { ResultatIncomplet } from '../../components/phasage/ResultatIncomplet.tsx';
import { useEtude } from '../../contexte/ContexteEtude.tsx';
import { formaterDuree, formaterHorodatage } from '../../format.ts';
import type { EtatPhasageCarte } from '../../hooks/usePhasage.ts';
import {
  MOTIF_SAISIE_EN_COURS,
  SaisiesContext,
  useSaisies,
} from '../../hooks/useSaisies.ts';
import { type ParcoursAnalyse, varianteEtatAnalyse } from '../../phasage.ts';
import { EtatVide } from '../../components/EtatVide.tsx';
import { ESPACE_ENTRE_SECTIONS, Section } from '../../components/Section.tsx';

const ETAPES = ['Dépôt', 'Analyse', 'À vérifier', 'Appliqué'];

/** Étape de l'analyse : rien ou abandonnée → dépôt ; en cours ou échouée → analyse ; … */
function etapePhasage(analyse: AnalysePhasage | null): number {
  switch (analyse?.etat) {
    case ETAT_ANALYSE_EN_COURS:
    case ETAT_ANALYSE_ECHOUEE:
      return 1;
    case ETAT_ANALYSE_INCOMPLETE:
    case ETAT_ANALYSE_EN_ATTENTE:
    case ETAT_ANALYSE_PRETE:
      return 2;
    case ETAT_ANALYSE_APPLIQUEE:
      return 3;
    default:
      return 0;
  }
}

function DetailAnalyse({
  analyse,
  phasage,
  parcours,
}: {
  analyse: AnalysePhasage;
  phasage: EtatPhasageCarte;
  parcours: ParcoursAnalyse;
}) {
  const { phasageOuvert, portalId, nomsIntervenants } = useEtude();
  // Une correction de l'aperçu ouverte retient « Appliquer le phasage ».
  const saisies = useSaisies();
  const erreurAnalyse = analyse.erreur;
  // HubSpot muet pendant le contrôle : le bloc des écarts le dit, seul endroit où cela a un sens.
  const erreurDejaDite =
    analyse.etat === ETAT_ANALYSE_EN_ATTENTE &&
    erreurAnalyse?.code === ERREUR_ANALYSE_HUBSPOT_INDISPONIBLE;
  // Une analyse servie de nouveau remet les saisies à leur pré-remplissage ; un refus, non.
  const versionAnalyse = `${analyse.id}-${analyse.updated_at}`;
  const bloquee =
    analyse.etat === ETAT_ANALYSE_INCOMPLETE ||
    analyse.etat === ETAT_ANALYSE_EN_ATTENTE;
  const prete = analyse.etat === ETAT_ANALYSE_PRETE;
  const bloquants = analyse.manques.filter((manque) => manque.bloquant).length;
  const { conventionCadre } = parcours;

  return (
    <SaisiesContext.Provider value={saisies.signaler}>
      <Flex direction="column" gap={ESPACE_ENTRE_SECTIONS}>
        {erreurAnalyse && !erreurDejaDite ? (
          <Alert
            title={
              analyse.etat === ETAT_ANALYSE_ECHOUEE
                ? 'Analyse interrompue'
                : 'Analyse bloquée'
            }
            variant={
              analyse.etat === ETAT_ANALYSE_ECHOUEE ? 'error' : 'warning'
            }
          >
            {erreurAnalyse.message}
          </Alert>
        ) : null}

        {analyse.etat === ETAT_ANALYSE_APPLIQUEE && analyse.avertissement ? (
          <Alert title="Synchronisation en retard" variant="warning">
            {analyse.avertissement}
          </Alert>
        ) : null}

        {analyse.etat === ETAT_ANALYSE_EN_COURS ? (
          <Flex direction="column" gap="extra-small">
            <LoadingSpinner
              label={parcours.enCours}
              size="extra-small"
              showLabel
            />
            <Text variant="microcopy">
              {phasage.suiviInterrompu
                ? 'L’analyse dure plus longtemps que prévu.'
                : 'Vous pouvez quitter cette fiche et revenir plus tard.'}
            </Text>
          </Flex>
        ) : null}

        {/* Ce qui reste à établir : bloquants d'abord, puis ce qui change et ce qui sera mis à jour. */}
        {analyse.etat === ETAT_ANALYSE_INCOMPLETE ||
        analyse.etat === ETAT_ANALYSE_PRETE ? (
          <ACompleter
            key={`manques-${versionAnalyse}`}
            analyse={analyse}
            nomsIntervenants={nomsIntervenants}
            ecriture={phasageOuvert}
            actionEnCours={phasage.actionEnCours}
            onCorriger={phasage.corriger}
            conventionCadre={conventionCadre}
          />
        ) : null}

        {analyse.etat === ETAT_ANALYSE_INCOMPLETE && analyse.resultat ? (
          <ResultatIncomplet resultat={analyse.resultat} />
        ) : null}

        {analyse.apercu?.changements ? (
          <>
            <CeQuiChange changements={analyse.apercu.changements} />
            <MisAJourHubSpot changements={analyse.apercu.changements} />
          </>
        ) : null}

        {analyse.etat === ETAT_ANALYSE_EN_ATTENTE ? (
          <>
            <EcartsPhasage ecarts={analyse.ecarts} erreur={erreurAnalyse} />
            {/* Un prix total qui ne retombe pas peut venir du prix par défaut : le dire ici aussi. */}
            <AvisPrixJehDefaut prixJehDefaut={analyse.prix_jeh_defaut} />
          </>
        ) : null}

        {analyse.etat === ETAT_ANALYSE_PRETE ? (
          analyse.apercu ? (
            <ApercuPhasage
              apercu={analyse.apercu}
              prixJehDefaut={analyse.prix_jeh_defaut}
              portalId={portalId}
              nomsIntervenants={nomsIntervenants}
              conventionCadre={conventionCadre}
            />
          ) : (
            <Text>Le résultat de l’analyse n’a pas pu être préparé.</Text>
          )
        ) : null}

        {phasageOuvert && bloquee ? (
          <IssuesAttente
            issues={analyse.issues}
            contexte={analyse.contexte}
            repartition={analyse.repartition}
            versionAnalyse={versionAnalyse}
            nomsIntervenants={nomsIntervenants}
            actionEnCours={phasage.actionEnCours}
            onReverifier={phasage.reverifier}
            onRepartir={phasage.repartir}
            onCompleter={phasage.completer}
            onReprendre={phasage.reprendreDeZero}
          />
        ) : null}

        {phasageOuvert &&
        (prete || analyse.etat === ETAT_ANALYSE_INCOMPLETE) ? (
          // Dans l'ordre du parcours : revoir l'aperçu (au-dessus), le corriger à la main ou le
          // faire reprendre par Claude, puis appliquer — l'action finale, en dernier. Une section
          // par étape, chacune sous son titre (`Section`), nettement espacées. Une analyse
          // incomplète n'offre que « Appliquer », grisé : ses manques se comblent plus haut.
          <Flex direction="column" gap={ESPACE_ENTRE_SECTIONS}>
            <Divider distance="flush" />
            {prete ? (
              <>
                {analyse.apercu ? (
                  <Section
                    titre="Corriger le résultat"
                    description={parcours.corriger}
                  >
                    {conventionCadre ? (
                      <CorrectionConventionCadre
                        key={`correction-${versionAnalyse}`}
                        apercu={analyse.apercu}
                        actionEnCours={phasage.actionEnCours}
                        onCorriger={phasage.corriger}
                      />
                    ) : (
                      <CorrectionApercu
                        key={`correction-${versionAnalyse}`}
                        analyse={analyse}
                        apercu={analyse.apercu}
                        nomsIntervenants={nomsIntervenants}
                        actionEnCours={phasage.actionEnCours}
                        onCorriger={phasage.corriger}
                      />
                    )}
                  </Section>
                ) : null}
                {/* PHA-05 sur une analyse prête : dire à Claude ce qui est à changer, plutôt que
                de tout reprendre champ par champ ; il repart du résultat affiché. */}
                <Section
                  titre="Préciser à Claude"
                  description="Complétez ou corrigez le contexte de l’étude, commun à tous : l’analyse est relancée à partir du résultat affiché."
                >
                  <ContexteAnalyse
                    key={`contexte-${versionAnalyse}`}
                    contexteEtude={analyse.contexte}
                    actionEnCours={phasage.actionEnCours}
                    principale={false}
                    retenu={saisies.cles.has('correction')}
                    placeholder={parcours.exemplePrecision}
                    onCompleter={phasage.completer}
                  />
                </Section>
              </>
            ) : null}
            <Section titre="Appliquer" description={parcours.appliquer}>
              {/* Ce que l'application change dans HubSpot (§15.39), rédigé par le serveur. */}
              {analyse.apercu?.montants_hubspot?.message ? (
                <Text testId="montants-application">
                  {analyse.apercu.montants_hubspot.message}
                </Text>
              ) : null}
              {/* Une phase à 0 non offerte (GEN-16) : admise, mais peut-être une erreur. */}
              {analyse.apercu?.avertissement_phases_gratuites ? (
                <Alert title="Phase à 0 €" variant="warning">
                  {analyse.apercu.avertissement_phases_gratuites}
                </Alert>
              ) : null}
              <Flex direction="row" gap="small" wrap="wrap">
                <LoadingButton
                  variant="primary"
                  size="sm"
                  testId="appliquer-phasage"
                  disabled={
                    phasage.actionEnCours !== null ||
                    !prete ||
                    !analyse.apercu ||
                    bloquants > 0 ||
                    saisies.enCours
                  }
                  loading={phasage.actionEnCours === 'application'}
                  onClick={phasage.appliquer}
                >
                  Appliquer
                </LoadingButton>
              </Flex>
              {saisies.enCours ? (
                <Text variant="microcopy">{MOTIF_SAISIE_EN_COURS}</Text>
              ) : null}
            </Section>
            {/* À part, après un séparateur : ce n'est pas une étape du parcours mais son abandon. */}
            {prete ? (
              <>
                <Divider distance="flush" />
                <BoutonReprise
                  key={versionAnalyse}
                  actionEnCours={phasage.actionEnCours}
                  onReprendre={phasage.reprendreDeZero}
                />
              </>
            ) : null}
          </Flex>
        ) : null}
      </Flex>
    </SaisiesContext.Provider>
  );
}

export function OngletPhasage({
  phasage,
  parcours,
}: {
  phasage: EtatPhasageCarte;
  /** Étude CC : sa CC seule se dépose et s'analyse (§5.6). */
  parcours: ParcoursAnalyse;
}) {
  const { phasageOuvert } = useEtude();
  const { analyse } = phasage;
  // Un suivi arrêté, ou un aperçu qui manque : relire l'état.
  const relecture =
    phasage.suiviInterrompu ||
    (analyse?.etat === ETAT_ANALYSE_PRETE && !analyse.apercu);

  return (
    <Flex direction="column" gap="medium">
      <StepIndicator stepNames={ETAPES} currentStep={etapePhasage(analyse)} />

      <Flex direction="row" justify="between" align="center" wrap="wrap">
        {analyse ? (
          <Flex direction="row" gap="small" align="center" wrap="wrap">
            <StatusTag variant={varianteEtatAnalyse(analyse.etat)} hollow>
              {analyse.etat_libelle}
            </StatusTag>
            <FichierPhasage analyse={analyse} />
            <Text variant="microcopy">
              {`${
                // Une seule date : celle du dépôt, remplacée par celle de l’application.
                analyse.applique_le
                  ? `Appliqué le ${formaterHorodatage(analyse.applique_le)}`
                  : `Déposé le ${formaterHorodatage(analyse.created_at)}`
              }${
                // `typeof` : une carte déployée avant le backend ne reçoit pas le champ.
                typeof analyse.duree_analyse_s === 'number'
                  ? ` · analysé en ${formaterDuree(analyse.duree_analyse_s)}`
                  : ''
              }`}
            </Text>
          </Flex>
        ) : null}
        <Flex direction="row" gap="small" wrap="wrap">
          {relecture ? (
            <Button variant="secondary" size="sm" onClick={phasage.recharger}>
              Revérifier
            </Button>
          ) : null}
          {phasageOuvert && phasage.depotPossible ? (
            <LoadingButton
              variant={analyse ? 'secondary' : 'primary'}
              size="sm"
              testId="deposer-phasage"
              loading={phasage.actionEnCours === 'lien'}
              disabled={phasage.actionEnCours !== null}
              onClick={phasage.ouvrirDepot}
            >
              {analyse ? parcours.deposerNouveau : parcours.deposer}
            </LoadingButton>
          ) : null}
        </Flex>
      </Flex>

      {/* Échecs dans l'onglet : la lecture n'efface rien de ce qui est affiché (NFR-06). */}
      {phasage.erreur ? <AlerteErreur erreur={phasage.erreur} /> : null}
      {phasage.erreurAction ? (
        <AlerteErreur erreur={phasage.erreurAction} />
      ) : null}

      {phasage.chargement ? (
        <LoadingSpinner label={parcours.lecture} size="extra-small" showLabel />
      ) : null}

      {analyse === null && !phasage.chargement && !phasage.erreur ? (
        <EtatVide image="task" message="Aucune analyse pour cette étude." />
      ) : null}

      {analyse ? (
        <DetailAnalyse
          analyse={analyse}
          phasage={phasage}
          parcours={parcours}
        />
      ) : null}

      {phasageOuvert ? (
        <DocumentsAnalysables
          documents={phasage.documentsAnalysables}
          analyseOuverte={analyse !== null && !phasage.depotPossible}
          documentSource={analyse?.document_id ?? null}
          actionEnCours={phasage.actionEnCours}
          onAnalyser={phasage.analyserDocument}
        />
      ) : null}
    </Flex>
  );
}
