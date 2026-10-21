import { useState } from "react";
import type { ChoixAcompte } from "../../hooks/useGeneration";
import { MOTIF_SAISIE_EN_COURS, SaisiesContext, useSaisies } from "../../hooks/useSaisies";
import type { AvenantDemande } from "../../lib/avenants";
import { grouperDonneesManquantes, type RefusConfirmation } from "../../lib/generation";
import type {
  ApercuGeneration,
  DonneeManquante,
  IncoherencePrevue,
  Regeneration,
} from "../../types/api";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { Card, CardBody, CardHeader, Donnee } from "../Card";
import { EcartIncoherence } from "../EcartIncoherence";
import { ErrorState } from "../ErrorState";
import { DemandesGeneration, DocumentConcerne, type ReponseDemande } from "./DemandesGeneration";

/**
 * L'aperçu : ce que la génération produirait, et rien de plus qu'elle ne produirait.
 *
 * Ce que la fenêtre demande — un intervenant ou un livrable à désigner, une confirmation —
 * vient du serveur (`demandes`, §5.7), et se rend par `DemandesGeneration`.
 *
 * Il porte aussi les refus de la génération elle-même, quand les données ont changé entre la
 * vérification et le clic : ils sont rendus par les MÊMES blocs, parce qu'ils disent la même
 * chose — ce n'est pas une panne, c'est l'aperçu qui a vieilli.
 *
 * « Générer » attend que tout soit posé : aucune action en vol (`occupe`), aucune saisie
 * ouverte et non enregistrée dans une fenêtre (`useSaisies`), qui serait perdue sans un mot,
 * et, pour doubler un document envoyé ou signé, la case cochée sur CET aperçu (GEN-06).
 */
export function ApercuGenere({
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
  onGenerer: (confirmation: boolean) => void;
  onRevalider: () => void;
  refusManquantes: DonneeManquante[];
  refusConfirmation: RefusConfirmation | null;
  erreurGeneration: unknown;
}) {
  // Le refus de la génération fait foi sur l'aperçu : il est plus récent que lui.
  const manquantes =
    refusManquantes.length > 0 ? refusManquantes : apercu.donnees_manquantes;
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
  const saisies = useSaisies();
  const pret = !perime && !occupe && apercu.generation_possible;
  const generationPossible = pret && (!confirmationDue || accordDonne) && !saisies.enCours;
  const designationAttendue =
    demandes.some(
      (demande) =>
        (demande.sorte === "intervenant" && demande.hubspot_contact_id === null) ||
        (demande.sorte === "livrable" && demande.livrable_id === null),
    ) ||
    (pret && confirmationDue && !accordDonne);

  return (
    <Card>
      <CardHeader
        titre={`${apercu.type_code_affiche} — ${apercu.type_libelle}`}
        actions={<Badge ton="neutre">{apercu.famille_libelle}</Badge>}
      />
      <CardBody className="space-y-4">
        <dl className="grid gap-4 sm:grid-cols-2">
          <Donnee libelle="Nom du fichier">
            <span className="break-words">{apercu.nom_fichier}</span>
          </Donnee>
          <Donnee libelle="Prêt à générer">
            {pret && !designationAttendue ? (
              <Badge ton="ok">Oui</Badge>
            ) : designationAttendue ? (
              <Badge ton="warn">Choix à faire ci-dessous</Badge>
            ) : incoherences.length > 0 ? (
              <Badge ton="warn">Incohérence à corriger</Badge>
            ) : manquantes.length > 0 ? (
              <Badge ton="warn">
                {manquantes.length} donnée{manquantes.length > 1 ? "s" : ""} à compléter
              </Badge>
            ) : (
              <Badge ton="neutre">Vérification…</Badge>
            )}
          </Donnee>
        </dl>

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
          />
        </SaisiesContext>

        {sourcesIndisponibles.length > 0 && (
          <p className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-sm text-ink">
            Une source externe n'a pas répondu pendant la vérification : les données qu'elle
            fournit peuvent apparaître comme manquantes alors qu'elles existent. Réessayez dans
            quelques instants avant de corriger quoi que ce soit.
          </p>
        )}

        {incoherences.length > 0 && <IncoherencesOuvertes incoherences={incoherences} />}

        {manquantes.length > 0 && (
          <DonneesManquantes donnees={manquantes} perime={perime} onRevalider={onRevalider} />
        )}

        {apercu.regeneration?.issue === "remplacement" && !confirmationDue && (
          <BlocRemplacement regeneration={apercu.regeneration} />
        )}

        {erreurGeneration ? <ErrorState erreur={erreurGeneration} compact /> : null}

        <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
          <Button
            variante="primaire"
            disabled={!generationPossible}
            occupe={enCours}
            // `confirmation` n'est posée que lorsque la régénération l'exige : la poser sans
            // qu'elle soit due ne change rien, mais laisserait croire qu'elle a été demandée.
            onClick={() => onGenerer(confirmationDue)}
          >
            Générer le document
          </Button>
          {saisies.enCours ? (
            <span className="text-xs text-muted">{MOTIF_SAISIE_EN_COURS}</span>
          ) : (
            !generationPossible &&
            (manquantes.length > 0 || incoherences.length > 0) && (
              <span className="text-xs text-muted">
                Corrigez les données ci-dessus, puis relancez la vérification.
              </span>
            )
          )}
        </div>
      </CardBody>
    </Card>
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
  donnees,
  perime,
  onRevalider,
}: {
  donnees: DonneeManquante[];
  perime: boolean;
  onRevalider: () => void;
}) {
  return (
    <div role="alert" className="rounded-lg border border-warn/30 bg-warn/5 px-4 py-3">
      <p className="text-sm font-semibold text-warn">
        {perime
          ? "La génération a été refusée : des données manquent"
          : "Ce document ne peut pas être généré en l'état"}
      </p>
      {perime && (
        <p className="mt-1 max-w-prose text-sm text-ink">
          Les données ont changé depuis la vérification. Aucun fichier n'a été créé.
        </p>
      )}
      <div className="mt-3 space-y-3">
        {grouperDonneesManquantes(donnees).map((groupe) => (
          <div key={groupe.cle}>
            <p className="text-xs font-semibold tracking-wide text-muted uppercase">
              {groupe.libelle}
            </p>
            <ul className="mt-1 space-y-1.5">
              {groupe.elements.map((donnee) => (
                <li key={`${donnee.cle}-${donnee.libelle}`} className="text-sm">
                  <span className="font-medium text-ink">{donnee.libelle}</span>
                  <span className="ml-2 font-mono text-xs text-muted">{donnee.cle}</span>
                  <p className="max-w-prose text-sm text-ink">{donnee.message}</p>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      {perime && (
        <div className="mt-3">
          <Button taille="sm" variante="secondaire" onClick={onRevalider}>
            Relancer la vérification
          </Button>
        </div>
      )}
    </div>
  );
}

/**
 * GEN-06 — un brouillon généré de ce type existe déjà : il CÈDE SA PLACE, son fichier partant
 * à la corbeille du Drive, sans rien demander. Un document envoyé ou signé, lui, est une
 * demande de confirmation (`DemandesGeneration`).
 */
function BlocRemplacement({ regeneration }: { regeneration: Regeneration }) {
  return (
    <div className="rounded-lg border border-info/30 bg-info/5 px-4 py-3">
      <p className="text-sm font-semibold text-info">
        Un brouillon de ce type existe déjà : il sera remplacé
      </p>
      <p className="mt-1 max-w-prose text-sm text-ink">{regeneration.message}</p>
      <DocumentConcerne regeneration={regeneration} />
    </div>
  );
}

/**
 * MET-10 — une incohérence ouverte refuse la génération : le JSON ne concorde pas avec la
 * transaction. L'aperçu s'ouvre quand même, pour servir la correction qui la répare ; il la
 * rédige comme l'écran des incohérences.
 */
function IncoherencesOuvertes({ incoherences }: { incoherences: IncoherencePrevue[] }) {
  return (
    <div role="alert" className="rounded-lg border border-warn/30 bg-warn/5 px-4 py-3">
      <p className="text-sm font-semibold text-warn">
        Ce document ne peut pas être généré tant que l'étude est incohérente
      </p>
      <ul className="mt-2 space-y-3">
        {incoherences.map((incoherence, index) => (
          <li key={`${incoherence.nature}-${index}`}>
            <p className="text-sm font-medium text-ink">{incoherence.nature_libelle}</p>
            <EcartIncoherence comparaison={incoherence.comparaison} message={incoherence.message} />
          </li>
        ))}
      </ul>
    </div>
  );
}

