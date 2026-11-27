import { Button, ButtonLink, SectionCard } from "@etic-insa/ui";
import { ArrowRightIcon, TriangleAlertIcon } from "lucide-react";
import { type ReactNode, useState } from "react";
import { useNomContact } from "../../hooks/useEtudes";
import { adresseOnglet, ongletDeDestination } from "../../lib/etudes";
import { analyseAttendUneDecision } from "../../lib/phasage";
import type {
  AnalysePhasage,
  CorrectionEtude,
  ReparationContenu,
  Etude,
  Incoherence,
} from "../../types/api";
import { EcartIncoherence } from "../incoherences/EcartIncoherence";
import { DialogueCorrection } from "./DialogueCorrection";

/** Une correction rattachée à la ligne de l'incohérence qu'elle lève. */
interface CorrectionPlacee {
  correction: CorrectionEtude;
  incoherenceId: number | null;
}

/** Identité d'une correction : une transaction peut en porter une par sens. */
const cleCorrection = (correction: CorrectionEtude) =>
  `${correction.hubspot_deal_id}:${correction.action}`;

/**
 * Chaque correction proposée va sur **une** ligne (R16) : celle de la première incohérence
 * affichée parmi celles que le serveur dit qu'elle lève ; aucune affichée, la première de sa
 * transaction ; aucune non plus, sous les autres.
 */
function placerCorrections(
  incoherences: readonly Incoherence[],
  corrections: readonly CorrectionEtude[],
): CorrectionPlacee[] {
  return corrections.map((correction) => {
    const levees = new Set(correction.incoherences_levees);
    const ligne =
      incoherences.find((incoherence) => levees.has(incoherence.id)) ??
      incoherences.find(
        (incoherence) => incoherence.hubspot_deal_id === correction.hubspot_deal_id,
      );
    return { correction, incoherenceId: ligne?.id ?? null };
  });
}

/**
 * Le seul bloc de la fiche qui dit ce qui demande une action (R5) : incohérences
 * ouvertes avec la transaction (§5.1.1), montants que HubSpot ne permet pas de vérifier
 * (§15.37), analyse du phasage qui attend une décision, contexte jamais importé (aucune analyse
 * appliquée). Rien à traiter : pas de bloc.
 *
 * Une incohérence se lève quand sa cause disparaît : correction dans HubSpot puis
 * synchronisation (MET-09), correction du JSON d'étude, ou la correction que le serveur propose
 * (ADM-06), sur la ligne qu'elle lève. Celle qui nomme des livrables ou des éléments client
 * rattachés à aucune phase (GEN-16), ou une répartition des JEH à reprendre, porte le bouton
 * servi par le serveur (« Rattacher aux phases », « Corriger la répartition des JEH »), qui
 * ouvre leur correction dans l'Aperçu — tant que le contenu se corrige. Le lien de la transaction est dans l'en-tête, pas ici (R16).
 */
export function ATraiter({
  etude,
  incoherences,
  corrections,
  verificationMontants,
  analyse,
  contexteManquant,
  onReussite,
  onReparer,
  onSynchroniser,
  synchronisationEnCours,
}: {
  etude: Etude;
  incoherences: readonly Incoherence[];
  corrections: readonly CorrectionEtude[];
  /** Annonce le retour d'une correction appliquée (R10) ; le bloc a pu disparaître avec elle. */
  onReussite: (message: string) => void;
  /** Ouvre la correction du contenu qui répare une incohérence (« Rattacher aux phases »,
   *  « Corriger la répartition des JEH ») ; `null` quand le contenu ne se corrige pas : pas de
   *  bouton. */
  onReparer: ((reparation: ReparationContenu) => void) | null;
  /** Le « Synchroniser » de l'en-tête, proposé aussi sur la ligne d'une incohérence que seule
   *  une synchronisation lève (`resynchronisable`). */
  onSynchroniser: () => void;
  synchronisationEnCours: boolean;
  /** Message du serveur quand les montants n'ont pas pu être comparés, sinon `null`. */
  verificationMontants: string | null;
  analyse: AnalysePhasage | null | undefined;
  /** `contexte_manquant` du JSON d'étude, faux sur l'onglet Analyse, qui importe le contexte. */
  contexteManquant: boolean;
}) {
  const nomContact = useNomContact();
  const [choisie, setChoisie] = useState<CorrectionPlacee | null>(null);
  const [ouverte, setOuverte] = useState(false);
  const analyseAttend = analyse != null && analyseAttendUneDecision(analyse.etat);
  // Une analyse ouverte dit déjà où en est l'import du contexte.
  const sansContexte =
    contexteManquant && !(analyse?.etat === "en_cours" || analyseAttend);
  const vide =
    incoherences.length === 0 && verificationMontants === null && !analyseAttend && !sansContexte;
  // La correction qui vide le bloc garde son dialogue le temps qu'il se ferme.
  const dialogue = choisie && (
    <DialogueCorrection
      etude={etude}
      correction={choisie.correction}
      titre={choisie.correction.action_libelle}
      ouvert={ouverte}
      onOuvertChange={setOuverte}
      onReussite={onReussite}
    />
  );
  const placees = placerCorrections(incoherences, corrections);
  const bouton = (placee: CorrectionPlacee) => (
    <Button
      key={cleCorrection(placee.correction)}
      variant="outline"
      size="sm"
      onClick={() => {
        setChoisie(placee);
        setOuverte(true);
      }}
    >
      {placee.correction.action_libelle}
    </Button>
  );
  /** Les boutons d'une ligne : la correction du contenu et la correction placée, ou rien. */
  const actionsLigne = (incoherence: Incoherence, placees: readonly CorrectionPlacee[]) => {
    const reparation = onReparer === null ? null : incoherence.reparation_contenu;
    const synchroniser = incoherence.resynchronisable;
    const destination = ongletDeDestination(incoherence.destination);
    if (placees.length === 0 && !reparation && !synchroniser && !destination) return null;
    return (
      <div className="flex flex-wrap gap-2">
        {reparation && onReparer && (
          <Button variant="outline" size="sm" onClick={() => onReparer(reparation)}>
            {reparation.libelle}
          </Button>
        )}
        {placees.map(bouton)}
        {destination && (
          <ButtonLink
            href={adresseOnglet(etude.id, destination.onglet)}
            variant="outline"
            size="sm"
          >
            {destination.libelle}
          </ButtonLink>
        )}
        {synchroniser && (
          <Button
            variant="outline"
            size="sm"
            enCours={synchronisationEnCours}
            onClick={onSynchroniser}
          >
            Synchroniser
          </Button>
        )}
      </div>
    );
  };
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
            {incoherences.map((incoherence) => (
              <Ligne
                key={incoherence.id}
                titre={incoherence.nature_libelle}
                action={actionsLigne(
                  incoherence,
                  placees.filter((placee) => placee.incoherenceId === incoherence.id),
                )}
              >
                <EcartIncoherence incoherence={incoherence} />
                {placees
                  .filter(
                    (placee) =>
                      placee.incoherenceId !== null &&
                      placee.incoherenceId !== incoherence.id &&
                      placee.correction.incoherences_levees.includes(incoherence.id),
                  )
                  .map((placee) => (
                    <p
                      key={cleCorrection(placee.correction)}
                      className="text-sm text-muted-foreground"
                    >
                      Levée aussi par «&nbsp;{placee.correction.action_libelle}&nbsp;», plus haut.
                    </p>
                  ))}
                {incoherence.contacts_a_associer.length > 0 && (
                  <p className="text-sm font-medium">
                    À associer&nbsp;: {incoherence.contacts_a_associer.map(nomContact).join(", ")}
                  </p>
                )}
              </Ligne>
            ))}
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
            {sansContexte && (
              <Ligne
                titre="Contexte manquant"
                action={
                  <ButtonLink href={adresseOnglet(etude.id, "phasage")} variant="outline" size="sm">
                    Importer le contexte
                  </ButtonLink>
                }
              >
                <p className="text-sm text-muted-foreground">
                  Aucune analyse n'a encore été appliquée à cette étude&nbsp;: les documents
                  générés auront de nombreuses données manquantes.
                </p>
              </Ligne>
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
