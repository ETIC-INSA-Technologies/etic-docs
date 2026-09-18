import { useState } from "react";
import type { MouseEvent, ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { lienDrive } from "../api/documents";
import { estIdentifiantEtude } from "../api/etudes";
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
import {
  useChangerStatutDocument,
  useDocuments,
  useImporterDocument,
} from "../hooks/useDocuments";
import { useEtudeParNumero } from "../hooks/useEtudes";
import { useParametresListe, useRecadrerPage } from "../hooks/useParametresListe";
import { useRechercheUrl } from "../hooks/useRechercheUrl";
import { useTypesDocument } from "../hooks/useTypesDocument";
import { estActivationLigne } from "../lib/ligne";
import { formaterDateHeure } from "../lib/format";
import { STATUTS_DOCUMENT, libelleStatut, tonStatut } from "../lib/libelles";
import type { FiltresDocuments } from "../api/documents";
import type { Document, StatutDocument, TriDocuments, TypeDocument } from "../types/api";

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

/** Fermeture neutralisée (envoi en cours) : une référence stable, pour que la boîte de
 *  dialogue ne réinstalle pas ses écouteurs à chaque rendu. */
const IGNORER = () => {};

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
 * type et statut, filtres COMBINABLES, triable par en-tête de colonne.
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
    recherche: params.get("recherche") ?? "",
  };
  const [recherche, setRecherche] = useRechercheUrl(saisie.recherche, (valeur) =>
    liste.definirFiltre("recherche", valeur),
  );

  // Traduction vers les paramètres RÉELS de `GET /api/v1/documents`. L'interface
  // filtre par IDENTIFIANT d'étude (MET-13, cahier §5.1.1) : c'est ainsi que les membres
  // désignent une étude. Une saisie incomplète n'est pas envoyée — elle reviendrait en
  // 422 — et le champ la signale comme invalide : la liste n'est alors PAS filtrée par
  // étude, et l'écran ne doit pas le laisser croire.
  const numero = saisie.etude.trim();
  const etudeValide = estIdentifiantEtude(numero);
  const etudeInvalide = numero !== "" && !etudeValide;
  const filtres: FiltresDocuments = {
    etude_numero: etudeValide ? numero : undefined,
    type: saisie.type === "" ? undefined : saisie.type,
    statut: saisie.statut === "" ? undefined : saisie.statut,
    recherche: saisie.recherche === "" ? undefined : saisie.recherche,
    tri: liste.tri,
    sens: liste.sens,
    limit: liste.limit,
    offset: liste.offset,
  };

  const documents = useDocuments(filtres);
  useRecadrerPage(liste, documents.isPlaceholderData ? undefined : documents.data);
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

  const { preferences, basculer, reordonner } = useColonnes(
    "documents",
    TOUTES_CLES,
    VISIBLES_PAR_DEFAUT,
  );
  const colonnesActives = preferences.ordre
    .filter((cle) => preferences.visibles.includes(cle))
    .map((cle) => COLONNE_PAR_CLE.get(cle))
    .filter((colonne): colonne is Colonne => colonne !== undefined);

  // Seuls les filtres réellement envoyés comptent : un identifiant incomplet n'en est pas un.
  const filtresActifs =
    etudeValide || saisie.type !== "" || saisie.statut !== "" || saisie.recherche !== "";

  function reinitialiser() {
    setRecherche("");
    liste.reinitialiserFiltres();
  }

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
            {(filtresActifs || etudeInvalide) && (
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

      {statutChange && (
        <div
          role="status"
          className="mb-3 flex items-center justify-between gap-3 rounded-md border border-ok/30 bg-ok/5 px-4 py-2 text-sm text-ok"
        >
          <span>
            « {statutChange.nom_fichier} » est passé au statut « {libelleStatut(statutChange.statut)} ».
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

      <FormulaireImport
        ouvert={importOuvert}
        onFermer={() => setImportOuvert(false)}
        numeroEtudePrerempli={saisie.etude}
      />

      {/* Montée à chaque demande : l'état de la mutation (erreur d'une tentative
          précédente) ne survit pas d'un document à l'autre. */}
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
 * Une ligne de l'explorateur. Un clic dessus ouvre le fichier sur le Drive
 * partagé, dans un autre onglet ; le lien vient de `lien_drive`, jamais d'une
 * URL reconstruite — le champ est nullable au contrat, et un lien absent se dit
 * à côté du nom, la ligne n'étant alors pas cliquable.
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
  colonnes: Colonne[];
  onChangerStatut: (vers: StatutDocument) => void;
}) {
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
      <Td>
        <div className="flex flex-wrap justify-end gap-1">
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
      ouvert
      titre={`Passer au statut « ${libelleStatut(vers)} » ?`}
      description="Le changement est journalisé et ne peut pas être annulé depuis l'admin."
      // Pas de fermeture pendant l'envoi : le résultat doit s'afficher ici.
      onFermer={changement.isPending ? IGNORER : onFermer}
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
          <dd>{document.etude_numero ?? `#${document.etude_id}`}</dd>
          <dt className="text-muted">Statut</dt>
          <dd className="flex items-center gap-2">
            <Badge ton={tonStatut(document.statut)}>{libelleStatut(document.statut)}</Badge>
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
  // L'étude désignée est celle qui porte EXACTEMENT l'identifiant saisi, résolue pour
  // cette saisie-là : ni « la première étude » quand la saisie est incomplète, ni l'étude
  // de la saisie précédente pendant la frappe.
  const saisieNumero = numero.trim();
  const numeroValide = estIdentifiantEtude(saisieNumero);
  const recherche = useEtudeParNumero(saisieNumero);
  const etude = numeroValide && recherche.isSuccess ? recherche.data : null;
  const importation = useImporterDocument();

  const pret = fichier !== null && typeId !== "" && etude !== null;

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
