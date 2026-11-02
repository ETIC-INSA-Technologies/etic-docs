import { Link, useParams } from "react-router-dom";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { EcartIncoherence } from "../components/EcartIncoherence";
import { ErrorState } from "../components/ErrorState";
import { EditeurJsonEtude } from "../components/etude/EditeurJsonEtude";
import { OngletContenu } from "../components/etude/OngletContenu";
import { SuppressionEtude } from "../components/etude/SuppressionEtude";
import { GenerationEtude } from "../components/GenerationEtude";
import { PhasageEtude } from "../components/PhasageEtude";
import { EtatRequete } from "../components/EtatRequete";
import { Onglets } from "../components/Onglets";
import { PageHeader } from "../components/PageHeader";
import { useEtude, useEtudeJson, useResynchroniserEtude } from "../hooks/useEtudes";
import { formaterDateHeure } from "../lib/format";
import { nomEtude, numeroConventionCadre } from "../lib/etudes";
import { useIncoherences } from "../hooks/useIncoherences";

/**
 * ADM-05 — Consultation et édition contrôlée du JSON d'étude.
 *
 * ⚠️ CETTE ROUTE EST LA CIBLE DU LIEN PROFOND DE LA CARTE HUBSPOT (HUB-05) :
 * `ADMIN_BASE_URL/etudes/{id}`. Son chemin est un CONTRAT partagé avec
 * `hubspot-card/` et le backend (`ADMIN_BASE_URL`) — ne pas le renommer sans
 * mettre à jour ARCHITECTURE.md §9 et la carte dans le même commit.
 *
 * Deux onglets : la lecture (chiffres clés, phases, synthèse, colonne de
 * synchronisation et de personnes) et l'éditeur JSON, tenu à l'écart de la
 * lecture pour ne pas l'allonger de vingt lignes de texte brut.
 */
export function EtudeDetailPage() {
  const { id = "" } = useParams();
  const etude = useEtude(id);
  const json = useEtudeJson(id);
  const resync = useResynchroniserEtude(id);

  return (
    // La hauteur de l'écran, moins le `p-6` de `<main>` (Layout) : l'onglet JSON s'étire
    // dessous sans faire défiler la page. Pas sous `lg`, où la navigation passe au-dessus.
    <div className="flex flex-col lg:min-h-[calc(100vh-3rem)]">
      <p className="mb-2 text-sm">
        <Link to="/etudes">← Toutes les études</Link>
      </p>
      <PageHeader
        // Le titre est celui du JSON (`etude.titre`), que le serveur y recopie de l'étude.
        titre={etude.data ? `Étude ${nomEtude(etude.data)}` : "Étude"}
        badge={etude.data && <Badge>{etude.data.type_contrat_libelle}</Badge>}
        description={
          etude.data ? (
            <>
              {etude.data.convention_cadre_id ? (
                <>
                  Rattachée à la{" "}
                  <Link to={`/etudes/${etude.data.convention_cadre_id}`}>
                    convention cadre {numeroConventionCadre(etude.data.numero)}
                  </Link>{" "}
                  ·{" "}
                </>
              ) : null}
              Transaction HubSpot <code>{etude.data.hubspot_deal_id}</code> · créée le{" "}
              {formaterDateHeure(etude.data.created_at)}
            </>
          ) : null
        }
        actions={
          <>
            {/* MET-09 — pas de blocage côté écran quand une incohérence est ouverte :
                c'est justement la resynchronisation qui la lève une fois la
                transaction corrigée dans HubSpot. */}
            <Button
              variante="primaire"
              taille="sm"
              occupe={resync.isPending}
              onClick={() => resync.mutate()}
            >
              Resynchroniser depuis HubSpot
            </Button>
            {etude.data && <SuppressionEtude etude={etude.data} />}
          </>
        }
      />

      {etude.error && (
        <div className="mb-4">
          <ErrorState erreur={etude.error} onReessayer={() => void etude.refetch()} />
        </div>
      )}

      {/* Un renommage de la transaction revient en conflit explicite (le numéro
          n'est jamais réattribué automatiquement) et s'affiche tel quel. Le retour
          vit hors des onglets pour rester visible depuis l'un comme l'autre ; ce
          que la resynchronisation laisse intact est rappelé sous « Synchronisation ». */}
      {resync.error ? (
        <div className="mb-4">
          <ErrorState erreur={resync.error} compact />
        </div>
      ) : resync.isSuccess ? (
        <p className="mb-4 text-sm text-ok">
          Synchronisation effectuée : montants, dates et personnes sont à jour.
        </p>
      ) : null}

      <IncoherencesEtude id={id} />
      {json.data?.verification_montants && (
        <VerificationMontants message={json.data.verification_montants.message} />
      )}

      <EtatRequete
        chargement={json.isPending}
        erreur={json.error}
        onReessayer={() => void json.refetch()}
        lignesSquelette={5}
      >
        {json.data && (
          <Onglets
            libelle="Vues de l'étude"
            onglets={[
              { libelle: "Contenu de l'étude", contenu: <OngletContenu json={json.data} /> },
              // ADM-06 — dépôt et suivi du phasage, les mêmes actions que la carte.
              // Monté même masqué : l'interrogation de l'état d'une analyse en
              // cours continue pendant qu'on lit le JSON de l'onglet voisin.
              { libelle: "Phasage technique", contenu: <PhasageEtude etudeId={id} /> },
              // ADM-06 — documents de l'étude avec leurs avenants, génération, export PDF.
              // Ce que la génération demande (intervenant, livrable) vient de son aperçu.
              // Les documents ne sont lus qu'à l'affichage de l'onglet.
              {
                libelle: "Documents",
                contenu: (actif) => (
                  <GenerationEtude
                    etudeId={id}
                    actif={actif}
                    // Le type de contrat de l'étude elle-même, celui que le serveur lit pour
                    // choisir le template — pas sa copie dans le JSON.
                    typeContrat={etude.data?.type_contrat}
                  />
                ),
              },
              // Monté même masqué : la retenue de navigation reste armée.
              {
                libelle: "JSON d'étude",
                remplit: true,
                contenu: (
                  <EditeurJsonEtude
                    id={id}
                    json={json.data}
                    onRecharger={() => void json.refetch()}
                  />
                ),
              },
            ]}
          />
        )}
      </EtatRequete>
    </div>
  );
}

/* -- Vérification des montants impossible (§15.37) ------------------------- */

/**
 * Ce que HubSpot ne renseigne pas pour qu'un contrôle des montants compare. Un
 * avertissement, pas une incohérence : il ne bloque rien et disparaît dès que les
 * valeurs sont dans HubSpot. Le message vient du serveur, avec le JSON d'étude.
 */
function VerificationMontants({ message }: { message: string }) {
  return (
    <div role="status" className="mb-4 rounded-lg border border-warn/30 bg-warn/5 px-4 py-3">
      <p className="text-sm font-semibold text-warn">Montants non vérifiés</p>
      <p className="mt-1 text-sm text-ink">{message}</p>
    </div>
  );
}

/* -- Incohérences avec la transaction (§5.1.1) ----------------------------- */

/**
 * Bandeau des incohérences OUVERTES de l'étude — y compris celles qu'une édition
 * confirmée vient de créer (§5.1.1). Aucune action ici : chacune se lève d'elle-même
 * quand sa cause disparaît, que la correction ait lieu dans HubSpot ou dans
 * l'éditeur de JSON.
 */
function IncoherencesEtude({ id }: { id: string }) {
  const incoherences = useIncoherences({ etude: Number(id), ouvertes_seulement: true });
  const ouvertes = incoherences.data?.items ?? [];
  if (ouvertes.length === 0) return null;

  return (
    <div role="alert" className="mb-4 rounded-lg border border-danger/30 bg-danger/5 px-4 py-3">
      <p className="text-sm font-semibold text-danger">
        Étude incohérente avec sa transaction HubSpot
      </p>
      <ul className="mt-2 space-y-3">
        {ouvertes.map((incoherence) => (
          <li key={incoherence.id}>
            <p className="text-sm font-medium text-ink">{incoherence.nature_libelle}</p>
            <EcartIncoherence comparaison={incoherence.comparaison} message={incoherence.message} />
          </li>
        ))}
      </ul>
    </div>
  );
}
