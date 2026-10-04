import { useState } from "react";
import type { MouseEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import { estIdentifiantEtude } from "../api/etudes";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ChampRecherche } from "../components/ChampRecherche";
import { CellulesColonnes, EnTetesColonnes } from "../components/Colonnes";
import { EnTeteTriable } from "../components/EnTeteTriable";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input, Select } from "../components/Field";
import { IconeExterne } from "../components/Icones";
import { LienExterne } from "../components/LienExterne";
import { Modal } from "../components/Modal";
import { OutilsListe } from "../components/OutilsListe";
import { PageHeader } from "../components/PageHeader";
import { Pagination } from "../components/Pagination";
import { SelecteurColonnes } from "../components/SelecteurColonnes";
import { Table, Td, Th, Tr } from "../components/Table";
import { ErrorState } from "../components/ErrorState";
import { useColonnes, type Colonne } from "../hooks/useColonnes";
import {
  useChangerStatutDocument,
  useDocuments,
  useImporterDocument,
} from "../hooks/useDocuments";
import { useExporterPdf } from "../hooks/useGeneration";
import { useEtudeParNumero, useIntervenants } from "../hooks/useEtudes";
import { useParametresListe, useRecadrerPage } from "../hooks/useParametresListe";
import { useTypesDocument } from "../hooks/useTypesDocument";
import { erreursChamps } from "../lib/erreurs";
import { libelleEtude } from "../lib/etudes";
import { libelleContact, libelleContactInconnu, libelleIntervenant } from "../lib/intervenants";
import { estActivationLigne } from "../lib/ligne";
import { formaterDateHeure } from "../lib/format";
import { STATUTS_DOCUMENT, libelleRole, libelleStatut, tonStatut } from "../lib/libelles";
import { estTypeIntervenant } from "../lib/typesDocument";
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
      <Badge ton={tonStatut(document.statut)}>{document.statut_libelle}</Badge>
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
    cle: "intervenant",
    libelle: "Intervenant",
    // Seuls les documents intervenants (RM, ARM) en désignent un : partout ailleurs la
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

// Par défaut : où est le document (étude), ce qu'il est (type), où il en est (statut) et
// depuis quand (référencé le). La date de modification et l'identifiant Drive sont à la
// demande.
const VISIBLES_PAR_DEFAUT = ["etude", "type", "statut", "created_at"];

/** Changement de statut en attente de confirmation : le document tel qu'il était affiché. */
interface DemandeStatut {
  document: Document;
  vers: StatutDocument;
}

/** Types proposés au FILTRE : les actifs d'abord, puis les désactivés — signalés comme
 *  tels —, chacun par code. */
function ordonnerTypesFiltre(types: TypeDocument[]): TypeDocument[] {
  return [...types].sort(
    (a, b) => Number(b.actif) - Number(a.actif) || a.code.localeCompare(b.code),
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
  const nomsIndisponibles = (intervenants.data?.sources_indisponibles ?? []).length > 0;
  // Un `?intervenant=` absent de la liste (lien ancien, liste pas encore chargée, HubSpot
  // muet) reste affiché : le menu ne doit pas dire « Tous » pendant qu'il filtre.
  const intervenantHorsListe =
    saisie.intervenant !== "" &&
    !optionsIntervenants.some((i) => i.hubspot_contact_id === saisie.intervenant);

  // Le référentiel COMPLET alimente le sélecteur de type : les documents d'un type
  // désactivé restent à retrouver (seul l'import se limite aux types actifs). S'il est
  // indisponible, le filtre retombe sur une saisie libre du code — le `select` vide
  // laisserait croire à un filtre réinitialisé alors que `?type=CE` reste actif.
  const types = useTypesDocument();
  const referentielIndisponible = types.isError;
  const optionsTypes = ordonnerTypesFiltre(types.data ?? []);
  // Un `?type=` que le référentiel ne connaît pas (lien ancien, code supprimé) reste
  // affiché tel quel : le menu ne doit pas montrer « Tous les types » pendant qu'il filtre.
  const typeHorsReferentiel =
    saisie.type !== "" && types.isSuccess && !optionsTypes.some((t) => t.code === saisie.type);
  // `actif` : un type désactivé ne doit plus recevoir de nouveaux documents — le backend
  // le refuse, l'import ne le propose donc pas. Tiré du référentiel déjà chargé.
  const typesImport = (types.data ?? []).filter((type) => type.actif);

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
                          {type.code} — {type.libelle}
                          {type.actif ? "" : " (désactivé)"}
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
                      nomsIndisponibles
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
    </>
  );
}

/**
 * Intervenant désigné par un document (MET-16), nommé depuis HubSpot.
 *
 * Le document ne porte que l'identifiant de contact : le nom est LU dans la liste des
 * intervenants connus — la requête du filtre, mutualisée par react-query — et jamais
 * stocké par ETIC Docs (MET-18). Liste absente ou HubSpot muet : l'identifiant s'affiche,
 * ce qui reste vrai, plutôt qu'un vide qui laisserait croire à un document d'étude.
 *
 * Un document d'une autre famille ne désigne personne : la cellule reste un tiret.
 */
function CelluleIntervenant({ hubspotContactId }: { hubspotContactId: string | null | undefined }) {
  const intervenants = useIntervenants();
  if (!hubspotContactId) return <span className="text-muted">—</span>;
  return <>{libelleContact(hubspotContactId, intervenants.data?.items)}</>;
}

/**
 * Une ligne de l'explorateur. Un clic dessus ouvre le fichier sur le Drive
 * partagé, dans un autre onglet (INT-04 : le contenu n'est jamais servi par l'API).
 *
 * Le lien vient de `lien_drive`, calculé par le serveur à partir de `drive_file_id` :
 * le front ne fabrique AUCUNE URL Drive — un repli codé ici dupliquerait une règle du
 * backend et survivrait en silence à un changement de mode de partage. Le champ est
 * nullable au contrat : un lien absent se dit à côté du nom, la ligne n'étant alors
 * pas cliquable.
 *
 * Les boutons de statut viennent de `transitions_possibles`, calculé par le
 * serveur : l'interface ne recopie pas la machine à états. Un document signé
 * (état final) n'en porte aucun.
 */
function LigneDocument({
  document,
  colonnes,
  onChangerStatut,
}: {
  document: Document;
  colonnes: Colonne<Document>[];
  onChangerStatut: (vers: StatutDocument) => void;
}) {
  const lien = document.lien_drive;
  const pdf = useExporterPdf();
  // La réponse de l'export porte le document à jour : le PDF qui vient d'être produit
  // s'affiche sans attendre la relecture de la liste.
  const lienPdf = pdf.data?.lien_pdf ?? document.lien_pdf;

  function ouvrir(evenement: MouseEvent<HTMLTableRowElement>) {
    if (!lien || !estActivationLigne(evenement)) return;
    window.open(lien, "_blank", "noopener,noreferrer");
  }

  return (
    <Tr onClick={lien ? ouvrir : undefined} title={lien ? "Ouvrir sur le Drive" : undefined}>
      <Td className="font-medium text-ink">
        <span className="inline-flex flex-wrap items-center gap-1.5">
          {document.nom_fichier}
          {lien ? (
            <IconeExterne className="text-muted" />
          ) : (
            <span className="text-xs font-normal text-muted">(lien indisponible)</span>
          )}
          {/* GEN-05 — le PDF se lit À CÔTÉ du document, pas à sa place : les deux fichiers
              existent dans le même dossier Drive et s'ouvrent l'un comme l'autre. */}
          {lienPdf && (
            <LienExterne href={lienPdf} className="text-xs font-normal">
              PDF
            </LienExterne>
          )}
        </span>
        {pdf.error && (
          <div className="mt-2 max-w-md">
            <ErrorState erreur={pdf.error} compact />
          </div>
        )}
      </Td>
      <CellulesColonnes colonnes={colonnes} ligne={document} />
      <Td>
        <div className="flex flex-wrap justify-end gap-1">
          {/* Réservé aux documents GÉNÉRÉS : un fichier importé par un membre n'est pas un
              document natif Google et le serveur refuse l'export. Il reste proposé après un
              premier export — un document corrigé à la main se réexporte, le PDF précédent
              partant à la corbeille du Drive. */}
          {document.origine === "genere" && (
            <Button
              taille="sm"
              variante="discret"
              className="whitespace-nowrap"
              occupe={pdf.isPending}
              onClick={() => pdf.mutate(document.id)}
            >
              {lienPdf ? "Réexporter en PDF" : "Exporter en PDF"}
            </Button>
          )}
          {document.transitions_possibles.map((vers) => (
            <Button
              key={vers}
              taille="sm"
              variante="discret"
              className="whitespace-nowrap"
              onClick={() => onChangerStatut(vers)}
            >
              Passer à « {libelleStatut(vers)} »
            </Button>
          ))}
        </div>
      </Td>
    </Tr>
  );
}

/**
 * DATA-03 — Confirmation d'un changement de statut. Le passage à « Signé » n'est
 * pas anodin : le statut atteste l'état contractuel réel du document.
 *
 * Un 409 dit que la transition n'est plus admissible — refusée, ou le statut a
 * changé entre-temps (autre onglet, autre membre). Réessayer à l'identique
 * échouerait : la boîte propose de recharger la liste, qui affichera le statut
 * réel et les seuls changements encore possibles.
 */
function ModaleStatut({
  demande,
  onFermer,
  onApplique,
}: {
  demande: DemandeStatut;
  onFermer: () => void;
  onApplique: (document: Document) => void;
}) {
  const { document, vers } = demande;
  const changement = useChangerStatutDocument();
  const queryClient = useQueryClient();
  const conflit = changement.error?.status === 409;

  function confirmer() {
    changement.mutate({ id: document.id, statut: vers }, { onSuccess: onApplique });
  }

  function recharger() {
    void queryClient.invalidateQueries({ queryKey: ["documents"] });
    onFermer();
  }

  return (
    <Modal
      titre={`Passer au statut « ${libelleStatut(vers)} » ?`}
      description="Le changement est journalisé et ne peut pas être annulé depuis l'admin."
      // Pas de fermeture pendant l'envoi : le résultat doit s'afficher ici.
      onFermer={() => {
        if (!changement.isPending) onFermer();
      }}
      actions={
        conflit ? (
          <>
            <Button variante="secondaire" onClick={onFermer}>
              Fermer
            </Button>
            <Button variante="primaire" onClick={recharger}>
              Recharger la liste
            </Button>
          </>
        ) : (
          <>
            <Button variante="secondaire" disabled={changement.isPending} onClick={onFermer}>
              Annuler
            </Button>
            <Button variante="primaire" occupe={changement.isPending} onClick={confirmer}>
              Confirmer
            </Button>
          </>
        )
      }
    >
      <div className="grid gap-3">
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5">
          <dt className="text-muted">Fichier</dt>
          <dd className="min-w-0 break-words font-medium">{document.nom_fichier}</dd>
          <dt className="text-muted">Étude</dt>
          <dd>{libelleEtude(document.etude_numero, document.etude_id)}</dd>
          {/* Un document intervenant atteste l'état d'une mission : dire de qui il s'agit
              avant de confirmer évite de faire passer à « Signé » le RM d'un autre. */}
          {document.hubspot_contact_id && (
            <>
              <dt className="text-muted">Intervenant</dt>
              <dd>
                <CelluleIntervenant hubspotContactId={document.hubspot_contact_id} />
              </dd>
            </>
          )}
          <dt className="text-muted">Statut</dt>
          <dd className="flex items-center gap-2">
            <Badge ton={tonStatut(document.statut)}>{document.statut_libelle}</Badge>
            <span aria-hidden="true" className="text-muted">
              →
            </span>
            <span className="sr-only">vers</span>
            <Badge ton={tonStatut(vers)}>{libelleStatut(vers)}</Badge>
          </dd>
        </dl>

        {vers === "signe" && (
          <p className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-ink">
            « Signé » atteste que le document a été signé par toutes les parties. Ne
            l'appliquez qu'une fois la version signée en main.
          </p>
        )}

        {changement.error && <ErrorState erreur={changement.error} compact />}
        {conflit && (
          <p className="text-muted">
            La liste affichée n'est peut-être plus à jour : rechargez-la pour voir le statut
            actuel du document et les changements encore possibles.
          </p>
        )}
      </div>
    </Modal>
  );
}

/**
 * ADM-02 — Import d'un document non généré par ETIC Docs.
 *
 * Le formulaire ne porte que ce que l'exigence demande : un fichier, l'étude de
 * rattachement, le type et le STATUT.
 *
 * Le statut est choisi **obligatoirement**, sans valeur présélectionnée (décision §15.3) :
 * aucune option n'est cochée d'avance et l'import ne part pas tant qu'aucune ne l'est. Le
 * serveur refuserait de toute façon en `422` ; le dire ici évite un aller-retour et un
 * message technique.
 *
 * L'étude est désignée par son IDENTIFIANT (MET-13, §5.1.1) : c'est ainsi que
 * les membres la connaissent. La résolution numéro → identifiant se fait par la
 * liste des études, pas par une saisie d'identifiant technique.
 *
 * MET-16 — l'INTERVENANT est demandé quand, et seulement quand, le type choisi appartient
 * à la famille `intervenant` (RM, ARM) : le champ apparaît au choix du type et disparaît
 * dès qu'un autre type est choisi, la valeur retenue partant avec lui. Le serveur refuse
 * en effet les deux erreurs symétriques — un document intervenant sans intervenant, un
 * intervenant posé sur une autre famille — et le formulaire ne peut donc en produire
 * aucune. Les options sont les intervenants CONNUS, toutes études confondues : ceux de
 * l'étude ne sont pas filtrables ici sans relire son JSON, que le serveur resynchronise
 * de toute façon avant de trancher — un contact que HubSpot vient d'associer à la
 * transaction passe ainsi du premier coup.
 *
 * `types` : les types ACTIFS du référentiel, seuls à pouvoir recevoir un document.
 */
function FormulaireImport({
  onFermer,
  numeroEtudePrerempli,
  types,
}: {
  onFermer: () => void;
  numeroEtudePrerempli: string;
  types: TypeDocument[];
}) {
  const [numero, setNumero] = useState(numeroEtudePrerempli);
  const [typeId, setTypeId] = useState("");
  // Aucune présélection : `""` n'est pas un statut, c'est l'absence de choix.
  const [statut, setStatut] = useState<StatutDocument | "">("");
  const [intervenantId, setIntervenantId] = useState("");
  const [fichier, setFichier] = useState<File | null>(null);
  const typeChoisi = types.find((type) => String(type.id) === typeId);
  const documentIntervenant = estTypeIntervenant(typeChoisi);
  const intervenants = useIntervenants();
  const optionsIntervenants = intervenants.data?.items ?? [];
  const nomsIndisponibles = (intervenants.data?.sources_indisponibles ?? []).length > 0;
  // L'étude désignée est celle qui porte EXACTEMENT l'identifiant saisi, résolue pour
  // cette saisie-là : ni « la première étude » quand la saisie est incomplète, ni l'étude
  // de la saisie précédente pendant la frappe.
  const saisieNumero = numero.trim();
  const numeroValide = estIdentifiantEtude(saisieNumero);
  const recherche = useEtudeParNumero(saisieNumero);
  const etude = numeroValide && recherche.isSuccess ? recherche.data : null;
  const importation = useImporterDocument();

  const pret =
    fichier !== null &&
    typeId !== "" &&
    statut !== "" &&
    etude !== null &&
    (!documentIntervenant || intervenantId !== "");

  function indiceEtude(): string {
    if (saisieNumero === "") {
      return "Identifiant de l'étude, tel qu'il figure en tête du nom de la transaction (3732, ou 41171 pour le BC 1 de la convention cadre 4117).";
    }
    if (!numeroValide) {
      return "Identifiant incomplet ou invalide : 4 chiffres, suivis du numéro de bon de commande pour un BC.";
    }
    if (recherche.isError) return "Impossible de vérifier cet identifiant pour le moment.";
    if (!recherche.isSuccess) return "Recherche de l'étude…";
    if (etude === null) return "Aucune étude ne porte ce numéro.";
    return `Étude ${etude.numero} — transaction ${etude.hubspot_deal_id}`;
  }

  /** Le type commande le champ « Intervenant » : changer de type oublie la personne
   *  choisie, pour qu'un intervenant retenu sur un RM ne parte jamais avec une convention
   *  d'étude — ce que le serveur refuserait, à raison. */
  function choisirType(valeur: string) {
    setTypeId(valeur);
    setIntervenantId("");
  }

  function indiceIntervenant(): string {
    if (intervenants.isError) {
      return "La liste des intervenants n'a pas pu être lue : réessayez dans quelques instants.";
    }
    if (nomsIndisponibles) {
      return "HubSpot n'a pas répondu : les intervenants sont proposés sans leur nom.";
    }
    if (intervenants.isSuccess && optionsIntervenants.length === 0) {
      return `Aucun intervenant n'est connu pour le moment. Associez le contact à la transaction dans HubSpot avec le libellé « ${libelleRole("intervenant")} », puis resynchronisez l'étude depuis sa fiche.`;
    }
    return `La liste réunit les intervenants connus de toutes les études : choisissez celui de cette étude-ci, le fichier est déposé dans son dossier. S'il n'y figure pas, associez-le à la transaction dans HubSpot avec le libellé « ${libelleRole("intervenant")} », puis resynchronisez l'étude depuis sa fiche.`;
  }

  function envoyer() {
    if (!fichier || !etude || statut === "") return;
    const formulaire = new FormData();
    formulaire.append("fichier", fichier);
    formulaire.append("etude_id", String(etude.id));
    formulaire.append("type_document_id", typeId);
    // Valeur SANS accent (`envoye`, `signe`) : le libellé accentué est un affichage.
    formulaire.append("statut", statut);
    // Le champ n'est ENVOYÉ que pour la famille qui l'attend : sur une autre, même vide,
    // il vaudrait un intervenant fourni et ferait refuser l'import.
    if (documentIntervenant) formulaire.append("hubspot_contact_id", intervenantId);
    importation.mutate(formulaire, { onSuccess: onFermer });
  }

  return (
    <Modal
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
        <Field libelle="Étude de rattachement" indice={indiceEtude()}>
          {(id) => (
            <Input
              id={id}
              value={numero}
              aria-invalid={(saisieNumero !== "" && !numeroValide) || undefined}
              inputMode="numeric"
              maxLength={8}
              placeholder="0421"
              onChange={(e) => setNumero(e.target.value)}
            />
          )}
        </Field>

        {/* L'indice dit POURQUOI le champ suivant vient d'apparaître : c'est la famille du
            type, et elle seule, qui décide qu'un document désigne un intervenant. */}
        <Field
          libelle="Type de document"
          indice={
            documentIntervenant && typeChoisi
              ? `Famille « ${typeChoisi.famille_libelle} » : ce document est celui d'un intervenant de l'étude, à choisir ci-dessous.`
              : undefined
          }
        >
          {(id) => (
            <Select id={id} value={typeId} onChange={(e) => choisirType(e.target.value)}>
              <option value="">Choisir un type…</option>
              {types.map((type) => (
                <option key={type.id} value={String(type.id)}>
                  {type.code} — {type.libelle}
                </option>
              ))}
            </Select>
          )}
        </Field>

        {/* Demandé quand, et seulement quand, le type choisi appartient à la famille
            « intervenant » : un document d'une autre famille n'en désigne aucun. */}
        {documentIntervenant && (
          <Field libelle="Intervenant de l'étude" indice={indiceIntervenant()}>
            {(id) => (
              <Select
                id={id}
                value={intervenantId}
                onChange={(e) => setIntervenantId(e.target.value)}
              >
                <option value="">Choisir un intervenant…</option>
                {optionsIntervenants.map((intervenant) => (
                  <option
                    key={intervenant.hubspot_contact_id}
                    value={intervenant.hubspot_contact_id}
                  >
                    {libelleIntervenant(intervenant)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}

        {/* Liste des statuts existants, dans l'ordre du cycle de vie, libellés accentués
            (« Envoyé », « Signé ») pour des valeurs qui ne le sont jamais. Aucune option
            n'est présélectionnée : le statut atteste l'état réel du document importé, il ne
            se devine pas. */}
        <Field
          libelle="Statut du document"
          indice={
            statut === ""
              ? "À choisir : un document ne s'importe pas sans son statut."
              : "Modifiable ensuite depuis la liste, statut par statut."
          }
        >
          {(id) => (
            <Select
              id={id}
              value={statut}
              onChange={(e) => setStatut(e.target.value as StatutDocument | "")}
            >
              <option value="">Choisir un statut…</option>
              {STATUTS_DOCUMENT.map((valeur) => (
                <option key={valeur} value={valeur}>
                  {libelleStatut(valeur)}
                </option>
              ))}
            </Select>
          )}
        </Field>

        <Field libelle="Fichier">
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

        {importation.error && (
          <ErreurImport erreur={importation.error} documentIntervenant={documentIntervenant} />
        )}
      </div>
    </Modal>
  );
}

/**
 * Refus d'un import portant sur l'intervenant (MET-16), dits en langage métier.
 *
 * Le serveur répond `422` sur le champ `hubspot_contact_id` avec un motif machine ; ce
 * motif, et non le texte, décide du message — un libellé change, un code est un contrat.
 * Chaque message dit OÙ se fait la correction : dans le formulaire pour un choix manquant
 * ou de trop, DANS HUBSPOT quand le contact n'intervient pas sur l'étude ou n'a pas de
 * nom — ETIC Docs ne peut rien y faire, et réessayer à l'identique échouerait.
 */
const REFUS_INTERVENANT: Record<string, { titre: string; message: string }> = {
  intervenant_obligatoire: {
    titre: "Intervenant à choisir",
    message:
      "Un récapitulatif de mission, comme son avenant, est le document d'un intervenant " +
      "de l'étude : choisissez-le avant d'importer.",
  },
  intervenant_non_attendu: {
    titre: "Ce type de document ne désigne pas d'intervenant",
    message:
      "Seuls les récapitulatifs de mission et leurs avenants sont rattachés à une " +
      "personne. Choisissez un type de cette famille, ou importez ce document sans " +
      "intervenant.",
  },
  intervenant_hors_etude: {
    titre: "Ce contact n'est pas intervenant de cette étude",
    message:
      "HubSpot ne le compte pas parmi les intervenants de l'étude. La correction se fait " +
      `dans HubSpot : associez-le à la transaction avec le libellé « ${libelleRole("intervenant")} », ` +
      "puis relancez l'import. Rien n'a été déposé.",
  },
  intervenant_sans_nom: {
    titre: "Fiche HubSpot incomplète",
    message:
      "Ce contact n'a ni prénom ni nom dans HubSpot : son dossier ne désignerait " +
      "personne. Complétez sa fiche dans HubSpot, puis relancez l'import. Rien n'a été " +
      "déposé.",
  },
};

function ErreurImport({
  erreur,
  documentIntervenant,
}: {
  erreur: unknown;
  documentIntervenant: boolean;
}) {
  if (erreur instanceof ApiError) {
    const motif = erreursChamps(erreur).find(
      (champ) => champ.chemin === "body.hubspot_contact_id" && champ.type !== null,
    );
    const refus = motif?.type ? REFUS_INTERVENANT[motif.type] : undefined;
    if (refus) return <AlerteRefus titre={refus.titre} message={refus.message} />;
    // Un import intervenant lit le prénom et le nom dans HubSpot, le temps de nommer le
    // dossier de dépôt : le CRM muet, l'import s'arrête AVANT tout dépôt. Pour un autre
    // document, ou le Drive indisponible, l'état commun le dit sans se tromper de cause.
    if (
      documentIntervenant &&
      erreur.estServiceExterneIndisponible &&
      erreur.details?.["service"] === "hubspot"
    ) {
      return (
        <AlerteRefus
          titre="HubSpot est injoignable"
          message={
            "Le dossier de l'intervenant porte son prénom et son nom, lus dans HubSpot, " +
            "qui ne répond pas. Rien n'a été déposé : réessayez dans quelques instants."
          }
        />
      );
    }
  }
  return <ErrorState erreur={erreur} compact />;
}

function AlerteRefus({ titre, message }: { titre: string; message: string }) {
  return (
    <div role="alert" className="rounded-lg border border-danger/30 bg-danger/5 px-4 py-3">
      <p className="text-sm font-semibold text-danger">{titre}</p>
      <p className="mt-1 max-w-prose text-sm text-ink">{message}</p>
    </div>
  );
}
