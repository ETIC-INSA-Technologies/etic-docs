import { Alert, AlertDescription, Button, compte } from "@etic-insa/ui";
import type { SimulationEtudeJson } from "../../types/api";
import { ListeIncoherencesPrevues } from "./ListeIncoherencesPrevues";

/** Nom affichable d'une source dont le contrôle dépend. Une seule aujourd'hui ;
 *  un nom inconnu s'affiche tel quel plutôt que d'être tu. */
const NOMS_SOURCES: Record<string, string> = { hubspot: "HubSpot" };

/**
 * Barre de confirmation (MET-17) — élément léger, JAMAIS une fenêtre bloquante :
 * la saisie reste lisible et modifiable juste au-dessus de ce qu'on confirme.
 *
 * Elle dit trois choses distinctes, et la distinction est le cœur du sujet :
 *   • les incohérences que la modification créera — annoncées, jamais bloquantes :
 *     l'administrateur tranche, et une synchronisation ultérieure les lèvera ;
 *   • l'absence d'écart, qui n'a de sens que si le contrôle a EU LIEU ;
 *   • l'impossibilité de contrôler, quand la source est injoignable : une liste
 *     d'incohérences vide ne veut alors rien dire, et le taire ferait confirmer
 *     sans filet quelqu'un qui croit avoir un filet.
 */
export function BarreConfirmationJson({
  annonce,
  champsRecalcules,
  champsHubspot,
  occupe,
  onConfirmer,
  onAbandonner,
}: {
  annonce: SimulationEtudeJson;
  champsRecalcules: string[];
  /** Champs modifiés sous un bloc que HubSpot réécrit à la synchronisation. */
  champsHubspot: string[];
  occupe: boolean;
  onConfirmer: () => void;
  onAbandonner: () => void;
}) {
  const incoherences = annonce.incoherences_prevues ?? [];
  const sourcesIndisponibles = annonce.sources_indisponibles ?? [];

  return (
    <div className="flex flex-col gap-3 rounded-lg border bg-muted/40 px-4 py-3">
      <p className="text-sm font-medium">Avant d'enregistrer</p>

      <div role="status" className="flex flex-col gap-2">
        {sourcesIndisponibles.length > 0 ? (
          <Alert variant="warning">
            <AlertDescription>
              <p>
                Cohérence non vérifiée :{" "}
                {sourcesIndisponibles.map((source) => NOMS_SOURCES[source] ?? source).join(", ")}{" "}
                est injoignable.
              </p>
              <p>Le contrôle n'a pas pu avoir lieu. L'enregistrement reste possible.</p>
            </AlertDescription>
          </Alert>
        ) : incoherences.length === 0 ? (
          <p className="text-sm text-success">
            Cohérence vérifiée : cette modification ne crée aucune incohérence.
          </p>
        ) : (
          <Alert variant="warning" role="status">
            <AlertDescription>
              <p>
                {`Cette modification créera ${compte(incoherences.length, "incohérence")}\xa0:`}
              </p>
              <ListeIncoherencesPrevues incoherences={incoherences} className="mt-2" />
              <p className="mt-1">Vous pouvez enregistrer malgré tout.</p>
            </AlertDescription>
          </Alert>
        )}

        {champsHubspot.length > 0 && (
          <Alert variant="warning" role="status">
            <AlertDescription>
              <p>
                Ces valeurs viennent de HubSpot et seront réécrites à la prochaine
                synchronisation&nbsp;:
              </p>
              <ul className="mt-1 flex flex-col gap-0.5 font-mono text-xs">
                {champsHubspot.map((chemin) => (
                  <li key={chemin}>{chemin}</li>
                ))}
              </ul>
              <p className="mt-1">
                Le nombre de JEH et les montants se corrigent dans les phases (onglet
                «&nbsp;Aperçu&nbsp;», bouton «&nbsp;Corriger&nbsp;»). Les dates et la garantie peuvent ensuite être écrites
                dans HubSpot depuis l'incohérence ouverte («&nbsp;Écrire dans HubSpot&nbsp;»).
              </p>
            </AlertDescription>
          </Alert>
        )}

        {champsRecalcules.length > 0 && (
          <div className="text-sm">
            <p>Ces champs seront recalculés ; le reste de la saisie sera enregistré tel quel&nbsp;:</p>
            <ul className="mt-1 flex flex-col gap-0.5 font-mono text-xs">
              {champsRecalcules.map((chemin) => (
                <li key={chemin}>{chemin}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <div className="flex flex-wrap gap-2">
        <Button
          // « Vérifier les modifications » vient de passer au second plan : sans ce
          // déplacement, le focus clavier retomberait sur la page, loin de l'action à faire.
          autoFocus
          enCours={occupe}
          onClick={onConfirmer}
        >
          Confirmer l'enregistrement
        </Button>
        <Button variant="ghost" disabled={occupe} onClick={onAbandonner}>
          Annuler
        </Button>
      </div>
    </div>
  );
}
