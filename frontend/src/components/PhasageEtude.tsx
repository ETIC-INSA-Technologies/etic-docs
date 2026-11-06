import { useState } from "react";
import {
  Button,
  ConfirmDialog,
  DetailItem,
  DetailList,
  Disclosure,
  EmptyState,
  ErrorBanner,
  QueryBoundary,
  SectionCard,
  SkeletonCard,
  StatusBadge,
  TooltipButton,
  formaterDateHeure,
} from "@etic-insa/ui";
import { RefreshCwIcon } from "lucide-react";
import { useAbandonnerPhasage, useAppliquerPhasage, useEtatPhasage } from "../hooks/usePhasage";
import { MOTIF_SAISIE_EN_COURS, SaisiesContext, useSaisies } from "../hooks/useSaisies";
import { formaterDuree } from "../lib/format";
import {
  analyseAttendUneDecision,
  analyseEnAttenteDUneIssue,
  analyseFermee,
  separerManques,
  tonEtatAnalyse,
} from "../lib/phasage";
import type { AnalysePhasage, DocumentAnalysable } from "../types/api";
import { ApercuPhasage, ApercuResultat } from "./ApercuPhasage";
import { ACompleter } from "./phasage/ACompleter";
import { ChangementsAnalyse } from "./phasage/ChangementsAnalyse";
import { CorrectionApercu } from "./phasage/CorrectionApercu";
import { EtatCourant } from "./phasage/EtatCourant";
import { FormulaireContexte } from "./phasage/FormulaireContexte";
import { FormulaireDepot } from "./phasage/FormulaireDepot";
import { IssuesAttente } from "./phasage/IssuesAttente";
import { LienExterne } from "./LienExterne";
import { LancerDepuisDocument } from "./phasage/LancerDepuisDocument";

/**
 * ADM-06 — onglet « Phasage » de la fiche d'une étude : un `eticdocs.manage` y dispose des
 * mêmes actions que la carte HubSpot.
 *
 * Trois partis pris tiennent cet écran :
 *
 *   • **l'analyse est asynchrone et rien ne pousse.** L'état est INTERROGÉ
 *     (`useEtatPhasage`), à cadence rapprochée tant qu'elle travaille, plus du tout dès
 *     qu'elle attend l'utilisateur ou qu'elle est terminée. L'écran n'est jamais bloqué
 *     pendant ce temps (NFR-10) ;
 *   • **l'état d'abord, une seule action principale.** En tête, où en est l'analyse ; dessous,
 *     ce qu'elle attend, l'issue que le serveur désigne mise en avant, puis le résultat et sa
 *     confirmation. Suivi et contexte sont repliés ;
 *   • **rien de brut n'est montré.** Le champ d'un manque et les deux valeurs d'un écart
 *     arrivent rédigés par le serveur, côte à côte.
 */
export function PhasageEtude({ etudeId }: { etudeId: string }) {
  const etat = useEtatPhasage(etudeId);

  return (
    <QueryBoundary
      // `isLoading` seulement : une interrogation de suivi ne doit pas faire clignoter l'écran.
      requete={etat}
      squelette={<SkeletonCard />}
    >
      {(donnees) =>
        !donnees.phasage_attendu ? (
          <SansPhasage />
        ) : donnees.analyse ? (
          <SuiviAnalyse
            etudeId={etudeId}
            analyse={donnees.analyse}
            depotPossible={donnees.depot_possible}
            documents={donnees.documents_analysables}
            enInterrogation={etat.isFetching}
            onActualiser={() => void etat.refetch()}
          />
        ) : (
          <PremiereAnalyse etudeId={etudeId} documents={donnees.documents_analysables} />
        )
      }
    </QueryBoundary>
  );
}

/** Une convention cadre n'a pas de phases propres : il n'y a pas de phasage à attendre, et
 *  proposer d'en déposer un serait une invitation à se tromper. */
function SansPhasage() {
  return (
    <EmptyState
      titre="Pas de phasage pour une convention cadre"
      description="Cette étude n'attend pas de phasage technique&nbsp;: une convention cadre n'a pas de phases propres. Le contenu technique est porté par les bons de commande qui s'y rattachent."
    />
  );
}

/** Aucune analyse n'a jamais eu lieu : ce n'est pas une erreur, c'est le point de départ de
 *  toute étude — d'où une invitation à déposer, et non un message d'échec. */
function PremiereAnalyse({
  etudeId,
  documents,
}: {
  etudeId: string;
  documents: readonly DocumentAnalysable[];
}) {
  return (
    <div className="flex flex-col gap-4">
      <SectionCard
        titre="Déposer un document"
        description="Aucune analyse n'a encore eu lieu pour cette étude."
      >
        <FormulaireDepot etudeId={etudeId} contexte={null} libelleBouton="Déposer le document" />
      </SectionCard>
      <LancerDepuisDocument etudeId={etudeId} documents={documents} contexte={null} reprise={false} />
    </div>
  );
}

/* -- Suivi d'une analyse --------------------------------------------------- */

function SuiviAnalyse({
  etudeId,
  analyse,
  depotPossible,
  documents,
  enInterrogation,
  onActualiser,
}: {
  etudeId: string;
  analyse: AnalysePhasage;
  depotPossible: boolean;
  documents: readonly DocumentAnalysable[];
  enInterrogation: boolean;
  onActualiser: () => void;
}) {
  const enCours = analyse.etat === "en_cours";
  const fermee = analyseFermee(analyse.etat);
  const saisies = useSaisies();
  const { bloquants } = separerManques(analyse.manques);
  const aDesManques = analyseAttendUneDecision(analyse.etat);
  // « Corriger » passe le résultat en édition à sa place ; une nouvelle version le referme.
  const [correction, setCorrection] = useState<string | null>(null);
  const correctionOuverte = correction === analyse.updated_at;

  return (
    <div className="flex flex-col gap-4">
      <SectionCard
        titre="Analyse"
        description={
          <span className="inline-flex flex-wrap items-center gap-x-1">
            {analyse.source_libelle} :{" "}
            <LienExterne href={analyse.lien_drive}>{analyse.fichier}</LienExterne>
            <span>
              · {analyse.document_id === null ? "déposé" : "lancée"} le{" "}
              {formaterDateHeure(analyse.created_at)}
              {typeof analyse.duree_analyse_s === "number" &&
                ` · analysé en ${formaterDuree(analyse.duree_analyse_s)}`}
            </span>
          </span>
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge ton={tonEtatAnalyse(analyse.etat)}>{analyse.etat_libelle}</StatusBadge>
            {enCours && (
              <TooltipButton
                variant="ghost"
                size="icon-sm"
                infobulle="Actualiser"
                enCours={enInterrogation}
                onClick={onActualiser}
              >
                <RefreshCwIcon />
              </TooltipButton>
            )}
            {/* L'abandon n'est pas une des issues de l'attente : il ferme l'analyse sans rien
                appliquer. Il reste possible tant qu'elle est ouverte. */}
            {!fermee && <Abandon etudeId={etudeId} enCours={enCours} />}
          </div>
        }
      >
        <EtatCourant analyse={analyse} />
      </SectionCard>

      {/* Une correction ouverte, où qu'elle soit, retient la confirmation. */}
      <SaisiesContext value={saisies.signaler}>
        {/* L'analyse n'a pas tout établi : la liste précède le résultat. */}
        {aDesManques && (
          <ACompleter
            // Repart de l'état servi : une ligne comblée quitte la liste.
            key={analyse.updated_at}
            etudeId={etudeId}
            analyse={analyse}
            corrigeable={analyse.etat !== "en_attente"}
          />
        )}

        {analyseEnAttenteDUneIssue(analyse.etat) && (
          <IssuesAttente etudeId={etudeId} analyse={analyse} />
        )}

        {analyse.etat === "incomplete" && (
          <>
            {analyse.resultat && <ApercuResultat resultat={analyse.resultat} />}
            <Confirmation etudeId={etudeId} saisieEnCours={saisies.enCours} bloquee />
          </>
        )}

        {analyse.etat === "prete" && analyse.apercu && (
          <>
            {analyse.apercu.changements && (
              <ChangementsAnalyse changements={analyse.apercu.changements} />
            )}
            {/* GEN-17 : l'éditeur des phases porte aussi la répartition de leurs JEH. */}
            <CorrectionApercu
              etudeId={etudeId}
              analyse={analyse}
              ouverte={correctionOuverte}
              onOuverteChange={(ouverte) => setCorrection(ouverte ? analyse.updated_at : null)}
            />
            {!correctionOuverte && <ApercuPhasage apercu={analyse.apercu} />}
            <Disclosure titre="Compléter le contexte" variante="carte">
              <div className="flex flex-col gap-3">
                <p className="max-w-prose text-sm text-muted-foreground">
                  Ce qu'il faut changer, dit simplement : une phase à scinder ou à fusionner, un
                  livrable oublié, un élément mal compris. Le contexte de l'étude, commun à tous,
                  est remplacé par ce texte, et l'analyse relancée à partir du résultat affiché.
                </p>
                <FormulaireContexte
                  etudeId={etudeId}
                  contexteEtude={analyse.contexte}
                  principale={false}
                  retenu={saisies.cles.has("correction")}
                  exemple="Scinde la phase 2 en deux&nbsp;: développement (semaines 5 à 8) puis recette (semaines 9 à 11)."
                />
              </div>
            </Disclosure>
            <Confirmation
              etudeId={etudeId}
              saisieEnCours={saisies.enCours}
              bloquee={bloquants.length > 0}
            />
          </>
        )}
      </SaisiesContext>

      {!enCours && (
        <LancerDepuisDocument
          etudeId={etudeId}
          documents={documents}
          contexte={analyse.contexte}
          reprise={!depotPossible}
        />
      )}

      {fermee && depotPossible && (
        <SectionCard titre="Déposer un nouveau document">
          <FormulaireDepot
            etudeId={etudeId}
            contexte={analyse.contexte}
            libelleBouton="Déposer le document"
          />
        </SectionCard>
      )}

      <Suivi analyse={analyse} />
    </div>
  );
}

/* -- Confirmation, abandon, suivi ------------------------------------------ */

/**
 * PHA-06 — la confirmation, sous le résultat et non au-dessus : on confirme ce qu'on vient de
 * lire. Elle dit ce qu'elle REMPLACE, parce que c'est un remplacement intégral et non une
 * fusion. Elle attend qu'une correction ouverte soit enregistrée ou annulée : confirmer
 * l'appliquerait sans elle.
 */
function Confirmation({
  etudeId,
  saisieEnCours,
  bloquee = false,
}: {
  etudeId: string;
  saisieEnCours: boolean;
  /** Un manque bloquant reste : rien ne s'applique tant que la liste « À compléter » le porte. */
  bloquee?: boolean;
}) {
  const application = useAppliquerPhasage(etudeId);
  const verrou = bloquee
    ? "Complétez d'abord ce qui est nécessaire pour appliquer."
    : saisieEnCours
      ? MOTIF_SAISIE_EN_COURS
      : undefined;

  return (
    <SectionCard titre="Avant de confirmer">
      <div className="flex flex-col gap-3">
        <p className="max-w-prose text-sm">
          Confirmer remplace intégralement, dans le JSON d'étude, la synthèse, les phases et leurs
          intervenants, les livrables et les éléments à fournir par le client par ce qui est
          affiché ci-dessus. Le reste du JSON — identité de l'étude, dates, personnes — n'est pas
          touché, et les documents déjà générés ne sont pas modifiés. Les montants sont ensuite
          écrits dans la transaction HubSpot : le montant total sans frais et les JEH des phases
          facturées, les frais selon leur règle, et le montant total.
        </p>
        <p className="max-w-prose text-sm text-muted-foreground">
          Une correction faite à la main sur ces blocs sera donc remplacée.
        </p>
        {application.error ? <ErrorBanner erreur={application.error} /> : null}
        <div>
          <TooltipButton
            disabled={verrou !== undefined}
            verrou={verrou}
            enCours={application.isPending}
            onClick={() => application.mutate()}
          >
            Confirmer et appliquer au JSON d'étude
          </TooltipButton>
        </div>
      </div>
    </SectionCard>
  );
}

/** Ferme l'analyse ouverte sans rien écrire, après confirmation : c'est le seul geste de cet
 *  écran qui perd du travail. */
function Abandon({ etudeId, enCours }: { etudeId: string; enCours: boolean }) {
  const abandon = useAbandonnerPhasage(etudeId);
  return (
    <ConfirmDialog
      titre="Abandonner l'analyse"
      description={
        "Rien ne sera écrit dans le JSON d'étude." +
        (enCours
          ? " L'analyse est encore en cours\xa0: si elle aboutit malgré tout, son résultat ne sera pas retenu."
          : "")
      }
      libelleConfirmer="Abandonner"
      onConfirmer={() => abandon.mutateAsync().then(() => undefined)}
      declencheur={
        <Button variant="ghost" size="sm">
          Abandonner l'analyse
        </Button>
      }
    />
  );
}

/** La trace visible, repliée : dernière évolution et contexte de l'étude. Le modèle et le
 *  nombre d'appels restent dans les journaux (PHA-07), comme sur la carte. */
function Suivi({ analyse }: { analyse: AnalysePhasage }) {
  return (
    <Disclosure titre="Suivi de l'analyse" variante="carte">
      <div className="flex flex-col gap-3">
        <DetailList>
          <DetailItem libelle="Dernière évolution">{formaterDateHeure(analyse.updated_at)}</DetailItem>
          <DetailItem libelle="Contexte de l'étude">
            {analyse.contexte ? "Fourni" : "Aucun"}
          </DetailItem>
        </DetailList>
        {analyse.contexte && (
          // Quelques paragraphes possibles : les sauts de ligne saisis restent lisibles.
          <p className="rounded-lg bg-muted px-3 py-2 text-sm text-pretty whitespace-pre-line">
            {analyse.contexte}
          </p>
        )}
      </div>
    </Disclosure>
  );
}
