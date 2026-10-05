import type { SimulationEtudeJson } from "../../types/api";
import { Button } from "../Button";
import { EcartIncoherence } from "../EcartIncoherence";

/** Nom affichable d'une source dont le contrôle dépend. Une seule aujourd'hui ;
 *  un nom inconnu s'affiche tel quel plutôt que d'être tu. */
const NOMS_SOURCES: Record<string, string> = { hubspot: "HubSpot" };

/**
 * Barre de confirmation (MET-17) — élément léger, JAMAIS une fenêtre bloquante :
 * la saisie reste lisible et modifiable juste au-dessus de ce qu'on confirme.
 *
 * Elle dit trois choses distinctes, et la distinction est le cœur du sujet :
 *   • les incohérences que la modification créera — annoncées, jamais bloquantes :
 *     l'administrateur tranche, et une resynchronisation ultérieure les lèvera ;
 *   • l'absence d'écart, qui n'a de sens que si le contrôle a EU LIEU ;
 *   • l'impossibilité de contrôler, quand la source est injoignable : une liste
 *     d'incohérences vide ne veut alors rien dire, et le taire ferait confirmer
 *     sans filet quelqu'un qui croit avoir un filet.
 */
export function BarreConfirmationJson({
  annonce,
  champsRecalcules,
  occupe,
  onConfirmer,
  onAbandonner,
}: {
  annonce: SimulationEtudeJson;
  champsRecalcules: string[];
  occupe: boolean;
  onConfirmer: () => void;
  onAbandonner: () => void;
}) {
  const incoherences = annonce.incoherences_prevues ?? [];
  const sourcesIndisponibles = annonce.sources_indisponibles ?? [];

  return (
    <div className="rounded-lg border border-accent/40 bg-accent/5 px-4 py-3">
      <p className="text-sm font-semibold text-ink">Avant d'enregistrer</p>

      <div role="status" className="mt-2 space-y-2">
        {sourcesIndisponibles.length > 0 ? (
          <div className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2">
            <p className="text-sm text-ink">
              Cohérence non vérifiée :{" "}
              {sourcesIndisponibles.map((source) => NOMS_SOURCES[source] ?? source).join(", ")} est
              injoignable.
            </p>
            <p className="mt-1 text-xs text-muted">
              Le contrôle n'a pas pu avoir lieu. L'enregistrement reste possible.
            </p>
          </div>
        ) : incoherences.length === 0 ? (
          <p className="text-sm text-ok">
            Cohérence vérifiée : cette modification ne crée aucune incohérence.
          </p>
        ) : (
          <div className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2">
            <p className="text-sm text-ink">
              {incoherences.length === 1
                ? "Cette modification créera une incohérence :"
                : `Cette modification créera ${incoherences.length} incohérences :`}
            </p>
            <ul className="mt-2 space-y-3">
              {/* Écart et consigne sont rédigés par le serveur, prêts à afficher : les
                  recopier ici ferait deux vérités pour une même incohérence. */}
              {incoherences.map((incoherence, index) => (
                <li key={`${incoherence.nature}-${index}`}>
                  <p className="text-sm font-medium text-ink">{incoherence.nature_libelle}</p>
                  <EcartIncoherence
                    comparaison={incoherence.comparaison}
                    message={incoherence.message}
                  />
                </li>
              ))}
            </ul>
            <p className="mt-1 text-xs text-muted">Vous pouvez enregistrer malgré tout.</p>
          </div>
        )}

        {champsRecalcules.length > 0 && (
          <div>
            <p className="text-sm text-ink">
              Ces champs seront recalculés ; le reste de la saisie sera enregistré tel quel :
            </p>
            <ul className="mt-1 space-y-0.5 font-mono text-xs text-ink">
              {champsRecalcules.map((chemin) => (
                <li key={chemin}>{chemin}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          taille="sm"
          variante="primaire"
          // « Enregistrer » vient d'être neutralisé : sans ce déplacement, le
          // focus clavier retomberait sur la page, loin de l'action à faire.
          autoFocus
          occupe={occupe}
          onClick={onConfirmer}
        >
          Confirmer l'enregistrement
        </Button>
        <Button taille="sm" variante="secondaire" disabled={occupe} onClick={onAbandonner}>
          Revenir à la saisie
        </Button>
      </div>
    </div>
  );
}
