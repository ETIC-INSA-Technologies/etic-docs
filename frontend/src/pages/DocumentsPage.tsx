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
import { Field, FieldAction, Input, Select } from "../components/Field";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { Pagination } from "../components/Pagination";
import { Table, Td, Th, Tr } from "../components/Table";
import { ErrorState } from "../components/ErrorState";
import { useDocuments, useImporterDocument } from "../hooks/useDocuments";
import { useEtudes } from "../hooks/useEtudes";
import { useTypesDocument } from "../hooks/useTypesDocument";
import { formaterDateHeure } from "../lib/format";
import { STATUTS_DOCUMENT, libelleStatut, tonStatut } from "../lib/libelles";
import type { FiltresDocuments } from "../api/documents";
import type { Document, StatutDocument } from "../types/api";

const LIMITE = 25;

/**
 * Forme d'un identifiant d'étude (cahier §5.1.1) : 4 chiffres pour une CE ou
 * une CC, numéro de CC suivi du numéro de bon de commande pour un BC (`41171`).
 * Miroir du contrôle serveur : une saisie incomplète n'est pas envoyée.
 */
const MOTIF_IDENTIFIANT_ETUDE = /^[0-9]{4}(?:[1-9][0-9]*)?$/;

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
  // filtre par IDENTIFIANT d'étude (MET-13, cahier §5.1.1) : c'est ainsi que les membres
  // désignent une étude. Une saisie incomplète est ignorée plutôt qu'envoyée
  // telle quelle, qui reviendrait en 422 au lieu d'une liste vide lisible.
  const filtres = useMemo<FiltresDocuments>(() => {
    const numero = saisie.etude.trim();
    return {
      etude_numero: MOTIF_IDENTIFIANT_ETUDE.test(numero) ? numero : undefined,
      type: saisie.type === "" ? undefined : saisie.type,
      statut: saisie.statut === "" ? undefined : saisie.statut,
      limit: LIMITE,
      offset: saisie.offset,
    };
  }, [saisie]);

  const documents = useDocuments(filtres);
  // Le référentiel alimente le sélecteur de type. S'il est indisponible, le
  // filtre retombe sur une saisie libre du code — le `select` vide laisserait
  // croire à un filtre réinitialisé alors que `?type=CE` reste actif côté requête.
  const types = useTypesDocument({ actifs_seulement: true });
  const referentielIndisponible = types.isError;

  function majFiltre(cle: string, valeur: string) {
    const suivant = new URLSearchParams(params);
    if (valeur === "") suivant.delete(cle);
    else suivant.set(cle, valeur);
    // Tout changement de FILTRE ramène en première page : rester à l'offset 42
    // sur un résultat de 3 lignes afficherait un tableau vide trompeur. La garde
    // est indispensable : cette fonction est aussi l'unique callback de la
    // pagination, et sans elle « Suivant » réécrivait l'URL sans `offset` —
    // l'explorateur restait bloqué page 1, visible dès 26 documents.
    if (cle !== "offset") suivant.delete("offset");
    setParams(suivant, { replace: true });
  }

  const filtresActifs = saisie.etude !== "" || saisie.type !== "" || saisie.statut !== "";

  return (
    <>
      <PageHeader
        titre="Explorateur de documents"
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
          {/* Filtre par `?etude_numero=` : l'identifiant dérivé du nom
              de la transaction HubSpot (MET-13), seul identifiant d'étude que
              les membres manipulent. Le filtre ne part qu'une fois l'identifiant complet
              saisis, pour ne pas enchaîner des requêtes sur une saisie partielle. */}
          <Field libelle="Étude" indice="Identifiant de l'étude, ex. 3732 ou 41171">
            {(id) => (
              <Input
                id={id}
                value={saisie.etude}
                inputMode="numeric"
                maxLength={8}
                placeholder="0421"
                onChange={(e) => majFiltre("etude", e.target.value)}
              />
            )}
          </Field>

          <Field
            libelle="Type de document"
            indice={
              referentielIndisponible
                ? "Référentiel indisponible : saisissez le code du type (CE, FA…)."
                : undefined
            }
          >
            {(id) =>
              referentielIndisponible ? (
                <Input
                  id={id}
                  value={saisie.type}
                  placeholder="CE"
                  spellCheck={false}
                  onChange={(e) => majFiltre("type", e.target.value)}
                />
              ) : (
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
              )
            }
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
          chargement={documents.isPending}
          erreur={documents.error}
          vide={(documents.data?.items.length ?? 0) === 0}
          onReessayer={() => void documents.refetch()}
          titreVide={filtresActifs ? "Aucun document pour ces filtres" : "Aucun document référencé"}
          descriptionVide={
            filtresActifs
              ? "Aucun document ne correspond à la combinaison étude / type / statut choisie."
              : "Les documents apparaîtront ici dès qu'un premier fichier sera importé et rattaché à une étude."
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

      <FormulaireImport
        ouvert={importOuvert}
        onFermer={() => setImportOuvert(false)}
        numeroEtudePrerempli={saisie.etude}
      />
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


/**
 * ADM-02 — Import d'un document non généré par ETIC Docs.
 *
 * Le formulaire ne porte que ce que l'exigence demande : un fichier, l'étude de
 * rattachement et le type. Le STATUT est volontairement absent de la saisie
 * courante — le serveur applique le paramètre applicatif, et la question du
 * statut « métier » d'un document importé n'est pas tranchée (le champ existe au
 * contrat pour le jour où elle le sera).
 *
 * L'étude est désignée par son IDENTIFIANT (MET-13, §5.1.1) : c'est ainsi que
 * les membres la connaissent. La résolution numéro → identifiant se fait par la
 * liste des études, pas par une saisie d'identifiant technique.
 */
function FormulaireImport({
  ouvert,
  onFermer,
  numeroEtudePrerempli,
}: {
  ouvert: boolean;
  onFermer: () => void;
  numeroEtudePrerempli: string;
}) {
  const [numero, setNumero] = useState(numeroEtudePrerempli);
  const [typeId, setTypeId] = useState("");
  const [fichier, setFichier] = useState<File | null>(null);

  // `actifs_seulement` : un type désactivé ne doit plus recevoir de nouveaux
  // documents — le backend le refuse, l'interface ne le propose donc pas.
  const types = useTypesDocument({ actifs_seulement: true });
  const etudes = useEtudes({
    numero: MOTIF_IDENTIFIANT_ETUDE.test(numero.trim()) ? numero.trim() : undefined,
    limit: 1,
  });
  const etude = etudes.data?.items[0] ?? null;
  const importation = useImporterDocument();

  const numeroValide = MOTIF_IDENTIFIANT_ETUDE.test(numero.trim());
  const pret = fichier !== null && typeId !== "" && etude !== null;

  function envoyer() {
    if (!fichier || !etude) return;
    const formulaire = new FormData();
    formulaire.append("fichier", fichier);
    formulaire.append("etude_id", String(etude.id));
    formulaire.append("type_document_id", typeId);
    importation.mutate(formulaire, {
      onSuccess: () => {
        setFichier(null);
        onFermer();
      },
    });
  }

  return (
    <Modal
      ouvert={ouvert}
      titre="Importer un document"
      description="Le fichier est déposé dans le dossier Drive de l'étude, créé s'il n'existe pas encore."
      onFermer={onFermer}
      actions={
        <>
          <Button variante="secondaire" onClick={onFermer}>
            Annuler
          </Button>
          <Button
            variante="primaire"
            disabled={!pret || importation.isPending}
            onClick={envoyer}
          >
            {importation.isPending ? "Import en cours…" : "Importer"}
          </Button>
        </>
      }
    >
      <div className="grid gap-3">
        <Field
          libelle="Étude de rattachement"
          indice={
            numeroValide && !etudes.isPending && etude === null
              ? "Aucune étude ne porte ce numéro."
              : etude
                ? `Étude ${etude.numero} — transaction ${etude.hubspot_deal_id}`
                : "Identifiant de l'étude, tel qu'il figure en tête du nom de la transaction (3732, ou 41171 pour le BC 1 de la convention cadre 4117)."
          }
        >
          {(id) => (
            <Input
              id={id}
              value={numero}
              inputMode="numeric"
              maxLength={8}
              placeholder="0421"
              onChange={(e) => setNumero(e.target.value)}
            />
          )}
        </Field>

        <Field libelle="Type de document">
          {(id) => (
            <Select id={id} value={typeId} onChange={(e) => setTypeId(e.target.value)}>
              <option value="">Choisir un type…</option>
              {(types.data ?? []).map((type) => (
                <option key={type.id} value={String(type.id)}>
                  {type.code} — {type.libelle}
                </option>
              ))}
            </Select>
          )}
        </Field>

        <Field libelle="Fichier" indice="Le contenu est stocké sur le Drive partagé, jamais en base.">
          {(id) => (
            <input
              id={id}
              type="file"
              className="w-full text-sm text-ink file:mr-3 file:rounded-md file:border file:border-line file:bg-canvas file:px-3 file:py-1.5 file:text-sm file:text-ink"
              onChange={(e) => setFichier(e.target.files?.[0] ?? null)}
            />
          )}
        </Field>

        {importation.error && <ErrorState erreur={importation.error} compact />}
      </div>
    </Modal>
  );
}
