import { useState } from "react";
import { useCorrigerAvantGeneration } from "../../hooks/useGeneration";
import { useSaisieSignalee } from "../../hooks/useSaisies";
import { refusRepartitionASaisir } from "../../lib/generation";
import type {
  ApercuGeneration,
  DemandeElementsClient,
  DemandeLivrables,
  DemandePhases,
  IncoherencePrevue,
} from "../../types/api";
import { Button } from "../Button";
import { EditeurCorrections } from "../corrections/EditeurCorrections";
import { EcartIncoherence } from "../EcartIncoherence";

/**
 * GEN-17 — la fenêtre de correction des phases, des livrables et des éléments client, dans
 * l'aperçu de la génération : les demandes `phases`, `livrables` et `elements_client` que le
 * serveur sert d'après la nature du type, rendues par un seul éditeur.
 *
 * Elle s'enregistre À PART et AVANT la génération (§5.7) : la réponse porte l'aperçu
 * recalculé, qui remplace celui de l'écran (`onApercu`), et les incohérences que la correction
 * crée — annoncées ici (MET-17). Un phasage incohérent rend ensuite l'aperçu recalculé non
 * générable, qui le dit parmi ses incohérences ouvertes (MET-10).
 *
 * Seule exception, refusée sans rien écrire : une répartition qui omet un intervenant de la
 * transaction relue (ajouté dans HubSpot pendant que la fenêtre était ouverte,
 * `refusRepartitionASaisir`). La vérification repart (`onRevalider`) et l'éditeur, resté
 * ouvert, garde la saisie : il ajoute le nouvel intervenant à la répartition de chaque phase
 * — elle se lit et s'envoie d'après les intervenants servis —, et une ligne dit d'y saisir sa
 * part. Tout autre refus de la correction garde l'aperçu, refus affiché.
 */
export function CorrectionGeneration({
  apercu,
  phases,
  livrables,
  elementsClient = null,
  occupe,
  onApercu,
  onRevalider,
}: {
  apercu: ApercuGeneration;
  phases: DemandePhases | null;
  livrables: DemandeLivrables | null;
  elementsClient?: DemandeElementsClient | null;
  occupe: boolean;
  onApercu: (apercu: ApercuGeneration) => void;
  onRevalider: () => void;
}) {
  const correction = useCorrigerAvantGeneration(String(apercu.etude_id));
  const [ouverte, setOuverte] = useState(false);
  const [annoncees, setAnnoncees] = useState<IncoherencePrevue[] | null>(null);
  // Les intervenants servis à l'ouverture : ceux qu'un aperçu relancé ajoute sont signalés.
  const [intervenantsOuverture, setIntervenantsOuverture] = useState<readonly string[]>([]);
  // Ouverte, la correction retient « Générer » : la saisie serait perdue sans un mot.
  useSaisieSignalee("correction", ouverte);
  const intervenants = phases?.intervenants ?? [];
  const ajoutes = intervenants.filter((contact) => !intervenantsOuverture.includes(contact));

  const listes = [
    phases ? "Phases" : null,
    livrables ? "livrables" : null,
    elementsClient ? "éléments client" : null,
  ].filter((liste): liste is string => liste !== null);
  const titre = capitaliser(enumerer(listes));
  const resume = [
    phases ? compte(phases.phases.length, "phase", "phases") : null,
    livrables ? compte(livrables.livrables.length, "livrable", "livrables") : null,
    elementsClient
      ? compte(elementsClient.elements_client.length, "élément client", "éléments client")
      : null,
  ]
    .filter(Boolean)
    .join(", ");
  // Phases auxquelles rattacher un livrable ou un élément, quand les phases ne se corrigent pas.
  const optionsPhases = livrables?.phases ?? elementsClient?.phases ?? [];

  return (
    <div className="rounded-lg border border-line px-4 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-ink">
          <span className="font-semibold">{titre}</span>
          <span className="ml-2 text-muted">{resume}</span>
        </p>
        {!ouverte && (
          <Button
            taille="sm"
            disabled={occupe}
            onClick={() => {
              correction.reset();
              setIntervenantsOuverture(intervenants);
              setOuverte(true);
            }}
          >
            Corriger
          </Button>
        )}
      </div>

      {annoncees !== null && !ouverte && <Annonce incoherences={annoncees} />}

      {ouverte && (
        <div className="mt-3">
          {ajoutes.length > 0 && (
            <p role="status" className="mb-3 text-sm text-warn">
              {ajoutes.length === 1
                ? "Un intervenant a été ajouté à la transaction : saisissez sa part des JEH."
                : "Des intervenants ont été ajoutés à la transaction : saisissez leur part des JEH."}
            </p>
          )}
          <EditeurCorrections
            phases={phases?.phases ?? null}
            livrables={livrables?.livrables ?? null}
            elementsClient={elementsClient?.elements_client ?? null}
            optionsPhases={optionsPhases}
            intervenants={intervenants}
            repartitionStricte={false}
            avertissement="Enregistrer modifie le JSON d'étude."
            libelleEnregistrer="Enregistrer la correction"
            occupe={correction.isPending}
            erreur={correction.error}
            onAnnuler={() => setOuverte(false)}
            onEnregistrer={(corps) =>
              correction.mutate(
                {
                  type_document_id: apercu.type_document_id,
                  // Le document d'origine de l'aperçu : le BC d'un BC rectificatif (§15.27).
                  document_parent_id: apercu.cible.document_parent_id,
                  hubspot_contact_id: apercu.cible.hubspot_contact_id,
                  livrable_id: apercu.cible.livrable_id,
                  confirmation: true,
                  ...corps,
                },
                {
                  onSuccess: (resultat) => {
                    setAnnoncees(resultat.incoherences_creees);
                    setOuverte(false);
                    onApercu(resultat.apercu);
                  },
                  onError: (erreur) => {
                    if (refusRepartitionASaisir(erreur)) onRevalider();
                  },
                },
              )
            }
          />
        </div>
      )}
    </div>
  );
}

function compte(nombre: number, singulier: string, pluriel: string): string {
  return `${nombre} ${nombre > 1 ? pluriel : singulier}`;
}

/** « Phases, livrables et éléments client ». */
function enumerer(listes: readonly string[]): string {
  if (listes.length < 2) return listes.join("");
  return `${listes.slice(0, -1).join(", ")} et ${listes[listes.length - 1]}`;
}

function capitaliser(texte: string): string {
  return texte.charAt(0).toUpperCase() + texte.slice(1);
}

/** Ce que la correction enregistrée a créé : des incohérences annoncées. Si elles refusent la
 *  génération, l'aperçu recalculé le dit. */
function Annonce({ incoherences }: { incoherences: IncoherencePrevue[] }) {
  if (incoherences.length === 0) {
    return (
      <p role="status" className="mt-2 text-sm text-ok">
        Correction enregistrée.
      </p>
    );
  }
  return (
    <div role="status" className="mt-2 rounded-md border border-warn/30 bg-warn/5 px-3 py-2">
      <p className="text-sm text-ink">
        {incoherences.length === 1
          ? "Correction enregistrée. Elle crée une incohérence :"
          : `Correction enregistrée. Elle crée ${incoherences.length} incohérences :`}
      </p>
      <ul className="mt-2 space-y-3">
        {incoherences.map((incoherence, index) => (
          <li key={`${incoherence.nature_libelle}-${index}`}>
            <p className="text-sm font-medium text-ink">{incoherence.nature_libelle}</p>
            <EcartIncoherence comparaison={incoherence.comparaison} message={incoherence.message} />
          </li>
        ))}
      </ul>
    </div>
  );
}
