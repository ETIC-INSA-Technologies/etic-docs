import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { lienDrive } from "../api/documents";
import { PermissionGate } from "../auth/PermissionGate";
import { RequirePermission } from "../auth/RequirePermission";
import { PERMISSION_MANAGE, PERMISSION_READ } from "../auth/permissions";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input, Select } from "../components/Field";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { Pagination } from "../components/Pagination";
import { StubNotice } from "../components/StubNotice";
import { Table, Td, Th, Tr } from "../components/Table";
import { useDocuments } from "../hooks/useDocuments";
import { useTypesDocument } from "../hooks/useTypesDocument";
import { formaterDateHeure } from "../lib/format";
import { STATUTS_DOCUMENT, libelleStatut, tonStatut } from "../lib/libelles";
import type { FiltresDocuments } from "../api/documents";
import type { Document, StatutDocument } from "../types/api";

const LIMITE = 25;

/**
 * ADM-01 — Explorateur de TOUS les documents référencés, filtrable par étude,
 * type et statut, filtres COMBINABLES.
 *
 * Les filtres vivent dans l'URL (`useSearchParams`) et non dans un état local :
 * une vue filtrée est ainsi partageable, rechargeable et survit au retour
 * arrière du navigateur.
 */
export function DocumentsPage() {
  return (
    <RequirePermission anyOf={[PERMISSION_READ, PERMISSION_MANAGE]}>
      <Explorateur />
    </RequirePermission>
  );
}

function Explorateur() {
  const [params, setParams] = useSearchParams();
  const [importOuvert, setImportOuvert] = useState(false);

  // Saisie de l'utilisateur, telle qu'elle vit dans l'URL : des chaînes.
  const saisie = useMemo(
    () => ({
      etude: params.get("etude") ?? "",
      type: params.get("type") ?? "",
      statut: (params.get("statut") ?? "") as StatutDocument | "",
      offset: Number(params.get("offset") ?? 0),
    }),
    [params],
  );

  // Traduction vers les paramètres RÉELS de `GET /api/v1/documents`. L'interface
  // filtre par NUMÉRO d'étude (4 chiffres, MET-13) : c'est ainsi que les membres
  // désignent une étude. Une saisie incomplète est ignorée plutôt qu'envoyée
  // telle quelle, qui reviendrait en 422 au lieu d'une liste vide lisible.
  const filtres = useMemo<FiltresDocuments>(() => {
    const numero = saisie.etude.trim();
    return {
      etude_numero: /^[0-9]{4}$/.test(numero) ? numero : undefined,
      type: saisie.type === "" ? undefined : saisie.type,
      statut: saisie.statut === "" ? undefined : saisie.statut,
      limit: LIMITE,
      offset: saisie.offset,
    };
  }, [saisie]);

  const documents = useDocuments(filtres);
  // Le référentiel alimente le sélecteur de type ; s'il est indisponible (stub
  // ADM-03), le filtre retombe sur une saisie libre plutôt que de disparaître.
  const types = useTypesDocument();

  function majFiltre(cle: string, valeur: string) {
    const suivant = new URLSearchParams(params);
    if (valeur === "") suivant.delete(cle);
    else suivant.set(cle, valeur);
    // Tout changement de filtre ramène en première page : rester à l'offset 42
    // sur un résultat de 3 lignes afficherait un tableau vide trompeur.
    suivant.delete("offset");
    setParams(suivant, { replace: true });
  }

  const filtresActifs = saisie.etude !== "" || saisie.type !== "" || saisie.statut !== "";

  return (
    <>
      <PageHeader
        titre="Explorateur de documents"
        reference="ADM-01"
        description="Tous les documents stockés ou référencés, avec leur lien d'ouverture sur le Drive partagé."
        actions={
          <PermissionGate
            anyOf={[PERMISSION_MANAGE]}
            sinon={
              <span className="text-xs text-muted">
                L'import requiert le droit eticdocs.manage.
              </span>
            }
          >
            <Button variante="primaire" onClick={() => setImportOuvert(true)}>
              Importer un document
            </Button>
          </PermissionGate>
        }
      />

      <Card className="mb-4">
        <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
          {/* Filtre par `?etude_numero=` : le numéro à 4 chiffres dérivé du nom
              de la transaction HubSpot (MET-13), seul identifiant d'étude que
              les membres manipulent. Le filtre ne part qu'une fois les 4 chiffres
              saisis, pour ne pas enchaîner des requêtes sur une saisie partielle. */}
          <Field libelle="Étude" indice="Numéro à 4 chiffres">
            {(id) => (
              <Input
                id={id}
                value={saisie.etude}
                inputMode="numeric"
                maxLength={4}
                placeholder="0421"
                onChange={(e) => majFiltre("etude", e.target.value)}
              />
            )}
          </Field>

          <Field libelle="Type de document">
            {(id) => (
              <Select
                id={id}
                value={saisie.type}
                onChange={(e) => majFiltre("type", e.target.value)}
              >
                <option value="">Tous les types</option>
                {(types.data ?? []).map((type) => (
                  <option key={type.id} value={type.code}>
                    {type.code} — {type.libelle}
                  </option>
                ))}
              </Select>
            )}
          </Field>

          <Field libelle="Statut">
            {(id) => (
              <Select
                id={id}
                value={saisie.statut}
                onChange={(e) => majFiltre("statut", e.target.value)}
              >
                <option value="">Tous les statuts</option>
                {STATUTS_DOCUMENT.map((statut) => (
                  <option key={statut} value={statut}>
                    {libelleStatut(statut)}
                  </option>
                ))}
              </Select>
            )}
          </Field>

          <div className="flex items-end">
            <Button
              variante="secondaire"
              disabled={!filtresActifs}
              onClick={() => setParams(new URLSearchParams(), { replace: true })}
            >
              Réinitialiser les filtres
            </Button>
          </div>
        </div>
      </Card>

      <Card>
        <EtatRequete
          chargement={documents.isPending}
          erreur={documents.error}
          vide={(documents.data?.items.length ?? 0) === 0}
          onReessayer={() => void documents.refetch()}
          titreVide={filtresActifs ? "Aucun document pour ces filtres" : "Aucun document référencé"}
          descriptionVide={
            filtresActifs
              ? "Aucun document ne correspond à la combinaison étude / type / statut choisie."
              : "Les documents apparaîtront ici dès qu'un premier fichier sera importé et rattaché à une étude (ADM-02)."
          }
          lignesSquelette={6}
        >
          <Table>
            <thead>
              <tr>
                <Th>Fichier</Th>
                <Th>Étude</Th>
                <Th>Type</Th>
                <Th>Statut</Th>
                <Th>Référencé le</Th>
                <Th>Drive</Th>
              </tr>
            </thead>
            <tbody>
              {(documents.data?.items ?? []).map((document) => (
                <LigneDocument key={document.id} document={document} />
              ))}
            </tbody>
          </Table>

          <Pagination
            total={documents.data?.total ?? 0}
            limit={documents.data?.limit ?? LIMITE}
            offset={documents.data?.offset ?? 0}
            onChangerOffset={(offset) => majFiltre("offset", String(offset))}
          />
        </EtatRequete>
      </Card>

      <Modal
        ouvert={importOuvert}
        titre="Importer un document"
        description="ADM-02 — rattachement à une étude et dépôt dans son dossier Drive."
        onFermer={() => setImportOuvert(false)}
      >
        <StubNotice reference="TODO(Lot 1 — ADM-02, §15.3) : statut à l'import non tranché.">
          L'endpoint <code>POST /api/v1/documents</code> est un stub au Lot 1 et répond{" "}
          <code>501 not_implemented</code>. L'écran d'import n'est donc pas proposé plutôt que de
          faire échouer un envoi de fichier : le point ouvert §15.3 (statut attribué aux documents
          importés) doit être tranché avant.
        </StubNotice>
      </Modal>
    </>
  );
}

/**
 * Une ligne de l'explorateur.
 *
 * Deux choix imposés par le contrat d'API :
 *   • la colonne « Étude » affiche l'IDENTIFIANT — `DocumentOut` ne porte pas
 *     le numéro d'étude, et l'afficher exigerait une requête par ligne (le
 *     N+1 que l'explorateur doit éviter, ADM-01) ;
 *   • le lien Drive vient de `lien_drive`, jamais d'une URL reconstruite : le
 *     champ est nullable au contrat, et un lien absent se dit.
 */
function LigneDocument({ document }: { document: Document }) {
  const lien = lienDrive(document);
  return (
    <Tr>
      <Td className="font-medium text-ink">{document.nom_fichier}</Td>
      <Td>
        {/* Le numéro métier est dénormalisé sur la ligne (`etude_numero`) : afficher
            la clé technique n'aurait aucun sens pour un membre. Le lien, lui, reste
            sur l'identifiant, qui est ce que route `/etudes/:id` attend. */}
        <Link to={`/etudes/${document.etude_id}`}>
          {document.etude_numero ?? `#${document.etude_id}`}
        </Link>
      </Td>
      <Td>{document.type_code ?? `#${document.type_document_id}`}</Td>
      <Td>
        <Badge ton={tonStatut(document.statut)}>{libelleStatut(document.statut)}</Badge>
      </Td>
      <Td className="text-muted">{formaterDateHeure(document.created_at)}</Td>
      <Td>
        {/* INT-04 : le contenu n'est jamais servi par l'API, on ouvre le
            fichier sur le Drive partagé. */}
        {lien ? (
          <a href={lien} target="_blank" rel="noreferrer noopener">
            Ouvrir
          </a>
        ) : (
          <span className="text-xs text-muted">Lien indisponible</span>
        )}
      </Td>
    </Tr>
  );
}
