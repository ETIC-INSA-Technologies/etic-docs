import { useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { PermissionGate } from "../auth/PermissionGate";
import { RequirePermission } from "../auth/RequirePermission";
import { PERMISSION_MANAGE, PERMISSION_READ } from "../auth/permissions";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { Field, FieldAction, Input } from "../components/Field";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { Pagination } from "../components/Pagination";
import { Table, Td, Th, Tr } from "../components/Table";
import { useCreerEtude, useEtudes } from "../hooks/useEtudes";
import { formaterDateHeure } from "../lib/format";
import { TYPES_CONTRAT, libelleTypeContrat } from "../lib/libelles";
import type { TypeContrat } from "../types/api";

const LIMITE = 25;

/**
 * Études — une étude ↔ une transaction HubSpot (cahier §5.1, §5.1.1).
 *
 * Trois types de contrat : convention d'étude (CE), convention cadre (CC) et
 * bon de commande (BC). Le filtre de type INCLUT les types cochés : c'est ce
 * qui permet d'exclure, par exemple, les conventions cadres d'une recherche.
 */
export function EtudesPage() {
  return (
    <RequirePermission anyOf={[PERMISSION_READ, PERMISSION_MANAGE]}>
      <ListeEtudes />
    </RequirePermission>
  );
}

function ListeEtudes() {
  const [params, setParams] = useSearchParams();
  const [creationOuverte, setCreationOuverte] = useState(false);

  const saisie = useMemo(
    () => ({
      numero: params.get("numero") ?? "",
      types: params.getAll("type_contrat") as TypeContrat[],
      offset: Number(params.get("offset") ?? 0),
    }),
    [params],
  );

  const filtres = useMemo(
    () => ({
      numero: saisie.numero.trim() === "" ? undefined : saisie.numero.trim(),
      type_contrat: saisie.types.length > 0 ? saisie.types : undefined,
      offset: saisie.offset,
      limit: LIMITE,
    }),
    [saisie],
  );

  const etudes = useEtudes(filtres);

  function majParams(modifier: (suivant: URLSearchParams) => void, garderOffset = false) {
    const suivant = new URLSearchParams(params);
    modifier(suivant);
    if (!garderOffset) suivant.delete("offset");
    setParams(suivant, { replace: true });
  }

  function basculerType(type: TypeContrat) {
    majParams((suivant) => {
      const actifs = new Set(suivant.getAll("type_contrat"));
      if (actifs.has(type)) actifs.delete(type);
      else actifs.add(type);
      suivant.delete("type_contrat");
      for (const actif of TYPES_CONTRAT) if (actifs.has(actif)) suivant.append("type_contrat", actif);
    });
  }

  const filtresActifs = saisie.numero !== "" || saisie.types.length > 0;

  return (
    <>
      <PageHeader
        titre="Études"
        description="Une étude ↔ une transaction HubSpot. Son identifiant est dérivé du nom et du type de contrat de la transaction — il n'est jamais saisi."
        actions={
          <PermissionGate
            anyOf={[PERMISSION_MANAGE]}
            sinon={
              <span className="text-xs text-muted">
                La création requiert le droit eticdocs.manage.
              </span>
            }
          >
            <Button variante="primaire" onClick={() => setCreationOuverte(true)}>
              Créer une étude
            </Button>
          </PermissionGate>
        }
      />

      <Card className="mb-4">
        <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field libelle="Identifiant d'étude">
            {(id) => (
              <Input
                id={id}
                value={saisie.numero}
                inputMode="numeric"
                placeholder="3732"
                onChange={(e) =>
                  majParams((suivant) => {
                    if (e.target.value === "") suivant.delete("numero");
                    else suivant.set("numero", e.target.value);
                  })
                }
              />
            )}
          </Field>

          <div className="min-w-0 lg:col-span-2">
            <span className="mb-1 block text-xs font-medium text-muted">Types de contrat</span>
            <div className="flex h-9 flex-wrap items-center gap-3">
              {TYPES_CONTRAT.map((type) => (
                <label key={type} className="flex items-center gap-1.5 text-sm text-ink">
                  <input
                    type="checkbox"
                    checked={saisie.types.includes(type)}
                    onChange={() => basculerType(type)}
                  />
                  {libelleTypeContrat(type)}
                </label>
              ))}
            </div>
          </div>

          <FieldAction>
            <Button
              variante="secondaire"
              disabled={!filtresActifs}
              onClick={() => setParams(new URLSearchParams(), { replace: true })}
            >
              Réinitialiser les filtres
            </Button>
          </FieldAction>
        </div>
      </Card>

      <Card>
        <EtatRequete
          chargement={etudes.isPending}
          erreur={etudes.error}
          vide={(etudes.data?.items.length ?? 0) === 0}
          onReessayer={() => void etudes.refetch()}
          titreVide={filtresActifs ? "Aucune étude pour ces filtres" : "Aucune étude enregistrée"}
          descriptionVide="Une étude se crée depuis la carte HubSpot de sa transaction, ou ici à partir de l'identifiant de la transaction."
          lignesSquelette={6}
        >
          <Table>
            <thead>
              <tr>
                <Th>Identifiant</Th>
                <Th>Type</Th>
                <Th>Convention cadre</Th>
                <Th>Transaction HubSpot</Th>
                <Th>Créée le</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {(etudes.data?.items ?? []).map((etude) => (
                <Tr key={etude.id}>
                  <Td className="font-mono font-medium text-ink">{etude.numero}</Td>
                  <Td>
                    <Badge ton={etude.type_contrat === "CE" ? "neutre" : "info"}>
                      {libelleTypeContrat(etude.type_contrat)}
                    </Badge>
                  </Td>
                  <Td>
                    {etude.convention_cadre_id ? (
                      <Link to={`/etudes/${etude.convention_cadre_id}`}>
                        {etude.numero.slice(0, 4)}
                      </Link>
                    ) : (
                      <span className="text-muted">—</span>
                    )}
                  </Td>
                  <Td className="font-mono text-xs text-muted">{etude.hubspot_deal_id}</Td>
                  <Td className="text-muted">{formaterDateHeure(etude.created_at)}</Td>
                  <Td>
                    <Link to={`/etudes/${etude.id}`}>Ouvrir</Link>
                  </Td>
                </Tr>
              ))}
            </tbody>
          </Table>

          <Pagination
            total={etudes.data?.total ?? 0}
            limit={etudes.data?.limit ?? LIMITE}
            offset={etudes.data?.offset ?? 0}
            onChangerOffset={(offset) =>
              majParams((suivant) => suivant.set("offset", String(offset)), true)
            }
          />
        </EtatRequete>
      </Card>

      <ModaleCreation ouvert={creationOuverte} onFermer={() => setCreationOuverte(false)} />
    </>
  );
}

/**
 * Création d'une étude (§5.1.1). Seul l'identifiant de la transaction HubSpot
 * est demandé : le nom, le type de contrat et l'identifiant d'étude sont lus
 * dans HubSpot par le serveur. Pour un bon de commande, la convention cadre est
 * retrouvée — ou créée — dans la même opération.
 */
function ModaleCreation({ ouvert, onFermer }: { ouvert: boolean; onFermer: () => void }) {
  const [dealId, setDealId] = useState("");
  const creation = useCreerEtude();
  const naviguer = useNavigate();

  function fermer() {
    setDealId("");
    creation.reset();
    onFermer();
  }

  function creer() {
    creation.mutate(dealId.trim(), {
      onSuccess: (etude) => {
        fermer();
        naviguer(`/etudes/${etude.id}`);
      },
    });
  }

  return (
    <Modal
      ouvert={ouvert}
      titre="Créer une étude"
      description="L'étude est rattachée à une transaction HubSpot existante. Son identifiant est dérivé du nom et du type de contrat de la transaction."
      onFermer={fermer}
      actions={
        <>
          <Button variante="secondaire" onClick={fermer}>
            Annuler
          </Button>
          <Button
            variante="primaire"
            disabled={dealId.trim() === "" || creation.isPending}
            onClick={creer}
          >
            {creation.isPending ? "Création…" : "Créer l'étude"}
          </Button>
        </>
      }
    >
      <div className="grid gap-3">
        <Field
          libelle="Identifiant de la transaction HubSpot"
          indice="Le nombre qui figure dans l'adresse de la fiche transaction (…/record/0-3/<identifiant>)."
        >
          {(id) => (
            <Input
              id={id}
              value={dealId}
              inputMode="numeric"
              spellCheck={false}
              className="font-mono"
              onChange={(e) => setDealId(e.target.value)}
            />
          )}
        </Field>
        {creation.error && <ErrorState erreur={creation.error} compact />}
      </div>
    </Modal>
  );
}
