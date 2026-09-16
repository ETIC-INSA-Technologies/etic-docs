import { useState } from "react";
import type { MouseEvent, ReactNode } from "react";
import { Link } from "react-router-dom";
import { lienDrive } from "../api/documents";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { EnTeteTriable } from "../components/EnTeteTriable";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input, Select } from "../components/Field";
import { IconeExterne } from "../components/Icones";
import { Modal } from "../components/Modal";
import { OutilsListe } from "../components/OutilsListe";
import { PageHeader } from "../components/PageHeader";
import { Pagination } from "../components/Pagination";
import { SelecteurColonnes } from "../components/SelecteurColonnes";
import { Table, Td, Th, Tr } from "../components/Table";
import { ErrorState } from "../components/ErrorState";
import { useColonnes } from "../hooks/useColonnes";
import { useDocuments, useImporterDocument } from "../hooks/useDocuments";
import { useEtudes } from "../hooks/useEtudes";
import { useParametresListe } from "../hooks/useParametresListe";
import { useRechercheUrl } from "../hooks/useRechercheUrl";
import { useTypesDocument } from "../hooks/useTypesDocument";
import { estActivationLigne } from "../lib/ligne";
import { formaterDateHeure } from "../lib/format";
import { STATUTS_DOCUMENT, libelleStatut, tonStatut } from "../lib/libelles";
import type { FiltresDocuments } from "../api/documents";
import type { Document, StatutDocument, TriDocuments } from "../types/api";

/**
 * Forme d'un identifiant d'étude (cahier §5.1.1) : 4 chiffres pour une CE ou
 * une CC, numéro de CC suivi du numéro de bon de commande pour un BC (`41171`).
 * Miroir du contrôle serveur : une saisie incomplète n'est pas envoyée.
 */
const MOTIF_IDENTIFIANT_ETUDE = /^[0-9]{4}(?:[1-9][0-9]*)?$/;

/** Colonnes triables, telles que le contrat les accepte (`?tri=`). */
const CLES_TRI: readonly TriDocuments[] = [
  "nom_fichier",
  "etude_numero",
  "type_code",
  "statut",
  "created_at",
  "updated_at",
];

/** Une colonne facultative de l'explorateur — le nom de fichier, lui, est toujours là. */
interface Colonne {
  cle: string;
  libelle: string;
  /** Clé de tri serveur ; absente, l'en-tête n'est pas cliquable. */
  tri?: TriDocuments;
  rendu: (document: Document) => ReactNode;
  classe?: string;
}

const COLONNES: Colonne[] = [
  {
    cle: "etude",
    libelle: "Étude",
    tri: "etude_numero",
    // Le numéro métier est dénormalisé sur la ligne (`etude_numero`) : afficher la clé
    // technique n'aurait aucun sens pour un membre. Le lien, lui, reste sur l'identifiant,
    // qui est ce que la route `/etudes/:id` attend.
    rendu: (document) => (
      <Link to={`/etudes/${document.etude_id}`}>
        {document.etude_numero ?? `#${document.etude_id}`}
      </Link>
    ),
  },
  {
    cle: "type",
    libelle: "Type",
    tri: "type_code",
    rendu: (document) => document.type_code ?? `#${document.type_document_id}`,
  },
  {
    cle: "statut",
    libelle: "Statut",
    tri: "statut",
    rendu: (document) => (
      <Badge ton={tonStatut(document.statut)}>{libelleStatut(document.statut)}</Badge>
    ),
  },
  {
    cle: "created_at",
    libelle: "Référencé le",
    tri: "created_at",
    rendu: (document) => formaterDateHeure(document.created_at),
    classe: "whitespace-nowrap text-muted",
  },
  {
    cle: "updated_at",
    libelle: "Modifié le",
    tri: "updated_at",
    rendu: (document) => formaterDateHeure(document.updated_at),
    classe: "whitespace-nowrap text-muted",
  },
  {
    cle: "drive_file_id",
    libelle: "Identifiant Drive",
    rendu: (document) => <span className="font-mono text-xs text-muted">{document.drive_file_id}</span>,
  },
];

const TOUTES_CLES = COLONNES.map((colonne) => colonne.cle);
const COLONNE_PAR_CLE = new Map(COLONNES.map((colonne) => [colonne.cle, colonne]));
// Par défaut : où est le document (étude), ce qu'il est (type), où il en est (statut) et
// depuis quand (référencé le). La date de modification et l'identifiant Drive sont à la
// demande.
const VISIBLES_PAR_DEFAUT = ["etude", "type", "statut", "created_at"];

/**
 * ADM-01 — Explorateur de TOUS les documents référencés, filtrable par étude,
 * type et statut, filtres COMBINABLES, triable par en-tête de colonne.
 *
 * Les filtres, le tri et la page vivent dans l'URL (`useParametresListe`) et non
 * dans un état local : une vue filtrée est ainsi partageable, rechargeable et
 * survit au retour arrière du navigateur.
 *
 * Un clic sur une ligne ouvre le fichier sur le Drive partagé (INT-04 : le
 * contenu n'est jamais servi par l'API) — sans bouton « Ouvrir ».
 */
export function DocumentsPage() {
  const liste = useParametresListe(CLES_TRI, { tri: "created_at", sens: "desc", limit: 25 });
  const { params } = liste;
  const [importOuvert, setImportOuvert] = useState(false);

  // Saisie de l'utilisateur, telle qu'elle vit dans l'URL : des chaînes.
  const saisie = {
    etude: params.get("etude") ?? "",
    type: params.get("type") ?? "",
    statut: (params.get("statut") ?? "") as StatutDocument | "",
    recherche: params.get("recherche") ?? "",
  };
  const [recherche, setRecherche] = useRechercheUrl(saisie.recherche, (valeur) =>
    liste.definirFiltre("recherche", valeur),
  );

  // Traduction vers les paramètres RÉELS de `GET /api/v1/documents`. L'interface
  // filtre par IDENTIFIANT d'étude (MET-13, cahier §5.1.1) : c'est ainsi que les membres
  // désignent une étude. Une saisie incomplète est ignorée plutôt qu'envoyée
  // telle quelle, qui reviendrait en 422 au lieu d'une liste vide lisible.
  const numero = saisie.etude.trim();
  const filtres: FiltresDocuments = {
    etude_numero: MOTIF_IDENTIFIANT_ETUDE.test(numero) ? numero : undefined,
    type: saisie.type === "" ? undefined : saisie.type,
    statut: saisie.statut === "" ? undefined : saisie.statut,
    recherche: saisie.recherche === "" ? undefined : saisie.recherche,
    tri: liste.tri,
    sens: liste.sens,
    limit: liste.limit,
    offset: liste.offset,
  };

  const documents = useDocuments(filtres);
  // Le référentiel alimente le sélecteur de type. S'il est indisponible, le
  // filtre retombe sur une saisie libre du code — le `select` vide laisserait
  // croire à un filtre réinitialisé alors que `?type=CE` reste actif côté requête.
  const types = useTypesDocument({ actifs_seulement: true });
  const referentielIndisponible = types.isError;

  const { preferences, basculer, reordonner } = useColonnes(
    "documents",
    TOUTES_CLES,
    VISIBLES_PAR_DEFAUT,
  );
  const colonnesActives = preferences.ordre
    .filter((cle) => preferences.visibles.includes(cle))
    .map((cle) => COLONNE_PAR_CLE.get(cle))
    .filter((colonne): colonne is Colonne => colonne !== undefined);

  const filtresActifs =
    saisie.etude !== "" || saisie.type !== "" || saisie.statut !== "" || saisie.recherche !== "";

  function reinitialiser() {
    setRecherche("");
    liste.reinitialiserFiltres();
  }

  return (
    <>
      <PageHeader
        titre="Explorateur de documents"
        description="Tous les documents stockés ou référencés. Un clic sur une ligne ouvre le fichier sur le Drive partagé."
        actions={
          <Button variante="primaire" onClick={() => setImportOuvert(true)}>
            Importer un document
          </Button>
        }
      />

      <OutilsListe
        total={documents.data?.total}
        offset={liste.offset}
        nombre={documents.data?.items.length ?? 0}
        limit={liste.limit}
        onChangerLimit={liste.definirLimit}
        filtres={
          <>
            <div className="w-60">
              <Field libelle="Rechercher" invisible>
                {(id) => (
                  <Input
                    id={id}
                    type="search"
                    value={recherche}
                    placeholder="Rechercher un fichier…"
                    autoComplete="off"
                    onChange={(e) => setRecherche(e.target.value)}
                  />
                )}
              </Field>
            </div>
            {/* Filtre par `?etude_numero=` : l'identifiant dérivé du nom de la transaction
                HubSpot (MET-13), seul identifiant d'étude que les membres manipulent. Il ne
                part qu'une fois complet, pour ne pas enchaîner des requêtes sur une saisie
                partielle. */}
            <div className="w-32">
              <Field libelle="Étude" invisible>
                {(id) => (
                  <Input
                    id={id}
                    value={saisie.etude}
                    inputMode="numeric"
                    maxLength={8}
                    placeholder="Étude (0421)"
                    title="Identifiant de l'étude, ex. 3732 ou 41171"
                    onChange={(e) => liste.definirFiltre("etude", e.target.value)}
                  />
                )}
              </Field>
            </div>
            <div className="w-52">
              <Field libelle="Type de document" invisible>
                {(id) =>
                  referentielIndisponible ? (
                    <Input
                      id={id}
                      value={saisie.type}
                      placeholder="Code du type (CE, FA…)"
                      title="Référentiel indisponible : saisissez le code du type."
                      spellCheck={false}
                      onChange={(e) => liste.definirFiltre("type", e.target.value)}
                    />
                  ) : (
                    <Select
                      id={id}
                      value={saisie.type}
                      onChange={(e) => liste.definirFiltre("type", e.target.value)}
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
            </div>
            <div className="w-40">
              <Field libelle="Statut" invisible>
                {(id) => (
                  <Select
                    id={id}
                    value={saisie.statut}
                    onChange={(e) => liste.definirFiltre("statut", e.target.value)}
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
            </div>
            {filtresActifs && (
              <Button variante="discret" taille="sm" onClick={reinitialiser}>
                Réinitialiser
              </Button>
            )}
          </>
        }
      >
        <SelecteurColonnes
          ordre={preferences.ordre}
          visibles={preferences.visibles}
          libelleDe={(cle) => COLONNE_PAR_CLE.get(cle)?.libelle}
          onBasculer={basculer}
          onReordonner={reordonner}
        />
      </OutilsListe>

      <Card>
        <EtatRequete
          chargement={documents.isPending}
          erreur={documents.error}
          vide={(documents.data?.items.length ?? 0) === 0}
          onReessayer={() => void documents.refetch()}
          titreVide={filtresActifs ? "Aucun document pour ces filtres" : "Aucun document référencé"}
          descriptionVide={
            filtresActifs
              ? "Aucun document ne correspond à la combinaison recherche / étude / type / statut choisie."
              : "Les documents apparaîtront ici dès qu'un premier fichier sera importé et rattaché à une étude."
          }
          lignesSquelette={6}
        >
          <Table>
            <thead>
              <tr>
                <EnTeteTriable
                  libelle="Fichier"
                  cle="nom_fichier"
                  etat={liste}
                  onTrier={liste.trierPar}
                />
                {colonnesActives.map((colonne) =>
                  colonne.tri ? (
                    <EnTeteTriable
                      key={colonne.cle}
                      libelle={colonne.libelle}
                      cle={colonne.tri}
                      etat={liste}
                      onTrier={liste.trierPar}
                    />
                  ) : (
                    <Th key={colonne.cle}>{colonne.libelle}</Th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {(documents.data?.items ?? []).map((document) => (
                <LigneDocument key={document.id} document={document} colonnes={colonnesActives} />
              ))}
            </tbody>
          </Table>

          <Pagination
            total={documents.data?.total ?? 0}
            limit={liste.limit}
            offset={liste.offset}
            onChangerOffset={liste.definirOffset}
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
 * Une ligne de l'explorateur. Un clic dessus ouvre le fichier sur le Drive
 * partagé, dans un autre onglet ; le lien vient de `lien_drive`, jamais d'une
 * URL reconstruite — le champ est nullable au contrat, et un lien absent se dit
 * à côté du nom, la ligne n'étant alors pas cliquable.
 */
function LigneDocument({ document, colonnes }: { document: Document; colonnes: Colonne[] }) {
  const lien = lienDrive(document);

  function ouvrir(evenement: MouseEvent<HTMLTableRowElement>) {
    if (!lien || !estActivationLigne(evenement)) return;
    window.open(lien, "_blank", "noopener,noreferrer");
  }

  return (
    <Tr onClick={lien ? ouvrir : undefined} title={lien ? "Ouvrir sur le Drive" : undefined}>
      <Td className="font-medium text-ink">
        <span className="inline-flex items-center gap-1.5">
          {document.nom_fichier}
          {lien ? (
            <IconeExterne className="text-muted" />
          ) : (
            <span className="text-xs font-normal text-muted">(lien indisponible)</span>
          )}
        </span>
      </Td>
      {colonnes.map((colonne) => (
        <Td key={colonne.cle} className={colonne.classe}>
          {colonne.rendu(document)}
        </Td>
      ))}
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
              // Confort seulement : la liste blanche fait foi côté serveur (FORMATS_IMPORT).
              accept=".pdf,.docx,.xlsx,.pptx,.odt,.ods,.odp,.doc,.xls,.ppt,.png,.jpg,.jpeg"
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
