import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PermissionGate } from "../auth/PermissionGate";
import { RequirePermission } from "../auth/RequirePermission";
import { PERMISSION_MANAGE, PERMISSION_READ } from "../auth/permissions";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input } from "../components/Field";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { Pagination } from "../components/Pagination";
import { StubNotice } from "../components/StubNotice";
import { Table, Td, Th, Tr } from "../components/Table";
import { useEtudes } from "../hooks/useEtudes";
import { formaterDateHeure } from "../lib/format";

const LIMITE = 25;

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

  const filtres = useMemo(
    () => ({
      numero: params.get("numero") ?? "",
      offset: Number(params.get("offset") ?? 0),
      limit: LIMITE,
    }),
    [params],
  );

  const etudes = useEtudes(filtres);

  function majFiltre(cle: string, valeur: string) {
    const suivant = new URLSearchParams(params);
    if (valeur === "") suivant.delete(cle);
    else suivant.set(cle, valeur);
    if (cle !== "offset") suivant.delete("offset");
    setParams(suivant, { replace: true });
  }

  return (
    <>
      <PageHeader
        titre="Études"
        description="Une étude ↔ une transaction HubSpot. Le numéro à 4 chiffres est dérivé des 4 premiers caractères du nom de la transaction — il n'est jamais saisi."
        actions={
          <PermissionGate anyOf={[PERMISSION_MANAGE]}>
            <Button variante="primaire" onClick={() => setCreationOuverte(true)}>
              Créer une étude
            </Button>
          </PermissionGate>
        }
      />

      <Card className="mb-4">
        <div className="grid gap-3 p-4 sm:grid-cols-3">
          <Field libelle="Numéro d'étude">
            {(id) => (
              <Input
                id={id}
                value={filtres.numero}
                inputMode="numeric"
                placeholder="0421"
                onChange={(e) => majFiltre("numero", e.target.value)}
              />
            )}
          </Field>
        </div>
      </Card>

      <Card>
        <EtatRequete
          chargement={etudes.isPending}
          erreur={etudes.error}
          vide={(etudes.data?.items.length ?? 0) === 0}
          onReessayer={() => void etudes.refetch()}
          titreVide={filtres.numero ? "Aucune étude pour ce numéro" : "Aucune étude enregistrée"}
          descriptionVide="Les études sont rattachées à une transaction HubSpot ; la création depuis l'administration n'est pas encore ouverte."
          lignesSquelette={6}
        >
          <Table>
            <thead>
              <tr>
                <Th>Numéro</Th>
                <Th>Transaction HubSpot</Th>
                <Th>Créée le</Th>
                <Th>Mise à jour</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {(etudes.data?.items ?? []).map((etude) => (
                <Tr key={etude.id}>
                  <Td className="font-mono font-medium text-ink">{etude.numero}</Td>
                  <Td className="font-mono text-xs text-muted">{etude.hubspot_deal_id}</Td>
                  <Td className="text-muted">{formaterDateHeure(etude.created_at)}</Td>
                  <Td className="text-muted">{formaterDateHeure(etude.updated_at)}</Td>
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
            onChangerOffset={(offset) => majFiltre("offset", String(offset))}
          />
        </EtatRequete>
      </Card>

      <Modal
        ouvert={creationOuverte}
        titre="Créer une étude"
        onFermer={() => setCreationOuverte(false)}
      >
        {/* TODO(Lot 1 — §15.6) : procédure de création et de rattachement non tranchée. */}
        <StubNotice>
          La création d'une étude depuis l'administration n'est pas encore ouverte. Une étude naît
          aujourd'hui du rattachement à une transaction HubSpot, et son numéro est toujours{" "}
          <strong>dérivé</strong> du nom de la transaction, jamais saisi.
        </StubNotice>
      </Modal>
    </>
  );
}
