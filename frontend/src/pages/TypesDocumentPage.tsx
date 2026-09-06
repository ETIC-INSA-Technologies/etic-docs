import { useState } from "react";
import { PermissionGate } from "../auth/PermissionGate";
import { RequirePermission } from "../auth/RequirePermission";
import { PERMISSION_MANAGE, PERMISSION_READ } from "../auth/permissions";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card, CardBody, CardHeader } from "../components/Card";
import { EtatRequete } from "../components/EtatRequete";
import { PageHeader } from "../components/PageHeader";
import { StubNotice } from "../components/StubNotice";
import { Table, Td, Th, Tr } from "../components/Table";
import { useBalises, useTypesDocument } from "../hooks/useTypesDocument";
import { libelleFamille, libelleRole } from "../lib/libelles";

/**
 * ADM-03 — Référentiel des types de documents : propriétés du type, template
 * Drive associé, balises.
 *
 * Le CRUD est stubbé côté backend au Lot 1 : l'écran EXISTE, affiche le
 * référentiel seedé (MET-04/05) et annonce explicitement ce qui n'est pas
 * encore livré, plutôt que d'exposer des boutons qui échoueraient.
 */
export function TypesDocumentPage() {
  return (
    <RequirePermission anyOf={[PERMISSION_READ, PERMISSION_MANAGE]}>
      <Referentiel />
    </RequirePermission>
  );
}

function Referentiel() {
  // Référentiel entier, actifs ET désactivés : la page affiche l'état de chacun
  // (la désactivation est logique, DATABASE.md §4.3).
  const types = useTypesDocument();
  const [typeSelectionne, setTypeSelectionne] = useState<number | null>(null);

  return (
    <>
      <PageHeader
        titre="Types de documents"
        description="Référentiel configurable : code, libellé, famille, rôle destinataire par défaut, template Drive et balises de génération."
        actions={
          <PermissionGate anyOf={[PERMISSION_MANAGE]}>
            <Button variante="primaire" disabled title="Création pas encore disponible">
              Nouveau type
            </Button>
          </PermissionGate>
        }
      />

      <div className="mb-4">
        {/* TODO(Lot 1 — ADM-03) : CRUD du référentiel stubbé côté backend. */}
        <StubNotice>
          La consultation du référentiel fonctionne. La création, la modification et la
          désactivation d'un type, ainsi que l'association d'un template Drive, ne sont pas encore
          ouvertes. Les six types CE / CC / BC / FA / FI / FS sont déjà en place.
        </StubNotice>
      </div>

      <Card>
        <EtatRequete
          chargement={types.isPending}
          erreur={types.error}
          vide={(types.data?.length ?? 0) === 0}
          onReessayer={() => void types.refetch()}
          titreVide="Référentiel vide"
          descriptionVide="Aucun type de document n'est enregistré. Le référentiel doit en contenir six par défaut : CE, CC, BC, FA, FI et FS."
          lignesSquelette={6}
        >
          <Table>
            <thead>
              <tr>
                <Th>Code</Th>
                <Th>Libellé</Th>
                <Th>Famille</Th>
                <Th>Rôle destinataire</Th>
                <Th>Template Drive</Th>
                <Th>État</Th>
                <Th>Balises</Th>
              </tr>
            </thead>
            <tbody>
              {(types.data ?? []).map((type) => (
                <Tr key={type.id}>
                  <Td className="font-mono font-medium text-ink">{type.code}</Td>
                  <Td>{type.libelle}</Td>
                  <Td>{libelleFamille(type.famille)}</Td>
                  {/* §5.2 : rôle MÉTIER. Le nom interne HubSpot (`signataire`,
                      `signataire_decideur`) n'apparaît jamais côté front. */}
                  <Td>{libelleRole(type.role_destinataire)}</Td>
                  <Td className="font-mono text-xs text-muted">
                    {type.template_drive_file_id ?? "aucun"}
                  </Td>
                  <Td>
                    {type.actif ? (
                      <Badge ton="ok">Actif</Badge>
                    ) : (
                      <Badge ton="neutre">Désactivé</Badge>
                    )}
                  </Td>
                  <Td>
                    <Button
                      taille="sm"
                      variante="discret"
                      onClick={() =>
                        setTypeSelectionne((actuel) => (actuel === type.id ? null : type.id))
                      }
                    >
                      {typeSelectionne === type.id ? "Masquer" : "Voir"}
                    </Button>
                  </Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        </EtatRequete>
      </Card>

      {typeSelectionne !== null && (
        <div className="mt-4">
          <Balises typeId={typeSelectionne} />
        </div>
      )}
    </>
  );
}

function Balises({ typeId }: { typeId: number }) {
  const balises = useBalises(typeId);

  return (
    <Card>
      <CardHeader
        titre="Balises du type"
        description="Définition des balises remplacées à la génération d'un document. Leur résolution en valeurs n'est pas encore disponible."
      />
      <CardBody>
        <EtatRequete
          chargement={balises.isPending}
          erreur={balises.error}
          vide={(balises.data?.length ?? 0) === 0}
          onReessayer={() => void balises.refetch()}
          titreVide="Aucune balise définie"
          descriptionVide="Les balises seront saisies avec le template associé au type."
          lignesSquelette={3}
        >
          <ul className="space-y-2">
            {(balises.data ?? [])
              .slice()
              .sort((a, b) => a.ordre - b.ordre)
              .map((balise) => (
                <li key={balise.id} className="rounded-md border border-line px-3 py-2">
                  <p className="font-mono text-sm text-ink">{balise.cle}</p>
                  {balise.description && (
                    <p className="mt-0.5 text-xs text-muted">{balise.description}</p>
                  )}
                </li>
              ))}
          </ul>
        </EtatRequete>
      </CardBody>
    </Card>
  );
}
