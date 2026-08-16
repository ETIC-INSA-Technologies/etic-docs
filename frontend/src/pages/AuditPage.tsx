import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { RequirePermission } from "../auth/RequirePermission";
import { PERMISSION_MANAGE } from "../auth/permissions";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input } from "../components/Field";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { Pagination } from "../components/Pagination";
import { Table, Td, Th, Tr } from "../components/Table";
import { useAudit } from "../hooks/useAudit";
import { formaterDateHeure } from "../lib/format";
import { libelleAction } from "../lib/libelles";
import type { FiltresAudit } from "../api/audit";
import type { EvenementAudit } from "../types/api";

const LIMITE = 50;

/** Les champs de filtre exposés par le contrat, dans l'ordre d'affichage. */
const CHAMPS_FILTRE = [
  "action",
  "cible_type",
  "cible_id",
  "acteur_id",
  "correlation_id",
] as const satisfies readonly (keyof FiltresAudit)[];

const LIBELLES_FILTRE: Record<(typeof CHAMPS_FILTRE)[number], { libelle: string; indice: string }> =
  {
    action: { libelle: "Action", indice: "ex. json.edition, document.import" },
    cible_type: { libelle: "Type de cible", indice: "ex. etude, document, type_document" },
    cible_id: { libelle: "Identifiant de cible", indice: "ex. 42" },
    acteur_id: { libelle: "Acteur", indice: "membre_id ETIC Members" },
    correlation_id: { libelle: "Corrélation", indice: "suivi de bout en bout (NFR-08)" },
  };

/**
 * NFR-04 — Journal d'audit, CONSULTATION `manage`, LECTURE SEULE.
 *
 * Il n'y a ici aucune action d'écriture, et c'est structurel : l'API n'expose
 * aucun endpoint de modification et le rôle PostgreSQL de l'application n'a que
 * INSERT/SELECT sur `evenements_audit` (DATABASE.md §9). Ne pas ajouter de
 * bouton « supprimer » ou « éditer » — il ne pourrait pas fonctionner, et ne
 * devrait pas.
 */
export function AuditPage() {
  return (
    <RequirePermission anyOf={[PERMISSION_MANAGE]}>
      <JournalAudit />
    </RequirePermission>
  );
}

function JournalAudit() {
  const [params, setParams] = useSearchParams();
  const [detail, setDetail] = useState<EvenementAudit | null>(null);

  // Les cinq filtres du contrat (`GET /api/v1/audit`), tous combinables. Ils
  // sont dérivés de l'OpenAPI (`FiltresAudit`) : un filtre inventé côté front
  // serait ignoré par le serveur sans le moindre signal.
  const filtres = useMemo<FiltresAudit>(
    () => ({
      action: params.get("action") ?? "",
      cible_type: params.get("cible_type") ?? "",
      cible_id: params.get("cible_id") ?? "",
      acteur_id: params.get("acteur_id") ?? "",
      correlation_id: params.get("correlation_id") ?? "",
      offset: Number(params.get("offset") ?? 0),
      limit: LIMITE,
    }),
    [params],
  );

  const filtresActifs = CHAMPS_FILTRE.some((champ) => (filtres[champ] ?? "") !== "");

  const evenements = useAudit(filtres);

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
        titre="Journal d'audit"
        reference="NFR-04"
        description="Import de document, changement de statut, édition et resynchronisation du JSON, modification du référentiel, liage de compte. Journal append-only : consultable, jamais modifiable."
        actions={<Badge ton="neutre">Lecture seule</Badge>}
      />

      <Card className="mb-4">
        <div className="grid gap-3 p-4 sm:grid-cols-3">
          {CHAMPS_FILTRE.map((champ) => (
            <Field
              key={champ}
              libelle={LIBELLES_FILTRE[champ].libelle}
              indice={LIBELLES_FILTRE[champ].indice}
            >
              {(id) => (
                <Input
                  id={id}
                  value={filtres[champ] ?? ""}
                  onChange={(e) => majFiltre(champ, e.target.value)}
                />
              )}
            </Field>
          ))}
          <div className="flex items-end">
            <Button
              variante="secondaire"
              disabled={!filtresActifs}
              onClick={() => setParams(new URLSearchParams(), { replace: true })}
            >
              Réinitialiser
            </Button>
          </div>
        </div>
      </Card>

      <Card>
        <EtatRequete
          chargement={evenements.isPending}
          erreur={evenements.error}
          vide={(evenements.data?.items.length ?? 0) === 0}
          onReessayer={() => void evenements.refetch()}
          titreVide="Aucun événement"
          descriptionVide="Le journal se remplit dès la première action sensible (import, édition du JSON, liage de compte…)."
          lignesSquelette={8}
        >
          <Table>
            <thead>
              <tr>
                <Th>Horodatage</Th>
                <Th>Acteur</Th>
                <Th>Action</Th>
                <Th>Cible</Th>
                <Th>Corrélation</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {(evenements.data?.items ?? []).map((evenement) => (
                <Tr key={evenement.id}>
                  <Td className="whitespace-nowrap text-muted">
                    {formaterDateHeure(evenement.horodatage)}
                  </Td>
                  <Td>
                    <Badge ton={evenement.acteur_type === "systeme" ? "neutre" : "info"}>
                      {evenement.acteur_type}
                    </Badge>{" "}
                    <span className="font-mono text-xs">{evenement.acteur_id ?? "—"}</span>
                  </Td>
                  <Td className="font-medium text-ink">
                    {libelleAction(evenement.action)}
                    <span className="ml-1 font-mono text-xs text-muted">{evenement.action}</span>
                  </Td>
                  <Td className="font-mono text-xs">
                    {evenement.cible_type}#{evenement.cible_id}
                  </Td>
                  <Td className="font-mono text-xs text-muted">
                    {evenement.correlation_id ?? "—"}
                  </Td>
                  <Td>
                    {evenement.details && (
                      <Button taille="sm" variante="discret" onClick={() => setDetail(evenement)}>
                        Détails
                      </Button>
                    )}
                  </Td>
                </Tr>
              ))}
            </tbody>
          </Table>

          <Pagination
            total={evenements.data?.total ?? 0}
            limit={evenements.data?.limit ?? LIMITE}
            offset={evenements.data?.offset ?? 0}
            onChangerOffset={(offset) => majFiltre("offset", String(offset))}
          />
        </EtatRequete>
      </Card>

      <Modal
        ouvert={detail !== null}
        titre={detail ? `Événement ${detail.id} — ${detail.action}` : ""}
        description="Contexte complémentaire enregistré avec l'action. Les valeurs sensibles sont rédigées côté serveur."
        onFermer={() => setDetail(null)}
      >
        <pre className="overflow-x-auto rounded-md bg-canvas p-3 font-mono text-xs">
          {JSON.stringify(detail?.details ?? {}, null, 2)}
        </pre>
      </Modal>
    </>
  );
}
