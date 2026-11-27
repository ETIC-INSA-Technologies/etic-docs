import { useState } from "react";
import {
  Alert,
  AlertDescription,
  AlertTitle,
  Badge,
  Button,
  ButtonLink,
  DetailItem,
  DetailList,
  ErrorBanner,
  SectionCard,
  StatusBadge,
  TooltipButton,
  compte,
} from "@etic-insa/ui";
import type { ChoixAcompte } from "../../hooks/useGeneration";
import { MOTIF_SAISIE_EN_COURS, SaisiesContext, useSaisies } from "../../hooks/useSaisies";
import type { AvenantDemande } from "../../lib/avenants";
import { adresseOnglet, ongletDeDestination } from "../../lib/etudes";
import { grouperDonneesManquantes, type RefusConfirmation } from "../../lib/generation";
import { libelleTypeDocument } from "../../lib/typesDocument";
import type {
  ApercuGeneration,
  DonneeManquante,
  IncoherencePrevue,
  Regeneration,
} from "../../types/api";
import { ListeIncoherencesPrevues } from "../etude/ListeIncoherencesPrevues";
import { DemandesGeneration, DocumentConcerne, type ReponseDemande } from "./DemandesGeneration";

/**
 * L'aperçu : ce que la génération produirait, et rien de plus qu'elle ne produirait.
 *
 * Ce que la page demande — un intervenant ou un livrable à désigner, une confirmation —
 * vient du serveur (`demandes`, §5.7), et se rend par `DemandesGeneration`.
 *
 * Il porte aussi les refus de la génération elle-même, quand les données ont changé entre la
 * vérification et le clic : ils sont rendus par les MÊMES blocs, parce qu'ils disent la même
 * chose — ce n'est pas une panne, c'est l'aperçu qui a vieilli.
 *
 * « Générer le document » attend que tout soit posé, et dit ce qui manque encore (`verrou`) :
 * aucune action en vol, aucune saisie ouverte et non enregistrée (`useSaisies`), qui serait
 * perdue sans un mot, et, pour doubler un document envoyé ou signé, la case cochée sur CET
 * aperçu (GEN-06) ; de même pour générer sans la photo d'un membre (GEN-19).
 */
export function ApercuGenere({
  etudeId,
  apercu,
  onFaireAvenant,
  onRepondre,
  onApercu,
  occupe,
  verification,
  enCours,
  onGenerer,
  onRevalider,
  refusManquantes,
  refusConfirmation: refus,
  erreurGeneration,
  enregistrementAcompte,
  erreurAcompte,
  onEnregistrerAcompte,
}: {
  /** L'étude, dont un onglet peut porter la correction d'une donnée manquante. */
  etudeId: string;
  apercu: ApercuGeneration;
  onFaireAvenant: (demande: AvenantDemande) => void;
  /** Réponse à une désignation : la vérification repart aussitôt. */
  onRepondre: (reponse: ReponseDemande) => void;
  /** Aperçu recalculé par une correction enregistrée (GEN-17) : il remplace l'actuel. */
  onApercu: (apercu: ApercuGeneration) => void;
  /** Vrai pendant l'enregistrement de l'acompte (GEN-18). */
  enregistrementAcompte: boolean;
  erreurAcompte: unknown;
  /** Enregistre l'acompte ; l'aperçu recalculé par le serveur remplace celui-ci. */
  onEnregistrerAcompte: (choix: ChoixAcompte) => void;
  /** Vrai tant qu'une action de génération est en vol, quelle qu'elle soit. */
  occupe: boolean;
  /** Vrai pendant une vérification : l'aperçu affiché est en passe d'être remplacé. */
  verification: boolean;
  enCours: boolean;
  /** `forcer` : générer malgré les données manquantes, leurs balises laissées en clair. */
  onGenerer: (confirmation: boolean, sansPhoto: boolean, forcer: boolean) => void;
  onRevalider: () => void;
  refusManquantes: DonneeManquante[];
  refusConfirmation: RefusConfirmation | null;
  erreurGeneration: unknown;
}) {
  // Le refus de la génération fait foi sur l'aperçu : il est plus récent que lui.
  const manquantes = refusManquantes.length > 0 ? refusManquantes : apercu.donnees_manquantes;
  const sourcesIndisponibles = apercu.sources_indisponibles;
  const perime = refusManquantes.length > 0;
  const incoherences = apercu.incoherences_ouvertes;
  // Celles du serveur : un refus de confirmation fait revérifier, et l'aperçu rafraîchi porte
  // la demande de confirmation (`GenerationEtude`).
  const demandes = apercu.demandes;
  const confirmationDue = demandes.some((demande) => demande.sorte === "confirmation");
  // L'accord ne vaut que pour l'aperçu sur lequel il a été donné : un aperçu recalculé le retire.
  const [accordDonnePour, setAccordDonnePour] = useState<ApercuGeneration | null>(null);
  const accordDonne = accordDonnePour === apercu;
  // GEN-19 : générer sans la photo d'un membre demande aussi un accord, sur CET aperçu.
  const sansPhotoDue = demandes.some((demande) => demande.sorte === "sans_photo");
  const [accordSansPhotoPour, setAccordSansPhotoPour] = useState<ApercuGeneration | null>(null);
  const accordSansPhoto = accordSansPhotoPour === apercu;
  const accordsDonnes = (!confirmationDue || accordDonne) && (!sansPhotoDue || accordSansPhoto);
  const saisies = useSaisies();
  const pret = !perime && !occupe && apercu.generation_possible;
  const generationPossible = pret && accordsDonnes && !saisies.enCours;
  // GEN-21 : le serveur dit si seules des données manquantes retiennent la génération, et si
  // le compte (`manage`) peut la forcer ; le refus d'une génération rend cet aperçu périmé.
  const forcable = apercu.generation_forcable && !perime;
  const forcagePossible = forcable && !occupe && accordsDonnes && !saisies.enCours;
  const designationAttendue =
    demandes.some(
      (demande) =>
        (demande.sorte === "intervenant" && demande.hubspot_contact_id === null) ||
        (demande.sorte === "livrable" && demande.livrable_id === null),
    ) ||
    (pret && !accordsDonnes);

  // Ce qui retient « Générer », dit sur le bouton (R14).
  const verrou = generationPossible
    ? undefined
    : saisies.enCours
      ? MOTIF_SAISIE_EN_COURS
      : designationAttendue
        ? "Faites d'abord les choix demandés."
        : manquantes.length > 0 || incoherences.length > 0
          ? "Corrigez les données ci-dessus, puis relancez la vérification."
          : occupe
            ? "Une action est en cours."
            : undefined;
  const verrouForcage = saisies.enCours
    ? MOTIF_SAISIE_EN_COURS
    : !accordsDonnes
      ? "Faites d'abord les choix demandés."
      : undefined;

  return (
    <SectionCard
      titre={libelleTypeDocument({
        code_affiche: apercu.type_code_affiche,
        libelle: apercu.type_libelle,
      })}
      actions={<Badge variant="outline">{apercu.famille_libelle}</Badge>}
    >
      <div className="flex flex-col gap-4">
        <DetailList>
          <DetailItem libelle="Nom du fichier">
            <span className="break-words">{apercu.nom_fichier}</span>
          </DetailItem>
          <DetailItem libelle="Prêt à générer">
            {pret && !designationAttendue ? (
              <StatusBadge ton="success">Oui</StatusBadge>
            ) : designationAttendue ? (
              <StatusBadge ton="warning">Choix à faire ci-dessous</StatusBadge>
            ) : incoherences.length > 0 ? (
              <StatusBadge ton="warning">Incohérence à corriger</StatusBadge>
            ) : manquantes.length > 0 ? (
              <StatusBadge ton="warning">
                {compte(manquantes.length, "donnée")} à compléter
              </StatusBadge>
            ) : (
              <StatusBadge>Vérification…</StatusBadge>
            )}
          </DetailItem>
        </DetailList>

        <SaisiesContext value={saisies.signaler}>
          <DemandesGeneration
            apercu={apercu}
            onApercu={onApercu}
            onRevalider={onRevalider}
            demandes={demandes}
            regeneration={apercu.regeneration}
            refus={refus}
            occupe={occupe || verification || enCours || enregistrementAcompte}
            onRepondre={onRepondre}
            onFaireAvenant={onFaireAvenant}
            enregistrementAcompte={enregistrementAcompte}
            erreurAcompte={erreurAcompte}
            onEnregistrerAcompte={onEnregistrerAcompte}
            accordRegeneration={accordDonne}
            onAccorderRegeneration={(accorde) => setAccordDonnePour(accorde ? apercu : null)}
            accordSansPhoto={accordSansPhoto}
            onAccorderSansPhoto={(accorde) => setAccordSansPhotoPour(accorde ? apercu : null)}
          />
        </SaisiesContext>

        {sourcesIndisponibles.length > 0 && (
          <Alert variant="warning">
            <AlertDescription>
              Une source externe n'a pas répondu pendant la vérification : les données qu'elle
              fournit peuvent apparaître comme manquantes alors qu'elles existent. Réessayez dans
              quelques instants avant de corriger quoi que ce soit.
            </AlertDescription>
          </Alert>
        )}

        {incoherences.length > 0 && <IncoherencesOuvertes incoherences={incoherences} />}

        {manquantes.length > 0 && (
          <DonneesManquantes
            etudeId={etudeId}
            donnees={manquantes}
            perime={perime}
            forcable={forcable}
            onRevalider={onRevalider}
          />
        )}

        {apercu.regeneration?.issue === "remplacement" && !confirmationDue && (
          <BlocRemplacement regeneration={apercu.regeneration} />
        )}

        {erreurGeneration ? <ErrorBanner erreur={erreurGeneration} /> : null}

        <div className="flex flex-wrap items-center gap-2 border-t pt-4">
          <TooltipButton
            verrou={verrou}
            disabled={!generationPossible}
            enCours={enCours}
            // `confirmation` n'est posée que lorsque la régénération l'exige : la poser sans
            // qu'elle soit due ne change rien, mais laisserait croire qu'elle a été demandée.
            // `sans_photo` de même, posé seulement quand l'aperçu le demande.
            onClick={() => onGenerer(confirmationDue, sansPhotoDue, false)}
          >
            Générer le document
          </TooltipButton>
          {forcable && (
            <TooltipButton
              variant="outline"
              verrou={forcagePossible ? undefined : (verrouForcage ?? "Une action est en cours.")}
              disabled={!forcagePossible}
              enCours={enCours}
              infobulle="Les données manquantes resteront sous forme de balise dans le document."
              onClick={() => onGenerer(confirmationDue, sansPhotoDue, true)}
            >
              Générer quand même
            </TooltipButton>
          )}
        </div>
      </div>
    </SectionCard>
  );
}

/**
 * GEN-04 — ce qui manque, groupé par l'endroit où le corriger.
 *
 * Le libellé de la donnée, sa provenance et la phrase d'action sont rédigés par le serveur :
 * ils sont affichés tels quels. Reformuler « aucun contact ne tient ce rôle » en « donnée
 * absente » ferait perdre exactement ce qui permet de la corriger.
 */
function DonneesManquantes({
  etudeId,
  donnees,
  perime,
  forcable,
  onRevalider,
}: {
  etudeId: string;
  donnees: DonneeManquante[];
  perime: boolean;
  /** GEN-21 : la génération peut être forcée, ces données restant en balise. */
  forcable: boolean;
  onRevalider: () => void;
}) {
  return (
    <Alert variant="warning">
      <AlertTitle>
        {perime
          ? "La génération a été refusée\xa0: des données manquent"
          : forcable
            ? "Des données manquent pour ce document"
            : "Ce document ne peut pas être généré en l'état"}
      </AlertTitle>
      <AlertDescription>
        {perime && <p>Les données ont changé depuis la vérification. Aucun fichier n'a été créé.</p>}
        {forcable && (
          <p>
            Vous pouvez aussi le générer quand même&nbsp;: ces données resteront sous forme de
            balise dans le document.
          </p>
        )}
        <div className="mt-2 flex w-full flex-col gap-3">
          {grouperDonneesManquantes(donnees).map((groupe) => (
            <div key={groupe.cle}>
              <p className="font-medium text-foreground">{groupe.libelle}</p>
              <ul className="mt-1 flex flex-col gap-1.5">
                {groupe.elements.map((donnee) => {
                  // Seuls les onglets que la fiche a aussi : l'analyse, les documents.
                  const destination = ongletDeDestination(donnee.destination);
                  return (
                    <li key={`${donnee.cle}-${donnee.libelle}`}>
                      <span className="font-medium text-foreground">{donnee.libelle}</span>
                      <p>{donnee.message}</p>
                      {destination && (
                        <ButtonLink
                          href={adresseOnglet(etudeId, destination.onglet)}
                          variant="outline"
                          size="sm"
                          className="mt-1"
                        >
                          {destination.libelle}
                        </ButtonLink>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </div>
        {perime && (
          <Button size="sm" variant="outline" className="mt-3" onClick={onRevalider}>
            Relancer la vérification
          </Button>
        )}
      </AlertDescription>
    </Alert>
  );
}

/**
 * GEN-06 — un brouillon généré de ce type existe déjà : il CÈDE SA PLACE, son fichier partant
 * à la corbeille du Drive, sans rien demander. Un document envoyé ou signé, lui, est une
 * demande de confirmation (`DemandesGeneration`).
 */
function BlocRemplacement({ regeneration }: { regeneration: Regeneration }) {
  return (
    <Alert variant="info">
      <AlertTitle>Un brouillon de ce type existe déjà&nbsp;: il sera remplacé</AlertTitle>
      <AlertDescription>
        <p>{regeneration.message}</p>
        <DocumentConcerne regeneration={regeneration} />
      </AlertDescription>
    </Alert>
  );
}

/**
 * MET-10 — une incohérence ouverte refuse la génération : le JSON ne concorde pas avec la
 * transaction. L'aperçu s'ouvre quand même, pour servir la correction qui la répare.
 */
function IncoherencesOuvertes({ incoherences }: { incoherences: IncoherencePrevue[] }) {
  return (
    <Alert variant="warning">
      <AlertTitle>Ce document ne peut pas être généré tant que l'étude est incohérente</AlertTitle>
      <AlertDescription>
        <ListeIncoherencesPrevues incoherences={incoherences} className="mt-1" />
      </AlertDescription>
    </Alert>
  );
}
