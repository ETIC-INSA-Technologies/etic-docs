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
import { useCreerEtude, useEtudes } from "../hooks/useEtudes";
import { useParametresListe } from "../hooks/useParametresListe";
import { useRechercheUrl } from "../hooks/useRechercheUrl";
import { estActivationLigne } from "../lib/ligne";
import { formaterDateHeure } from "../lib/format";
import { TYPES_CONTRAT, libelleTypeContrat } from "../lib/libelles";
import type { FiltresEtudes } from "../api/etudes";
import type { Etude, TriEtudes, TypeContrat } from "../types/api";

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
  };
  const [recherche, setRecherche] = useRechercheUrl(saisie.recherche, (valeur) =>
    liste.definirFiltre("recherche", valeur),
  );

  const filtres: FiltresEtudes = {
    recherche: saisie.recherche === "" ? undefined : saisie.recherche,
    type_contrat: saisie.type === "" ? undefined : [saisie.type],
    tri: liste.tri,
    sens: liste.sens,
    limit: liste.limit,
    offset: liste.offset,
  };

  const etudes = useEtudes(filtres);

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

  const filtresActifs = saisie.recherche !== "" || saisie.type !== "";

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
          descriptionVide="Une étude se crée depuis la carte HubSpot de sa transaction, ou ici à partir de l'identifiant de la transaction."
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
