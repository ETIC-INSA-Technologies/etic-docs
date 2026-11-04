import { useState } from "react";
import {
  useAbandonnerPhasage,
  useAppliquerPhasage,
  useEtatPhasage,
} from "../hooks/usePhasage";
import { MOTIF_SAISIE_EN_COURS, SaisiesContext, useSaisies } from "../hooks/useSaisies";
import {
  analyseEnAttenteDUneIssue,
  analyseFermee,
  separerManques,
  tonEtatAnalyse,
} from "../lib/phasage";
import { formaterDateHeure, formaterDuree } from "../lib/format";
import type { AnalysePhasage, DocumentAnalysable } from "../types/api";
import { ApercuPhasage, ApercuResultat } from "./ApercuPhasage";
import { Badge } from "./Badge";
import { Button } from "./Button";
import { Card, CardBody, CardHeader, Donnee } from "./Card";
import { EtatRequete } from "./EtatRequete";
import { ErrorState } from "./ErrorState";
import { LienExterne } from "./LienExterne";
import { ACompleter } from "./phasage/ACompleter";
import { ChangementsAnalyse } from "./phasage/ChangementsAnalyse";
import { EtatCourant } from "./phasage/EtatCourant";
import { FormulaireDepot } from "./phasage/FormulaireDepot";
import { CorrectionApercu } from "./phasage/CorrectionApercu";
import { FormulaireContexte } from "./phasage/FormulaireContexte";
import { ConfirmationEnLigne } from "./phasage/ConfirmationEnLigne";
import { IssuesAttente } from "./phasage/IssuesAttente";
import { LancerDepuisDocument } from "./phasage/LancerDepuisDocument";

/**
 * ADM-06 — dépôt et suivi du phasage depuis la vue d'une étude : un
 * `eticdocs.manage` y dispose des mêmes actions que la carte HubSpot.
 *
 * Trois partis pris tiennent cet écran :
 *
 *   • **l'analyse est asynchrone et rien ne pousse.** L'état est INTERROGÉ
 *     (`useEtatPhasage`), à cadence rapprochée tant qu'elle travaille, plus du
 *     tout dès qu'elle attend l'utilisateur ou qu'elle est terminée. L'écran
 *     n'est jamais bloqué pendant ce temps (NFR-10) ;
 *   • **rien de brut n'est montré.** Le champ d'un manque et les deux valeurs
 *     d'un écart arrivent rédigés par le serveur ; les valeurs sont montrées
 *     côte à côte, ce que dit le phasage et ce que dit la transaction ;
 *   • **les issues de l'attente sont des choix** (PHA-05), pas des boutons
 *     alignés : chacune est présentée avec ce qu'elle suppose d'avoir fait
 *     avant et ce qu'elle coûte — seule la reprise de zéro jette le travail fait.
 */
export function PhasageEtude({ etudeId }: { etudeId: string }) {
  const etat = useEtatPhasage(etudeId);

  return (
    <EtatRequete
      // `isPending` et non `isFetching` : une interrogation de suivi ne doit pas
      // faire clignoter l'écran toutes les trois secondes.
      chargement={etat.isPending}
      erreur={etat.error}
      onReessayer={() => void etat.refetch()}
      lignesSquelette={4}
    >
      {etat.data &&
        (!etat.data.phasage_attendu ? (
          <SansPhasage />
        ) : etat.data.analyse ? (
          <SuiviAnalyse
            etudeId={etudeId}
            analyse={etat.data.analyse}
            depotPossible={etat.data.depot_possible}
            documents={etat.data.documents_analysables}
            enInterrogation={etat.isFetching}
            onActualiser={() => void etat.refetch()}
          />
        ) : (
          <PremiereAnalyse etudeId={etudeId} documents={etat.data.documents_analysables} />
        ))}
    </EtatRequete>
  );
}

/** Une convention cadre n'a pas de phases propres : il n'y a pas de phasage à
 *  attendre, et proposer d'en déposer un serait une invitation à se tromper. */
function SansPhasage() {
  return (
    <Card>
      <CardHeader titre="Analyse du phasage technique" />
      <CardBody>
        <p className="max-w-prose text-sm text-ink">
          Cette étude n'attend pas de phasage technique : une convention cadre n'a pas de
          phases propres. Le contenu technique est porté par les bons de commande qui s'y
          rattachent.
        </p>
      </CardBody>
    </Card>
  );
}

/** Aucune analyse n'a jamais eu lieu : ce n'est pas une erreur, c'est le point
 *  de départ de toute étude — d'où une invitation à déposer, et non un message
 *  d'échec. */
function PremiereAnalyse({
  etudeId,
  documents,
}: {
  etudeId: string;
  documents: readonly DocumentAnalysable[];
}) {
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader titre="Analyse du phasage technique" />
        <CardBody>
          <p className="mb-4 max-w-prose text-sm text-muted">
            Aucune analyse n'a encore eu lieu pour cette étude.
          </p>
          <FormulaireDepot
            etudeId={etudeId}
            contexte={null}
            libelleBouton="Déposer et lancer l'analyse"
          />
        </CardBody>
      </Card>
      <LancerDepuisDocument
        etudeId={etudeId}
        documents={documents}
        contexte={null}
        reprise={false}
      />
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
  const aDesManques =
    ["incomplete", "en_attente", "prete"].includes(analyse.etat);

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          titre="Analyse du phasage technique"
          description={
            <>
              {analyse.source_libelle} :{" "}
              <LienExterne href={analyse.lien_drive} className="font-medium">
                {analyse.fichier}
              </LienExterne>{" "}
              · {analyse.document_id === null ? "déposé" : "lancée"} le{" "}
              {formaterDateHeure(analyse.created_at)}
              {/* `typeof` et non `!== null` : un backend plus ancien n'envoie pas le champ. */}
              {typeof analyse.duree_analyse_s === "number" &&
                ` · analysé en ${formaterDuree(analyse.duree_analyse_s)}`}
            </>
          }
          actions={
            <>
              <Badge ton={tonEtatAnalyse(analyse.etat)}>{analyse.etat_libelle}</Badge>
              {enCours && (
                <Button taille="sm" occupe={enInterrogation} onClick={onActualiser}>
                  Actualiser
                </Button>
              )}
            </>
          }
        />
        <CardBody className="space-y-4">
          <EtatCourant analyse={analyse} />

          {/* L'abandon n'est pas une des issues de l'attente : il ferme l'analyse sans
              rien appliquer, et se tient donc à l'écart des actions qui la font
              avancer. Il reste possible tant qu'elle est ouverte. */}
          {!fermee && <Abandon etudeId={etudeId} enCours={enCours} />}
        </CardBody>
      </Card>

      {/* Une correction ouverte, où qu'elle soit, retient la confirmation. */}
      <SaisiesContext value={saisies.signaler}>
        {/* L'analyse n'a pas tout établi : la liste précède l'aperçu. */}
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
            <ApercuPhasage apercu={analyse.apercu} />
            {/* GEN-17 : l'éditeur des phases porte aussi la répartition de leurs JEH. */}
            <CorrectionApercu key={analyse.updated_at} etudeId={etudeId} analyse={analyse} />
            <PreciserAClaude
              etudeId={etudeId}
              analyse={analyse}
              retenu={saisies.cles.has("correction")}
            />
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
        <Card>
          <CardHeader titre="Nouvelle analyse" />
          <CardBody>
            <FormulaireDepot
              etudeId={etudeId}
              contexte={analyse.contexte}
              libelleBouton="Déposer et lancer une analyse"
            />
          </CardBody>
        </Card>
      )}

      <Suivi analyse={analyse} />
    </div>
  );
}

/**
 * PHA-05 sur une analyse prête : plutôt que de tout reprendre champ par champ, dire à Claude
 * en langage naturel ce qui est à changer. Il repart du résultat affiché, corrections
 * comprises, et l'analyse repasse par le contrôle avant un nouvel aperçu.
 */
function PreciserAClaude({
  etudeId,
  analyse,
  retenu,
}: {
  etudeId: string;
  analyse: AnalysePhasage;
  retenu: boolean;
}) {
  return (
    <Card>
      <CardHeader
        titre="Préciser à Claude"
        description="Ce qu'il faut changer, dit simplement : une phase à scinder ou à fusionner, un livrable oublié, un élément mal compris. Le contexte de l'étude, commun à tous, est remplacé par ce texte, et l'analyse relancée à partir du résultat affiché."
      />
      <CardBody>
        <FormulaireContexte
          etudeId={etudeId}
          contexteEtude={analyse.contexte}
          principale={false}
          retenu={retenu}
          exemple="Scinde la phase 2 en deux : développement (semaines 5 à 8) puis recette (semaines 9 à 11)."
        />
      </CardBody>
    </Card>
  );
}

/* -- Confirmation, abandon, suivi ------------------------------------------ */

/**
 * PHA-06 — la confirmation, sous l'aperçu et non au-dessus : on confirme ce
 * qu'on vient de lire. Elle dit ce qu'elle REMPLACE, parce que c'est un
 * remplacement intégral et non une fusion. Elle attend qu'une correction ouverte soit
 * enregistrée ou annulée : confirmer l'appliquerait sans elle.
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

  return (
    <div className="rounded-lg border border-accent/40 bg-accent/5 px-4 py-3">
      <p className="text-sm font-semibold text-ink">Avant de confirmer</p>
      <p className="mt-1 max-w-prose text-sm text-ink">
        Confirmer remplace intégralement, dans le JSON d'étude, la synthèse, les phases et leurs
        intervenants, les livrables et les éléments à fournir par le client par ce qui est
        affiché ci-dessus. Le reste du JSON — identité de l'étude, dates, personnes — n'est pas
        touché, et les documents déjà générés ne sont pas modifiés. Les montants sont ensuite
        écrits dans la transaction HubSpot : le montant total sans frais et les JEH des phases
        facturées, les frais selon leur règle, et le montant total.
      </p>
      <p className="mt-1 max-w-prose text-xs text-muted">
        Une correction faite à la main sur ces blocs sera donc remplacée.
      </p>

      {application.error ? (
        <div className="mt-3">
          <ErrorState erreur={application.error} compact />
        </div>
      ) : null}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button
          variante="primaire"
          disabled={saisieEnCours || bloquee}
          occupe={application.isPending}
          onClick={() => application.mutate()}
        >
          Confirmer et appliquer au JSON d'étude
        </Button>
        {bloquee ? (
          <span className="text-xs text-muted">
            Complétez d'abord ce qui est nécessaire pour appliquer.
          </span>
        ) : (
          saisieEnCours && <span className="text-xs text-muted">{MOTIF_SAISIE_EN_COURS}</span>
        )}
      </div>
    </div>
  );
}

/** Ferme l'analyse ouverte sans rien écrire. Deux temps : l'action, puis sa
 *  confirmation — c'est le seul geste de cet écran qui perd du travail. */
function Abandon({ etudeId, enCours }: { etudeId: string; enCours: boolean }) {
  const abandon = useAbandonnerPhasage(etudeId);
  const [demande, setDemande] = useState(false);

  return (
    <div className="border-t border-line pt-3">
      {demande ? (
        <ConfirmationEnLigne
          libelleConfirmer="Oui, abandonner"
          occupe={abandon.isPending}
          onConfirmer={() => abandon.mutate(undefined, { onSuccess: () => setDemande(false) })}
          onRevenir={() => setDemande(false)}
        >
          Abandonner cette analyse ? Rien ne sera écrit dans le JSON d'étude.
          {enCours
            ? " L'analyse est encore en cours : si elle aboutit malgré tout, son résultat ne sera pas retenu."
            : ""}
        </ConfirmationEnLigne>
      ) : (
        <Button taille="sm" variante="discret" onClick={() => setDemande(true)}>
          Abandonner l'analyse
        </Button>
      )}
      {abandon.error ? (
        <div className="mt-2">
          <ErrorState erreur={abandon.error} compact />
        </div>
      ) : null}
    </div>
  );
}

/** La trace visible : dernière évolution et contexte de l'étude. Le modèle et le
 *  nombre d'appels restent dans les journaux (PHA-07), comme sur la carte. */
function Suivi({ analyse }: { analyse: AnalysePhasage }) {
  return (
    <Card>
      <CardHeader titre="Suivi de l'analyse" />
      <dl className="grid grid-cols-2 gap-4 px-4 py-4">
        <Donnee libelle="Dernière évolution">{formaterDateHeure(analyse.updated_at)}</Donnee>
        <Donnee libelle="Contexte de l'étude">{analyse.contexte ? "Fourni" : "Aucun"}</Donnee>
      </dl>
      {analyse.contexte && (
        <CardBody className="border-t border-line">
          <ContexteEtude contexte={analyse.contexte} />
        </CardBody>
      )}
    </Card>
  );
}

/** Le contexte de l'étude, sous « Suivi de l'analyse » : commun à tous, il accompagne chaque
 *  analyse et pré-remplit le dépôt suivant comme « compléter ». */
function ContexteEtude({ contexte }: { contexte: string }) {
  return (
    <div className="rounded-md border border-line bg-canvas/60 px-3 py-2">
      <p className="text-xs font-medium text-muted">Contexte de l'étude</p>
      {/* Quelques paragraphes possibles : les sauts de ligne saisis restent lisibles. */}
      <p className="mt-1 whitespace-pre-line text-pretty text-sm text-ink">{contexte}</p>
    </div>
  );
}
