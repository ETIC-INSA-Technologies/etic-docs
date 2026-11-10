import type { ReactNode } from "react";
import { Alert, AlertDescription, formaterDateHeure } from "@etic-insa/ui";
import type { ParcoursAnalyse } from "../../lib/phasage";
import type { AnalysePhasage, EcartPhasage } from "../../types/api";
import { ComparaisonEcart } from "../etude/ComparaisonEcart";

/** Ce que l'état courant veut dire, et ce qu'il appelle — une phrase par état,
 *  jamais le code machine. Une convention cadre n'est confrontée à rien (§5.6) : son
 *  `parcours` ne le dit pas. */
export function EtatCourant({
  analyse,
  parcours,
}: {
  analyse: AnalysePhasage;
  parcours: ParcoursAnalyse;
}) {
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
        <Phrase role="status">
          L'analyse est en cours. Elle aboutit en général en moins de deux minutes ; vous pouvez
          quitter cet écran et y revenir.
        </Phrase>
      );

    case "incomplete":
      return (
        <Phrase>
          L'analyse a abouti, mais le document ne dit pas tout ce que l'étude attend : complétez
          ce qui est nécessaire pour appliquer.
        </Phrase>
      );

    case "en_attente":
      return (
        <div className="flex flex-col gap-3">
          {crmInjoignable ? (
            <Alert variant="warning">
              <AlertDescription>
                <p>{analyse.erreur?.message}</p>
                <p>
                  Le contrôle de cohérence avec la transaction n'a pas pu avoir lieu : revérifiez
                  quand HubSpot répond de nouveau.
                </p>
              </AlertDescription>
            </Alert>
          ) : seuleRepartition ? (
            <Phrase>
              Le résultat est complet ; reste à répartir les JEH de chaque phase entre les
              intervenants.
            </Phrase>
          ) : (
            <Phrase>
              Le résultat est complet, mais des points restent à régler. Rien n'est appliqué d'ici
              là.
            </Phrase>
          )}
          {ecarts.length > 0 && <Ecarts ecarts={ecarts} />}
          <AvisPrixJehDefaut analyse={analyse} />
        </div>
      );

    case "prete":
      return (
        <div className="flex flex-col gap-3">
          <Phrase>
            {parcours.concordance}
            Vérifiez-le ci-dessous : rien n'est écrit tant que vous ne confirmez pas.
          </Phrase>
          <AvisPrixJehDefaut analyse={analyse} />
          <AvisPhasesGratuites analyse={analyse} />
        </div>
      );

    case "appliquee":
      return (
        <div className="flex flex-col gap-3">
          <Phrase>
            Analyse appliquée le {formaterDateHeure(analyse.applique_le)}. Les documents déjà
            générés n'ont pas été modifiés.
          </Phrase>
          <AvisPrixJehDefaut analyse={analyse} />
        </div>
      );

    case "abandonnee":
      return <Phrase>Analyse abandonnée.</Phrase>;

    case "echouee":
      // Son libellé est déjà affiché en badge, et son message d'erreur est rédigé pour être lu.
      return (
        <div className="flex flex-col gap-2">
          {analyse.erreur ? (
            <Alert variant="destructive">
              <AlertDescription>{analyse.erreur.message}</AlertDescription>
            </Alert>
          ) : null}
          <Phrase>Déposer un nouveau document relance une analyse.</Phrase>
        </div>
      );
  }
}

function Phrase({ children, role }: { children: ReactNode; role?: "status" }) {
  return (
    <p role={role} className="max-w-prose text-sm">
      {children}
    </p>
  );
}

/* -- Écarts et avertissement ------------------------------------- */

/** PHA-04 — le prix du JEH par défaut appliqué aux phases que le phasage ne
 *  chiffre pas : un avertissement, pas un écart. Le message vient du serveur. */
function AvisPrixJehDefaut({ analyse }: { analyse: AnalysePhasage }) {
  return <Avis message={analyse.prix_jeh_defaut?.message} />;
}

/** GEN-16 — des phases à 0 non offertes : admises, elles s'imprimeront « OFFERT », mais un 0
 *  saisi par erreur baisserait le montant écrit dans HubSpot. Le message vient du serveur. */
function AvisPhasesGratuites({ analyse }: { analyse: AnalysePhasage }) {
  return <Avis message={analyse.apercu?.avertissement_phases_gratuites} />;
}

function Avis({ message }: { message: string | null | undefined }) {
  if (!message) return null;
  return (
    <Alert variant="warning" role="status">
      <AlertDescription>{message}</AlertDescription>
    </Alert>
  );
}

/** PHA-04 — ce qui reste à régler, chacun avec sa consigne, lu comme une
 *  incohérence : seul un écart qui oppose deux valeurs (totaux) les montre côte à
 *  côte, sa ligne portant alors son nom ; les autres disent ce qui manque. */
function Ecarts({ ecarts }: { ecarts: EcartPhasage[] }) {
  return (
    <div className="flex flex-col gap-2">
      <h3 className="text-sm font-medium">À régler avant d'appliquer l'analyse</h3>
      <ul className="flex flex-col gap-3">
        {ecarts.map((ecart, index) => (
          <li key={`${ecart.ecart}-${index}`} className="rounded-lg border px-3 py-2">
            {ecart.comparaison.length === 0 && (
              <p className="text-sm font-medium">{ecart.ecart_libelle}</p>
            )}
            <ComparaisonEcart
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
