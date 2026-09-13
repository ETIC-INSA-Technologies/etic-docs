import { useMemo } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { RequirePermission } from "../auth/RequirePermission";
import { PERMISSION_MANAGE, PERMISSION_READ } from "../auth/permissions";
import { Badge } from "../components/Badge";
import { Card } from "../components/Card";
import { EtatRequete } from "../components/EtatRequete";
import { PageHeader } from "../components/PageHeader";
import { Pagination } from "../components/Pagination";
import { Table, Td, Th, Tr } from "../components/Table";
import { useIncoherences } from "../hooks/useIncoherences";
import { formaterDateHeure } from "../lib/format";
import { libelleNatureIncoherence } from "../lib/libelles";

const LIMITE = 25;

/**
 * Incohérences entre les études et leurs transactions HubSpot (cahier §5.1.1).
 *
 * Écran en LECTURE SEULE, et c'est la décision : ETIC Docs ne renumérote jamais
 * une étude et ne corrige rien. Chaque ligne dit quoi corriger DANS HUBSPOT ;
 * l'incohérence disparaît d'elle-même à la vérification suivante — ouverture de
 * la carte ou resynchronisation.
 */
export function IncoherencesPage() {
  return (
    <RequirePermission anyOf={[PERMISSION_READ, PERMISSION_MANAGE]}>
      <ListeIncoherences />
    </RequirePermission>
  );
}

function ListeIncoherences() {
  const [params, setParams] = useSearchParams();
  const toutes = params.get("toutes") === "1";
  const offset = Number(params.get("offset") ?? 0);

  const filtres = useMemo(
    () => ({ ouvertes_seulement: !toutes, limit: LIMITE, offset }),
    [toutes, offset],
  );
  const incoherences = useIncoherences(filtres);

  function majParams(cle: string, valeur: string | null) {
    const suivant = new URLSearchParams(params);
    if (valeur === null) suivant.delete(cle);
    else suivant.set(cle, valeur);
    if (cle !== "offset") suivant.delete("offset");
    setParams(suivant, { replace: true });
  }

  return (
    <>
      <PageHeader
        titre="Incohérences"
        description="Écarts entre une étude et sa transaction HubSpot : identifiant en double, transaction renommée, type de contrat contradictoire. Ils se corrigent dans HubSpot et disparaissent d'eux-mêmes à la vérification suivante."
      />

      <Card className="mb-4">
        <label className="flex items-center gap-2 p-4 text-sm text-ink">
          <input
            type="checkbox"
            checked={toutes}
            onChange={(e) => majParams("toutes", e.target.checked ? "1" : null)}
          />
          Afficher aussi les incohérences levées
        </label>
      </Card>

      <Card>
        <EtatRequete
          chargement={incoherences.isPending}
          erreur={incoherences.error}
          vide={(incoherences.data?.items.length ?? 0) === 0}
          onReessayer={() => void incoherences.refetch()}
          titreVide={toutes ? "Aucune incohérence enregistrée" : "Aucune incohérence ouverte"}
          descriptionVide="Toutes les études vérifiées concordent avec leur transaction HubSpot."
          lignesSquelette={4}
        >
          <Table>
            <thead>
              <tr>
                <Th>Nature</Th>
                <Th>Étude</Th>
                <Th>Transaction HubSpot</Th>
                <Th>À corriger dans HubSpot</Th>
                <Th>Détectée le</Th>
                <Th>État</Th>
              </tr>
            </thead>
            <tbody>
              {(incoherences.data?.items ?? []).map((incoherence) => (
                <Tr key={incoherence.id}>
                  <Td className="font-medium text-ink">
                    {libelleNatureIncoherence(incoherence.nature)}
                  </Td>
                  <Td>
                    {incoherence.etude_id ? (
                      <Link to={`/etudes/${incoherence.etude_id}`}>
                        {incoherence.etude_numero ?? `#${incoherence.etude_id}`}
                      </Link>
                    ) : (
                      <span className="text-muted">—</span>
                    )}
                  </Td>
                  <Td className="font-mono text-xs text-muted">{incoherence.hubspot_deal_id}</Td>
                  <Td className="max-w-md text-sm">{incoherence.message}</Td>
                  <Td className="text-muted">{formaterDateHeure(incoherence.detectee_at)}</Td>
                  <Td>
                    {incoherence.levee_at ? (
                      <Badge ton="ok" title={`Levée le ${formaterDateHeure(incoherence.levee_at)}`}>
                        Levée
                      </Badge>
                    ) : (
                      <Badge ton="warn">Ouverte</Badge>
                    )}
                  </Td>
                </Tr>
              ))}
            </tbody>
          </Table>

          <Pagination
            total={incoherences.data?.total ?? 0}
            limit={incoherences.data?.limit ?? LIMITE}
            offset={incoherences.data?.offset ?? 0}
            onChangerOffset={(suivant) => majParams("offset", String(suivant))}
          />
        </EtatRequete>
      </Card>
    </>
  );
}
