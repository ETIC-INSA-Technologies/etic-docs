import { formaterDateHeure } from "../../lib/format";
import type { AnalysePhasage, EcartPhasage } from "../../types/api";
import { EcartIncoherence } from "../EcartIncoherence";

/** Ce que l'état courant veut dire, et ce qu'il appelle — une phrase par état,
 *  jamais le code machine. */
export function EtatCourant({ analyse }: { analyse: AnalysePhasage }) {
  const ecarts = analyse.ecarts;
  // Le contrôle de cohérence n'a pas pu avoir lieu : une liste d'écarts vide
  // n'y veut PAS dire « aucun écart », et le taire ferait confirmer sans filet.
  const crmInjoignable = analyse.erreur?.code === "hubspot_indisponible";
  // Rien à corriger dans HubSpot : seule la répartition des JEH reste à saisir.
  const seuleRepartition =
    ecarts.length > 0 && ecarts.every((ecart) => ecart.ecart === "repartition_a_saisir");

  switch (analyse.etat) {
    case "en_cours":
      return (
        <p role="status" className="max-w-prose text-sm text-ink">
          L'analyse est en cours. Elle aboutit en général en moins de deux minutes ; vous pouvez
          quitter cet écran et y revenir.
        </p>
      );

    case "incomplete":
      return (
        <div className="space-y-3">
          <p className="max-w-prose text-sm text-ink">
            L'analyse a abouti, mais le document ne dit pas tout ce que l'étude attend : complétez
            ce qui est nécessaire pour appliquer.
          </p>
        </div>
      );

    case "en_attente":
      return (
        <div className="space-y-3">
          {crmInjoignable ? (
            <div className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2">
              <p className="max-w-prose text-sm text-ink">{analyse.erreur?.message}</p>
              <p className="mt-1 max-w-prose text-xs text-muted">
                Le contrôle de cohérence avec la transaction n'a pas pu avoir lieu : revérifiez
                quand HubSpot répond de nouveau.
              </p>
            </div>
          ) : seuleRepartition ? (
            <p className="max-w-prose text-sm text-ink">
              Le résultat est complet ; reste à répartir les JEH de chaque phase entre les
              intervenants.
            </p>
          ) : (
            <p className="max-w-prose text-sm text-ink">
              Le résultat est complet, mais des points restent à régler. Rien n'est appliqué
              d'ici là.
            </p>
          )}
          {ecarts.length > 0 && <Ecarts ecarts={ecarts} />}
          <AvisPrixJehDefaut analyse={analyse} />
        </div>
      );

    case "prete":
      return (
        <div className="space-y-3">
          <p className="max-w-prose text-sm text-ink">
            Le résultat est complet et concorde avec la transaction. Vérifiez l'aperçu ci-dessous :
            rien n'est écrit tant que vous ne confirmez pas.
          </p>
          <AvisPrixJehDefaut analyse={analyse} />
        </div>
      );

    case "appliquee":
      return (
        <div className="space-y-3">
          <p className="max-w-prose text-sm text-ok">
            Analyse appliquée le {formaterDateHeure(analyse.applique_le)}. Les documents déjà
            générés n'ont pas été modifiés.
          </p>
          <AvisPrixJehDefaut analyse={analyse} />
        </div>
      );

    case "abandonnee":
      return (
        <p className="max-w-prose text-sm text-muted">Analyse abandonnée.</p>
      );

    case "echouee":
      // Son libellé est déjà affiché en badge, et son message d'erreur est rédigé pour être lu.
      return (
        <div className="space-y-2">
          {analyse.erreur ? (
            <div role="alert" className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2">
              <p className="max-w-prose text-sm text-ink">{analyse.erreur.message}</p>
            </div>
          ) : null}
          <p className="max-w-prose text-sm text-muted">Déposer un nouveau document relance une analyse.</p>
        </div>
      );
  }
}

/* -- Écarts et avertissement ------------------------------------- */

/** PHA-04 — le prix du JEH par défaut appliqué aux phases que le phasage ne
 *  chiffre pas : un avertissement, pas un écart. Le message vient du serveur. */
function AvisPrixJehDefaut({ analyse }: { analyse: AnalysePhasage }) {
  const avis = analyse.prix_jeh_defaut;
  if (!avis) return null;
  return (
    <div role="status" className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2">
      <p className="max-w-prose text-sm text-ink">{avis.message}</p>
    </div>
  );
}

/** PHA-04 — ce qui reste à régler, chacun avec sa consigne, lu comme une
 *  incohérence : seul un écart qui oppose deux valeurs (totaux) les montre côte à
 *  côte, sa ligne portant alors son nom ; les autres disent ce qui manque. */
function Ecarts({ ecarts }: { ecarts: EcartPhasage[] }) {
  return (
    <div>
      <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">
        À régler avant d'appliquer l'analyse
      </h3>
      <ul className="space-y-3">
        {ecarts.map((ecart, index) => (
          <li key={`${ecart.ecart}-${index}`} className="rounded-md border border-line px-3 py-2">
            {ecart.comparaison.length === 0 && (
              <p className="text-sm font-medium text-ink">{ecart.ecart_libelle}</p>
            )}
            <EcartIncoherence
              comparaison={ecart.comparaison}
              message={ecart.consigne}
              entetes={ENTETES_ECART}
            />
          </li>
        ))}
      </ul>
    </div>
  );
}

const ENTETES_ECART = ["Transaction HubSpot", "Document déposé"] as const;
