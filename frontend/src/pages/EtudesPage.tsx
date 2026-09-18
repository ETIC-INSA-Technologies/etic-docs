import { useState } from "react";
import type { MouseEvent, ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { EnTeteTriable } from "../components/EnTeteTriable";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input, Select } from "../components/Field";
import { Modal } from "../components/Modal";
import { OutilsListe } from "../components/OutilsListe";
import { PageHeader } from "../components/PageHeader";
import { Pagination } from "../components/Pagination";
import { SelecteurColonnes } from "../components/SelecteurColonnes";
import { Table, Td, Th, Tr } from "../components/Table";
import { useColonnes } from "../hooks/useColonnes";
import { useCreerEtude, useEtudes, useIntervenants } from "../hooks/useEtudes";
import { useParametresListe, useRecadrerPage } from "../hooks/useParametresListe";
import { useRechercheUrl } from "../hooks/useRechercheUrl";
import { estActivationLigne } from "../lib/ligne";
import { formaterDateHeure } from "../lib/format";
import { TYPES_CONTRAT, libelleTypeContrat } from "../lib/libelles";
import type { FiltresEtudes } from "../api/etudes";
import type { Etude, IntervenantConnu, TriEtudes, TypeContrat } from "../types/api";

/** Colonnes triables, telles que le contrat les accepte (`?tri=`). */
const CLES_TRI: readonly TriEtudes[] = [
  "numero",
  "type_contrat",
  "hubspot_deal_id",
  "created_at",
  "updated_at",
];

/** Une colonne facultative de la liste — l'identifiant, lui, est toujours là. */
interface Colonne {
  cle: string;
  libelle: string;
  tri?: TriEtudes;
  rendu: (etude: Etude) => ReactNode;
  classe?: string;
}

const COLONNES: Colonne[] = [
  {
    cle: "titre",
    libelle: "Titre",
    // Nom de la transaction sans son identifiant, repris à chaque resynchronisation.
    rendu: (etude) => etude.titre ?? <span className="text-muted">—</span>,
  },
  {
    cle: "type_contrat",
    libelle: "Type",
    tri: "type_contrat",
    rendu: (etude) => (
      <Badge ton={etude.type_contrat === "CE" ? "neutre" : "info"}>
        {libelleTypeContrat(etude.type_contrat)}
      </Badge>
    ),
  },
  {
    cle: "convention_cadre",
    libelle: "Convention cadre",
    // Dérivée de la ligne (4 premiers chiffres du BC) : rien à trier côté serveur.
    rendu: (etude) =>
      etude.convention_cadre_id ? (
        <Link to={`/etudes/${etude.convention_cadre_id}`}>{etude.numero.slice(0, 4)}</Link>
      ) : (
        <span className="text-muted">—</span>
      ),
  },
  {
    cle: "hubspot_deal_id",
    libelle: "Transaction HubSpot",
    tri: "hubspot_deal_id",
    rendu: (etude) => etude.hubspot_deal_id,
    classe: "font-mono text-xs text-muted",
  },
  {
    cle: "created_at",
    libelle: "Créée le",
    tri: "created_at",
    rendu: (etude) => formaterDateHeure(etude.created_at),
    classe: "whitespace-nowrap text-muted",
  },
  {
    cle: "updated_at",
    libelle: "Modifiée le",
    tri: "updated_at",
    rendu: (etude) => formaterDateHeure(etude.updated_at),
    classe: "whitespace-nowrap text-muted",
  },
];

const TOUTES_CLES = COLONNES.map((colonne) => colonne.cle);
const COLONNE_PAR_CLE = new Map(COLONNES.map((colonne) => [colonne.cle, colonne]));
const VISIBLES_PAR_DEFAUT = ["titre", "type_contrat", "hubspot_deal_id", "created_at"];

/** Une date de l'URL n'est envoyée que bien formée (`AAAA-MM-JJ`) : une valeur retouchée à
 *  la main reviendrait en 422, et le champ de date l'afficherait vide. */
const MOTIF_DATE = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/;

function dateUrl(valeur: string | null): string {
  return valeur !== null && MOTIF_DATE.test(valeur) ? valeur : "";
}

/** Paramètres d'URL des filtres sur le JSON d'étude — les noms du contrat. */
const CLES_PERIODES = ["signature_du", "signature_au", "fin_etude_du", "fin_etude_au"] as const;
type ClePeriode = (typeof CLES_PERIODES)[number];

function libelleIntervenant(intervenant: IntervenantConnu): string {
  return intervenant.nom ?? `Contact HubSpot ${intervenant.hubspot_contact_id}`;
}

/**
 * Études — une étude ↔ une transaction HubSpot (cahier §5.1, §5.1.1).
 *
 * Trois types de contrat : convention d'étude (CE), convention cadre (CC) et
 * bon de commande (BC). Le filtre de type est un menu déroulant à choix
 * unique ; le paramètre `type_contrat` reste répétable côté API, la page n'en
 * envoie qu'un.
 *
 * Un clic sur une ligne ouvre l'étude ; les liens internes (convention cadre)
 * gardent leur cible propre.
 */
export function EtudesPage() {
  const liste = useParametresListe(CLES_TRI, { tri: "numero", sens: "desc", limit: 25 });
  const { params } = liste;
  const [creationOuverte, setCreationOuverte] = useState(false);
  const naviguer = useNavigate();

  const saisie = {
    type: (params.get("type_contrat") ?? "") as TypeContrat | "",
    recherche: params.get("recherche") ?? "",
    intervenant: params.get("intervenant") ?? "",
    periodes: Object.fromEntries(
      CLES_PERIODES.map((cle) => [cle, dateUrl(params.get(cle))]),
    ) as Record<ClePeriode, string>,
  };
  const [recherche, setRecherche] = useRechercheUrl(saisie.recherche, (valeur) =>
    liste.definirFiltre("recherche", valeur),
  );

  // Dates et intervenant portent sur le JSON d'étude, et s'appuient sur ses index : dates
  // signées et de fin détenues par HubSpot, intervenant désigné par son identifiant de
  // contact — choisi par son nom dans la liste, jamais saisi.
  const filtres: FiltresEtudes = {
    recherche: saisie.recherche === "" ? undefined : saisie.recherche,
    type_contrat: saisie.type === "" ? undefined : [saisie.type],
    intervenant: saisie.intervenant === "" ? undefined : saisie.intervenant,
    signature_du: saisie.periodes.signature_du || undefined,
    signature_au: saisie.periodes.signature_au || undefined,
    fin_etude_du: saisie.periodes.fin_etude_du || undefined,
    fin_etude_au: saisie.periodes.fin_etude_au || undefined,
    tri: liste.tri,
    sens: liste.sens,
    limit: liste.limit,
    offset: liste.offset,
  };

  const etudes = useEtudes(filtres);
  useRecadrerPage(liste, etudes.isPlaceholderData ? undefined : etudes.data);
  const intervenants = useIntervenants();
  const optionsIntervenants = intervenants.data?.items ?? [];
  const nomsIndisponibles = (intervenants.data?.sources_indisponibles ?? []).length > 0;
  // Un intervenant de l'URL absent de la liste (lien ancien, liste pas encore chargée ou
  // indisponible) reste affiché : le menu ne doit pas dire « Tous » pendant qu'il filtre.
  const intervenantHorsListe =
    saisie.intervenant !== "" &&
    !optionsIntervenants.some((i) => i.hubspot_contact_id === saisie.intervenant);

  const { preferences, basculer, reordonner } = useColonnes(
    "etudes",
    TOUTES_CLES,
    VISIBLES_PAR_DEFAUT,
  );
  const colonnesActives = preferences.ordre
    .filter((cle) => preferences.visibles.includes(cle))
    .map((cle) => COLONNE_PAR_CLE.get(cle))
    .filter((colonne): colonne is Colonne => colonne !== undefined);

  function ouvrir(evenement: MouseEvent<HTMLTableRowElement>, etude: Etude) {
    if (!estActivationLigne(evenement)) return;
    naviguer(`/etudes/${etude.id}`);
  }

  const filtresActifs =
    saisie.recherche !== "" ||
    saisie.type !== "" ||
    saisie.intervenant !== "" ||
    CLES_PERIODES.some((cle) => saisie.periodes[cle] !== "");

  function reinitialiser() {
    setRecherche("");
    liste.reinitialiserFiltres();
  }

  return (
    <>
      <PageHeader
        titre="Études"
        description="Une étude ↔ une transaction HubSpot. Son identifiant est dérivé du nom et du type de contrat de la transaction — il n'est jamais saisi."
        actions={
          <Button variante="primaire" onClick={() => setCreationOuverte(true)}>
            Créer une étude
          </Button>
        }
      />

      <OutilsListe
        total={etudes.data?.total}
        offset={liste.offset}
        nombre={etudes.data?.items.length ?? 0}
        limit={liste.limit}
        onChangerLimit={liste.definirLimit}
        filtres={
          <>
            <div className="w-64">
              <Field libelle="Rechercher" invisible>
                {(id) => (
                  <Input
                    id={id}
                    type="search"
                    value={recherche}
                    placeholder="Rechercher une étude…"
                    autoComplete="off"
                    onChange={(e) => setRecherche(e.target.value)}
                  />
                )}
              </Field>
            </div>
            <div className="w-48">
              <Field libelle="Type de contrat" invisible>
                {(id) => (
                  <Select
                    id={id}
                    value={saisie.type}
                    onChange={(e) => liste.definirFiltre("type_contrat", e.target.value)}
                  >
                    <option value="">Tous les types</option>
                    {TYPES_CONTRAT.map((type) => (
                      <option key={type} value={type}>
                        {libelleTypeContrat(type)}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            </div>
            <div className="w-56">
              <Field libelle="Intervenant" invisible>
                {(id) => (
                  <Select
                    id={id}
                    value={saisie.intervenant}
                    title={
                      nomsIndisponibles
                        ? "HubSpot n'a pas répondu : les intervenants sont listés sans leur nom."
                        : undefined
                    }
                    onChange={(e) => liste.definirFiltre("intervenant", e.target.value)}
                  >
                    <option value="">Tous les intervenants</option>
                    {optionsIntervenants.map((intervenant) => (
                      <option
                        key={intervenant.hubspot_contact_id}
                        value={intervenant.hubspot_contact_id}
                      >
                        {libelleIntervenant(intervenant)} ({intervenant.nb_etudes})
                      </option>
                    ))}
                    {intervenantHorsListe && (
                      <option value={saisie.intervenant}>
                        {`Contact HubSpot ${saisie.intervenant}`}
                      </option>
                    )}
                  </Select>
                )}
              </Field>
            </div>
            <Periode
              libelle="Signée"
              du={saisie.periodes.signature_du}
              au={saisie.periodes.signature_au}
              onDu={(valeur) => liste.definirFiltre("signature_du", valeur)}
              onAu={(valeur) => liste.definirFiltre("signature_au", valeur)}
            />
            <Periode
              libelle="Fin d'étude"
              du={saisie.periodes.fin_etude_du}
              au={saisie.periodes.fin_etude_au}
              onDu={(valeur) => liste.definirFiltre("fin_etude_du", valeur)}
              onAu={(valeur) => liste.definirFiltre("fin_etude_au", valeur)}
            />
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
          chargement={etudes.isPending}
          erreur={etudes.error}
          vide={(etudes.data?.items.length ?? 0) === 0}
          onReessayer={() => void etudes.refetch()}
          titreVide={filtresActifs ? "Aucune étude pour ces filtres" : "Aucune étude enregistrée"}
          descriptionVide={
            filtresActifs
              ? "Les filtres de dates et d'intervenant ne retiennent que les études pour lesquelles ces informations sont connues."
              : "Une étude se crée depuis la carte HubSpot de sa transaction, ou ici à partir de l'identifiant de la transaction."
          }
          lignesSquelette={6}
        >
          <Table>
            <thead>
              <tr>
                <EnTeteTriable
                  libelle="Identifiant"
                  cle="numero"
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
              {(etudes.data?.items ?? []).map((etude) => (
                <Tr key={etude.id} onClick={(evenement) => ouvrir(evenement, etude)}>
                  <Td className="font-mono font-medium text-ink">{etude.numero}</Td>
                  {colonnesActives.map((colonne) => (
                    <Td key={colonne.cle} className={colonne.classe}>
                      {colonne.rendu(etude)}
                    </Td>
                  ))}
                </Tr>
              ))}
            </tbody>
          </Table>

          <Pagination
            total={etudes.data?.total ?? 0}
            limit={liste.limit}
            offset={liste.offset}
            onChangerOffset={liste.definirOffset}
          />
        </EtatRequete>
      </Card>

      <ModaleCreation ouvert={creationOuverte} onFermer={() => setCreationOuverte(false)} />
    </>
  );
}

/**
 * Période d'une date du JSON d'étude, bornes incluses. Une borne seule suffit (« signée
 * depuis le… »). Une période inversée est signalée : elle ne peut rien trouver.
 */
function Periode({
  libelle,
  du,
  au,
  onDu,
  onAu,
}: {
  libelle: string;
  du: string;
  au: string;
  onDu: (valeur: string) => void;
  onAu: (valeur: string) => void;
}) {
  const inversee = du !== "" && au !== "" && du > au;
  return (
    <fieldset className="flex items-center gap-1.5">
      <legend className="float-left mr-1 text-xs text-muted">{libelle}</legend>
      <div className="w-36">
        <Field libelle={`${libelle} du`} invisible>
          {(id) => (
            <Input
              id={id}
              type="date"
              value={du}
              max={au || undefined}
              aria-invalid={inversee || undefined}
              className={inversee ? "border-danger" : ""}
              onChange={(e) => onDu(e.target.value)}
            />
          )}
        </Field>
      </div>
      <span className="text-xs text-muted">au</span>
      <div className="w-36">
        <Field libelle={`${libelle} au`} invisible>
          {(id) => (
            <Input
              id={id}
              type="date"
              value={au}
              min={du || undefined}
              aria-invalid={inversee || undefined}
              className={inversee ? "border-danger" : ""}
              title={inversee ? "La fin de la période précède son début." : undefined}
              onChange={(e) => onAu(e.target.value)}
            />
          )}
        </Field>
      </div>
    </fieldset>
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
