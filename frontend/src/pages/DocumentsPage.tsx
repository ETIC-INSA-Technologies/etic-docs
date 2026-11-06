import { useState } from "react";
import { Link } from "react-router-dom";
import { estIdentifiantEtude } from "../api/etudes";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ChampRecherche } from "../components/ChampRecherche";
import { EnTetesColonnes } from "../components/Colonnes";
import { CelluleIntervenant } from "../components/documents/CelluleIntervenant";
import {
  COLONNE_AUTEUR,
  COLONNE_STATUT,
  COLONNE_TYPE,
} from "../components/documents/colonnesDocument";
import { FormulaireImport } from "../components/documents/ImportDocument";
import { LigneDocument } from "../components/documents/LigneDocument";
import { ModaleLivrable } from "../components/documents/ModaleLivrable";
import { ModaleSignature, type DemandeSignature } from "../components/documents/ModaleSignature";
import { ModaleStatut, type DemandeStatut } from "../components/documents/ModaleStatut";
import { ModaleSuppressionDocument } from "../components/documents/ModaleSuppressionDocument";
import { EnTeteTriable } from "../components/EnTeteTriable";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input, Select } from "../components/Field";
import { OutilsListe } from "../components/OutilsListe";
import { PageHeader } from "../components/PageHeader";
import { Pagination } from "../components/Pagination";
import { SelecteurColonnes } from "../components/SelecteurColonnes";
import { Table, Th } from "../components/Table";
import { useColonnes, type Colonne } from "../hooks/useColonnes";
import { useDocuments } from "../hooks/useDocuments";
import { useIntervenants } from "../hooks/useEtudes";
import { useParametresListe, useRecadrerPage } from "../hooks/useParametresListe";
import { useTypesDocument } from "../hooks/useTypesDocument";
import { libelleEtude } from "../lib/etudes";
import {
  libelleContactInconnu,
  libelleIntervenant,
  nomsIndisponibles,
} from "../lib/intervenants";
import { formaterDateHeure } from "../lib/format";
import { STATUTS_DOCUMENT, libelleStatut } from "../lib/libelles";
import type {
  Document,
  ParamsDocuments,
  StatutDocument,
  TriDocuments,
  TypeDocument,
} from "../types/api";

/** Colonnes triables, telles que le contrat les accepte (`?tri=`). */
const CLES_TRI: readonly TriDocuments[] = [
  "nom_fichier",
  "etude_numero",
  "type_code",
  "statut",
  "created_at",
  "updated_at",
];

/** Colonnes facultatives de l'explorateur — le nom de fichier, lui, est toujours là. */
const COLONNES: Colonne<Document, TriDocuments>[] = [
  {
    cle: "etude",
    libelle: "Étude",
    tri: "etude_numero",
    // Le numéro métier est dénormalisé sur la ligne (`etude_numero`) : afficher la clé
    // technique n'aurait aucun sens pour un membre. Le lien, lui, reste sur l'identifiant,
    // qui est ce que la route `/etudes/:id` attend.
    rendu: (document) => (
      <Link to={`/etudes/${document.etude_id}`}>
        {libelleEtude(document.etude_numero, document.etude_id)}
      </Link>
    ),
  },
  { ...COLONNE_TYPE, tri: "type_code" },
  { ...COLONNE_STATUT, tri: "statut" },
  {
    cle: "created_at",
    libelle: "Référencé le",
    tri: "created_at",
    rendu: (document) => formaterDateHeure(document.created_at),
    classe: "whitespace-nowrap text-muted",
  },
  COLONNE_AUTEUR,
  {
    cle: "updated_at",
    libelle: "Modifié le",
    tri: "updated_at",
    rendu: (document) => formaterDateHeure(document.updated_at),
    classe: "whitespace-nowrap text-muted",
  },
  {
    cle: "intervenant",
    libelle: "Intervenant",
    // Seuls les documents intervenants (RM, RMAV) en désignent un : partout ailleurs la
    // colonne est vide, d'où son absence des colonnes par défaut — la liste porte surtout
    // des documents d'étude. Elle s'affiche à la demande, et le filtre par intervenant la
    // rend d'un coup utile.
    rendu: (document) => <CelluleIntervenant hubspotContactId={document.hubspot_contact_id} />,
  },
  {
    cle: "origine",
    libelle: "Origine",
    // Ce qui a produit le document : importé par un membre, ou généré par ETIC Docs. Seul
    // un document généré s'exporte en PDF, d'où l'intérêt de pouvoir les repérer.
    rendu: (document) => document.origine_libelle,
  },
  {
    cle: "drive_file_id",
    libelle: "Identifiant Drive",
    rendu: (document) => <span className="font-mono text-xs text-muted">{document.drive_file_id}</span>,
  },
];

// Par défaut : où est le document (étude), ce qu'il est (type), où il en est (statut),
// depuis quand (référencé le) et par qui (ajouté par). La date de modification et
// l'identifiant Drive sont à la demande.
const VISIBLES_PAR_DEFAUT = ["etude", "type", "statut", "created_at", "auteur"];

/** Types proposés au FILTRE : les non archivés d'abord, puis les archivés — signalés comme
 *  tels —, chacun par code. */
function ordonnerTypesFiltre(types: TypeDocument[]): TypeDocument[] {
  return [...types].sort(
    (a, b) => Number(a.archive) - Number(b.archive) || a.code.localeCompare(b.code),
  );
}

/**
 * ADM-01 — Explorateur de TOUS les documents référencés, filtrable par étude,
 * type, statut et intervenant, filtres COMBINABLES, triable par en-tête de colonne.
 *
 * Les filtres, le tri et la page vivent dans l'URL (`useParametresListe`) et non
 * dans un état local : une vue filtrée est ainsi partageable, rechargeable et
 * survit au retour arrière du navigateur.
 *
 * Un clic sur une ligne ouvre le fichier sur le Drive partagé (INT-04 : le
 * contenu n'est jamais servi par l'API) — sans bouton « Ouvrir ».
 *
 * DATA-03 — chaque ligne propose les changements de statut que le serveur déclare
 * admissibles (`transitions_possibles`), et eux seuls, derrière une confirmation.
 */
export function DocumentsPage() {
  const liste = useParametresListe(CLES_TRI, { tri: "created_at", sens: "desc", limit: 25 });
  const { params } = liste;
  const [importOuvert, setImportOuvert] = useState(false);
  const [demandeStatut, setDemandeStatut] = useState<DemandeStatut | null>(null);
  const [statutChange, setStatutChange] = useState<Document | null>(null);
  const [aRattacher, setARattacher] = useState<Document | null>(null);
  const [aSupprimer, setASupprimer] = useState<Document | null>(null);
  const [demandeSignature, setDemandeSignature] = useState<DemandeSignature | null>(null);

  // Saisie de l'utilisateur, telle qu'elle vit dans l'URL : des chaînes.
  const saisie = {
    etude: params.get("etude") ?? "",
    type: params.get("type") ?? "",
    statut: (params.get("statut") ?? "") as StatutDocument | "",
    // Identifiant de contact HubSpot exact : il est CHOISI dans la liste des intervenants
    // connus, jamais saisi — un membre ne connaît pas cet identifiant.
    intervenant: params.get("intervenant") ?? "",
    recherche: params.get("recherche") ?? "",
  };

  // Traduction vers les paramètres RÉELS de `GET /api/v1/documents`. L'interface
  // filtre par IDENTIFIANT d'étude (MET-13, cahier §5.1.1) : c'est ainsi que les membres
  // désignent une étude. Une saisie incomplète n'est pas envoyée — elle reviendrait en
  // 422 — et le champ la signale comme invalide : la liste n'est alors PAS filtrée par
  // étude, et l'écran ne doit pas le laisser croire.
  const numero = saisie.etude.trim();
  const etudeValide = estIdentifiantEtude(numero);
  const etudeInvalide = numero !== "" && !etudeValide;
  const filtres: ParamsDocuments = {
    etude_numero: etudeValide ? numero : undefined,
    type: saisie.type === "" ? undefined : saisie.type,
    statut: saisie.statut === "" ? undefined : saisie.statut,
    // Posé, il ne reste que des documents intervenants : les autres familles n'en
    // désignent aucun. Combinable avec tous les autres filtres, comme eux.
    intervenant: saisie.intervenant === "" ? undefined : saisie.intervenant,
    recherche: saisie.recherche === "" ? undefined : saisie.recherche,
    tri: liste.tri,
    sens: liste.sens,
    limit: liste.limit,
    offset: liste.offset,
  };

  const documents = useDocuments(filtres);
  useRecadrerPage(liste, documents.isPlaceholderData ? undefined : documents.data);
  // Options du filtre par intervenant : identifiants de contact des JSON d'étude, nommés
  // depuis HubSpot à chaque lecture (MET-18 — aucun nom n'est stocké ici). La même requête
  // nomme les intervenants des lignes : react-query la mutualise.
  const intervenants = useIntervenants();
  const optionsIntervenants = intervenants.data?.items ?? [];
  // Un `?intervenant=` absent de la liste (lien ancien, liste pas encore chargée, HubSpot
  // muet) reste affiché : le menu ne doit pas dire « Tous » pendant qu'il filtre.
  const intervenantHorsListe =
    saisie.intervenant !== "" &&
    !optionsIntervenants.some((i) => i.hubspot_contact_id === saisie.intervenant);

  // Le référentiel COMPLET alimente le sélecteur de type : les documents d'un type
  // archivé restent à retrouver (seul l'import se limite aux types non archivés). S'il est
  // indisponible, le filtre retombe sur une saisie libre du code — le `select` vide
  // laisserait croire à un filtre réinitialisé alors que `?type=CE` reste actif.
  const types = useTypesDocument();
  const referentielIndisponible = types.isError;
  const optionsTypes = ordonnerTypesFiltre(types.data ?? []);
  // Un `?type=` que le référentiel ne connaît pas (lien ancien, code supprimé) reste
  // affiché tel quel : le menu ne doit pas montrer « Tous les types » pendant qu'il filtre.
  const typeHorsReferentiel =
    saisie.type !== "" && types.isSuccess && !optionsTypes.some((t) => t.code === saisie.type);
  // Un type archivé ne doit plus recevoir de nouveaux documents — le backend
  // le refuse, l'import ne le propose donc pas. Tiré du référentiel déjà chargé.
  const typesImport = (types.data ?? []).filter((type) => !type.archive);

  const { colonnesActives, selecteur } = useColonnes("documents", COLONNES, VISIBLES_PAR_DEFAUT);

  // Seuls les filtres réellement envoyés comptent : un identifiant incomplet n'en est pas un.
  const filtresActifs =
    etudeValide ||
    saisie.type !== "" ||
    saisie.statut !== "" ||
    saisie.intervenant !== "" ||
    saisie.recherche !== "";

  function demanderStatut(document: Document, vers: StatutDocument) {
    setStatutChange(null);
    setDemandeStatut({ document, vers });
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
          <ChampRecherche
            liste={liste}
            placeholder="Rechercher un fichier…"
            filtresActifs={filtresActifs || etudeInvalide}
          >
            {/* Filtre par `?etude_numero=` : l'identifiant dérivé du nom de la transaction
                HubSpot (MET-13), seul identifiant d'étude que les membres manipulent. Il ne
                part qu'une fois complet, pour ne pas enchaîner des requêtes sur une saisie
                partielle. */}
            <div className="flex items-center gap-2">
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
                      aria-invalid={etudeInvalide || undefined}
                      aria-describedby={etudeInvalide ? "filtre-etude-invalide" : undefined}
                      className={etudeInvalide ? "border-danger focus:border-danger" : ""}
                      onChange={(e) => liste.definirFiltre("etude", e.target.value)}
                    />
                  )}
                </Field>
              </div>
              {etudeInvalide && (
                <span id="filtre-etude-invalide" className="text-xs text-danger">
                  Identifiant incomplet : filtre non appliqué
                </span>
              )}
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
                      {optionsTypes.map((type) => (
                        <option key={type.id} value={type.code}>
                          {type.code_affiche} — {type.libelle}
                          {type.archive ? " (archivé)" : ""}
                        </option>
                      ))}
                      {typeHorsReferentiel && (
                        <option value={saisie.type}>{saisie.type} (type inconnu)</option>
                      )}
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
            {/* Filtre par `?intervenant=` : l'identifiant de contact HubSpot, choisi par
                son nom. Seuls les récapitulatifs de mission et leurs avenants en portent
                un : le menu le dit, pour que la liste qui se vide ne surprenne pas. */}
            <div className="w-56">
              <Field libelle="Intervenant" invisible>
                {(id) => (
                  <Select
                    id={id}
                    value={saisie.intervenant}
                    title={
                      nomsIndisponibles(intervenants.data)
                        ? "HubSpot n'a pas répondu : les intervenants sont listés sans leur nom."
                        : "Ne retient que les documents rattachés à un intervenant (récapitulatifs de mission et avenants)."
                    }
                    onChange={(e) => liste.definirFiltre("intervenant", e.target.value)}
                  >
                    <option value="">Tous les intervenants</option>
                    {optionsIntervenants.map((intervenant) => (
                      <option
                        key={intervenant.hubspot_contact_id}
                        value={intervenant.hubspot_contact_id}
                      >
                        {libelleIntervenant(intervenant)}
                      </option>
                    ))}
                    {intervenantHorsListe && (
                      <option value={saisie.intervenant}>
                        {libelleContactInconnu(saisie.intervenant)}
                      </option>
                    )}
                  </Select>
                )}
              </Field>
            </div>
          </ChampRecherche>
        }
      >
        <SelecteurColonnes {...selecteur} />
      </OutilsListe>

      {statutChange && (
        <div
          role="status"
          className="mb-3 flex items-center justify-between gap-3 rounded-md border border-ok/30 bg-ok/5 px-4 py-2 text-sm text-ok"
        >
          <span>
            « {statutChange.nom_fichier} » est passé au statut « {statutChange.statut_libelle} ».
            Le changement est journalisé.
          </span>
          <Button taille="sm" variante="discret" onClick={() => setStatutChange(null)}>
            Masquer
          </Button>
        </div>
      )}

      <Card>
        <EtatRequete
          chargement={documents.isPending}
          erreur={documents.error}
          vide={(documents.data?.items.length ?? 0) === 0}
          onReessayer={() => void documents.refetch()}
          titreVide={filtresActifs ? "Aucun document pour ces filtres" : "Aucun document référencé"}
          descriptionVide={
            filtresActifs
              ? saisie.intervenant !== ""
                ? "Aucun document ne correspond à ces filtres. Le filtre par intervenant ne retient que les documents qui lui sont rattachés : récapitulatifs de mission et avenants."
                : "Aucun document ne correspond à la combinaison recherche / étude / type / statut choisie."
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
                <EnTetesColonnes colonnes={colonnesActives} etat={liste} onTrier={liste.trierPar} />
                <Th />
              </tr>
            </thead>
            <tbody>
              {(documents.data?.items ?? []).map((document) => (
                <LigneDocument
                  key={document.id}
                  document={document}
                  colonnes={colonnesActives}
                  onChangerStatut={(vers) => demanderStatut(document, vers)}
                  onRattacherLivrable={() => setARattacher(document)}
                  onSignature={(action) => setDemandeSignature({ document, action })}
                  onSupprimer={() => setASupprimer(document)}
                />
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

      {/* Montés à chaque ouverture : la saisie repart du filtre d'étude courant, et l'état
          de la mutation (erreur d'une tentative précédente) ne survit pas d'une ouverture
          ou d'un document à l'autre. */}
      {importOuvert && (
        <FormulaireImport
          onFermer={() => setImportOuvert(false)}
          numeroEtudePrerempli={saisie.etude}
          types={typesImport}
        />
      )}

      {demandeStatut && (
        <ModaleStatut
          key={`${demandeStatut.document.id}-${demandeStatut.vers}`}
          demande={demandeStatut}
          onFermer={() => setDemandeStatut(null)}
          onApplique={(document) => {
            setDemandeStatut(null);
            setStatutChange(document);
          }}
        />
      )}

      {demandeSignature && (
        <ModaleSignature
          key={`${demandeSignature.document.id}-${demandeSignature.action}`}
          demande={demandeSignature}
          onFermer={() => setDemandeSignature(null)}
        />
      )}

      {aRattacher && (
        <ModaleLivrable
          key={aRattacher.id}
          document={aRattacher}
          onFermer={() => setARattacher(null)}
        />
      )}

      {aSupprimer && (
        <ModaleSuppressionDocument
          key={aSupprimer.id}
          document={aSupprimer}
          onFermer={() => setASupprimer(null)}
        />
      )}
    </>
  );
}
