import { Button, ButtonLink, SectionCard } from "@etic-insa/ui";
import { ArrowRightIcon, TriangleAlertIcon } from "lucide-react";
import { type ReactNode, useState } from "react";
import { adresseOnglet } from "../../lib/etudes";
import { analyseAttendUneDecision } from "../../lib/phasage";
import type { AnalysePhasage, CorrectionEtude, Etude, Incoherence } from "../../types/api";
import { EcartIncoherence } from "../incoherences/EcartIncoherence";
import { DialogueCorrection } from "./DialogueCorrection";

/** Natures qu'aligne chaque sorte de correction : la ligne qui porte son bouton. */
const NATURES_IDENTITE = new Set<Incoherence["nature"]>(["numero_divergent", "type_contradictoire"]);
const NATURES_MONTANTS = new Set<Incoherence["nature"]>(["montant_incoherent", "phasage_incoherent"]);

/** Une correction rattachée à la ligne de l'incohérence qu'elle lève, et le nom de son bouton. */
interface CorrectionPlacee {
  correction: CorrectionEtude;
  incoherenceId: number | null;
  bouton: string;
}

/**
 * Chaque correction proposée va sur **une** ligne (R16) : celle de la première incohérence de sa
 * transaction qu'elle lève. Celle d'une autre transaction rattache l'étude à celle-ci ; sur la
 * transaction de l'étude, elle aligne l'étude (numéro, type) ou les montants. Le libellé exact,
 * rédigé par le serveur, est dans la confirmation.
 */
function placerCorrections(
  etude: Etude,
  incoherences: readonly Incoherence[],
  corrections: readonly CorrectionEtude[],
): CorrectionPlacee[] {
  return corrections.map((correction) => {
    const siennes = incoherences.filter((i) => i.hubspot_deal_id === correction.hubspot_deal_id);
    const premiere = (natures?: Set<Incoherence["nature"]>) =>
      siennes.find((i) => !natures || natures.has(i.nature));
    if (correction.hubspot_deal_id !== etude.hubspot_deal_id) {
      const ligne = premiere();
      return { correction, incoherenceId: ligne?.id ?? null, bouton: "Rattacher à cette transaction" };
    }
    const identite = premiere(NATURES_IDENTITE);
    if (identite) return { correction, incoherenceId: identite.id, bouton: "Aligner sur HubSpot" };
    const montants = premiere(NATURES_MONTANTS);
    if (montants) return { correction, incoherenceId: montants.id, bouton: "Aligner les montants" };
    return { correction, incoherenceId: premiere()?.id ?? null, bouton: "Corriger" };
  });
}

/**
 * Le seul bloc de la fiche qui dit ce qui demande une action (R5) : incohérences
 * ouvertes avec la transaction (§5.1.1), montants que HubSpot ne permet pas de vérifier
 * (§15.37), analyse du phasage qui attend une décision. Rien à traiter : pas de bloc.
 *
 * Une incohérence se lève quand sa cause disparaît : correction dans HubSpot puis
 * synchronisation (MET-09), correction du JSON d'étude, ou la correction que le serveur propose
 * (ADM-06), sur la ligne qu'elle lève. Le lien de la transaction est dans l'en-tête, pas ici
 * (R16).
 */
export function ATraiter({
  etude,
  incoherences,
  corrections,
  verificationMontants,
  analyse,
  onReussite,
}: {
  etude: Etude;
  incoherences: readonly Incoherence[];
  corrections: readonly CorrectionEtude[];
  /** Annonce le retour d'une correction appliquée (R10) ; le bloc a pu disparaître avec elle. */
  onReussite: (message: string) => void;
  /** Message du serveur quand les montants n'ont pas pu être comparés, sinon `null`. */
  verificationMontants: string | null;
  analyse: AnalysePhasage | null | undefined;
}) {
  const [choisie, setChoisie] = useState<CorrectionPlacee | null>(null);
  const [ouverte, setOuverte] = useState(false);
  const analyseAttend = analyse != null && analyseAttendUneDecision(analyse.etat);
  const vide = incoherences.length === 0 && verificationMontants === null && !analyseAttend;
  // La correction qui vide le bloc garde son dialogue le temps qu'il se ferme.
  const dialogue = choisie && (
    <DialogueCorrection
      etude={etude}
      correction={choisie.correction}
      titre={choisie.bouton}
      ouvert={ouverte}
      onOuvertChange={setOuverte}
      onReussite={onReussite}
    />
  );
  const placees = placerCorrections(etude, incoherences, corrections);
  const bouton = (placee: CorrectionPlacee) => (
    <Button
      key={placee.correction.hubspot_deal_id}
      variant="outline"
      size="sm"
      onClick={() => {
        setChoisie(placee);
        setOuverte(true);
      }}
    >
      {placee.bouton}
    </Button>
  );
  const orphelines = placees.filter((placee) => placee.incoherenceId === null);

  // Même place dans l'arbre, bloc vide ou non : le dialogue n'est pas remonté.
  return (
    <>
      {/* Une carte comme les autres sections de la fiche ; l'icône seule porte l'alerte, et
          chaque écart a le cadre du tiroir des incohérences (`EcartIncoherence`). */}
      {!vide && (
        <SectionCard
          titre={
            <span className="flex items-center gap-2">
              <TriangleAlertIcon className="size-4 text-warning" aria-hidden="true" />
              À traiter
            </span>
          }
        >
          <ul className="flex w-full flex-col divide-y" aria-label="À traiter">
            {incoherences.map((incoherence) => {
              const action = placees.find((placee) => placee.incoherenceId === incoherence.id);
              return (
                <Ligne
                  key={incoherence.id}
                  titre={incoherence.nature_libelle}
                  action={action && bouton(action)}
                >
                  <EcartIncoherence incoherence={incoherence} />
                </Ligne>
              );
            })}
            {orphelines.length > 0 && (
              <Ligne titre="Correction proposée" action={<>{orphelines.map(bouton)}</>} />
            )}
            {verificationMontants !== null && (
              <Ligne titre="Montants non vérifiés">
                <p className="text-sm text-muted-foreground">{verificationMontants}</p>
              </Ligne>
            )}
            {analyseAttend && (
              <Ligne
                titre={`Analyse\xa0: ${analyse.etat_libelle.toLowerCase()}`}
                action={
                  <ButtonLink
                    href={adresseOnglet(etude.id, "phasage")}
                    variant="link"
                    size="inline"
                  >
                    Ouvrir l'analyse
                    <ArrowRightIcon data-icon="inline-end" aria-hidden="true" />
                  </ButtonLink>
                }
              />
            )}
          </ul>
        </SectionCard>
      )}
      {dialogue}
    </>
  );
}

function Ligne({
  titre,
  action,
  children,
}: {
  titre: string;
  action?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <li className="flex flex-col gap-2 py-4 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <span className="text-sm font-medium">{titre}</span>
        {action}
      </div>
      {children}
    </li>
  );
}
