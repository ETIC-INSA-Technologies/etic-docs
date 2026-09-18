import { Fragment } from "react";
import type { ReactNode } from "react";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { EnTeteTriable } from "../components/EnTeteTriable";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input } from "../components/Field";
import { IconeChevron } from "../components/Icones";
import { OutilsListe } from "../components/OutilsListe";
import { PageHeader } from "../components/PageHeader";
import { Pagination } from "../components/Pagination";
import { SelecteurColonnes } from "../components/SelecteurColonnes";
import { Table, Td, Th, Tr, TrDetail } from "../components/Table";
import { useAudit } from "../hooks/useAudit";
import { useColonnes } from "../hooks/useColonnes";
import { useLigneDepliee } from "../hooks/useLigneDepliee";
import { useParametresListe } from "../hooks/useParametresListe";
import { useRechercheUrl } from "../hooks/useRechercheUrl";
import { formaterDateHeure } from "../lib/format";
import { libelleAction } from "../lib/libelles";
import type { FiltresAudit } from "../api/audit";
import type { EvenementAudit, TriAudit } from "../types/api";

/** Colonnes triables, telles que le contrat les accepte (`?tri=`). */
const CLES_TRI: readonly TriAudit[] = ["horodatage", "acteur_id", "action", "cible_type", "cible_id"];

/** Les champs de filtre exposés par le contrat, dans l'ordre d'affichage. */
const CHAMPS_FILTRE = [
  "action",
  "cible_type",
  "cible_id",
  "acteur_id",
  "correlation_id",
] as const satisfies readonly (keyof FiltresAudit)[];
type ChampFiltre = (typeof CHAMPS_FILTRE)[number];

/** Étiquette (assistance), texte d'invite et largeur de chaque filtre. Le `title` du champ
 *  reprend l'étiquette complète, avec un exemple pour les codes. */
const LIBELLES_FILTRE: Record<ChampFiltre, { libelle: string; indice: string; largeur: string }> = {
  action: { libelle: "Action", indice: "Action", largeur: "w-40" },
  cible_type: { libelle: "Type de cible", indice: "Type de cible", largeur: "w-36" },
  cible_id: { libelle: "Identifiant de cible", indice: "Id. de cible", largeur: "w-32" },
  acteur_id: { libelle: "Acteur", indice: "Acteur", largeur: "w-36" },
  correlation_id: { libelle: "Corrélation", indice: "Corrélation", largeur: "w-36" },
};

/** Une colonne facultative — l'horodatage, lui, est toujours là et porte le chevron. */
interface Colonne {
  cle: string;
  libelle: string;
  tri?: TriAudit;
  rendu: (evenement: EvenementAudit) => ReactNode;
  classe?: string;
}

const COLONNES: Colonne[] = [
  {
    cle: "acteur",
    libelle: "Acteur",
    tri: "acteur_id",
    rendu: (evenement) => (
      <>
        <Badge ton={evenement.acteur_type === "systeme" ? "neutre" : "info"}>
          {evenement.acteur_type}
        </Badge>{" "}
        <span className="font-mono text-xs">{evenement.acteur_id ?? "—"}</span>
      </>
    ),
    classe: "whitespace-nowrap",
  },
  {
    cle: "action",
    libelle: "Action",
    tri: "action",
    rendu: (evenement) => (
      <>
        <span className="font-medium text-ink">{libelleAction(evenement.action)}</span>
        <span className="ml-2 font-mono text-xs text-muted">{evenement.action}</span>
      </>
    ),
  },
  {
    cle: "cible",
    libelle: "Cible",
    tri: "cible_type",
    rendu: (evenement) => `${evenement.cible_type}#${evenement.cible_id}`,
    classe: "font-mono text-xs",
  },
  {
    cle: "correlation",
    libelle: "Corrélation",
    rendu: (evenement) => evenement.correlation_id ?? "—",
    classe: "font-mono text-xs text-muted",
  },
];

const TOUTES_CLES = COLONNES.map((colonne) => colonne.cle);
const COLONNE_PAR_CLE = new Map(COLONNES.map((colonne) => [colonne.cle, colonne]));
// La corrélation est reprise dans le détail de la ligne : à la demande en colonne.
const VISIBLES_PAR_DEFAUT = ["acteur", "action", "cible"];

/**
 * NFR-04 — Journal d'audit, CONSULTATION `manage`, LECTURE SEULE.
 *
 * Il n'y a ici aucune action d'écriture, et c'est structurel : l'API n'expose
 * aucun endpoint de modification et le rôle PostgreSQL de l'application n'a que
 * INSERT/SELECT sur `evenements_audit` (DATABASE.md §9). Ne pas ajouter de
 * bouton « supprimer » ou « éditer » — il ne pourrait pas fonctionner, et ne
 * devrait pas.
 *
 * Lignes compactes : un clic déplie le détail de l'événement sous sa ligne, une
 * seule à la fois, sans bouton « Détails » ni boîte de dialogue.
 */
export function AuditPage() {
  const liste = useParametresListe(CLES_TRI, { tri: "horodatage", sens: "desc", limit: 50 });
  const { params } = liste;
  const { depliee, basculerLigne } = useLigneDepliee<number>();

  // Les cinq filtres du contrat (`GET /api/v1/audit`), tous combinables. Ils
  // sont dérivés de l'OpenAPI (`FiltresAudit`) : un filtre inventé côté front
  // serait ignoré par le serveur sans le moindre signal.
  const valeursUrl = Object.fromEntries(
    CHAMPS_FILTRE.map((champ) => [champ, params.get(champ) ?? ""]),
  ) as Record<ChampFiltre, string>;

  const filtres: FiltresAudit = {
    ...valeursUrl,
    tri: liste.tri,
    sens: liste.sens,
    limit: liste.limit,
    offset: liste.offset,
  };
  const filtresActifs = CHAMPS_FILTRE.some((champ) => valeursUrl[champ] !== "");

  const evenements = useAudit(filtres);

  const { preferences, basculer, reordonner } = useColonnes("audit", TOUTES_CLES, VISIBLES_PAR_DEFAUT);
  const colonnesActives = preferences.ordre
    .filter((cle) => preferences.visibles.includes(cle))
    .map((cle) => COLONNE_PAR_CLE.get(cle))
    .filter((colonne): colonne is Colonne => colonne !== undefined);

  return (
    <>
      <PageHeader
        titre="Journal d'audit"
        description="Import de document, changement de statut, édition et resynchronisation du JSON, modification du référentiel, liage de compte. Journal append-only : consultable, jamais modifiable."
        actions={<Badge ton="neutre">Lecture seule</Badge>}
      />

      <OutilsListe
        total={evenements.data?.total}
        offset={liste.offset}
        nombre={evenements.data?.items.length ?? 0}
        limit={liste.limit}
        onChangerLimit={liste.definirLimit}
        filtres={
          <FiltresAuditInline
            valeurs={valeursUrl}
            onDefinir={liste.definirFiltre}
            onReinitialiser={filtresActifs ? liste.reinitialiserFiltres : undefined}
          />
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
          chargement={evenements.isPending}
          erreur={evenements.error}
          vide={(evenements.data?.items.length ?? 0) === 0}
          onReessayer={() => void evenements.refetch()}
          titreVide="Aucun événement"
          descriptionVide="Le journal se remplit dès la première action sensible (import, édition du JSON, liage de compte…)."
          lignesSquelette={8}
        >
          <Table dense>
            <thead>
              <tr>
                <EnTeteTriable
                  libelle="Horodatage"
                  cle="horodatage"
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
              {(evenements.data?.items ?? []).map((evenement) => {
                const ouverte = depliee === evenement.id;
                return (
                  <Fragment key={evenement.id}>
                    <Tr
                      depliee={ouverte}
                      onClick={(e) => basculerLigne(e, evenement.id)}
                      title={ouverte ? "Replier le détail" : "Déplier le détail"}
                    >
                      <Td className="whitespace-nowrap text-muted">
                        <span className="inline-flex items-center gap-2">
                          <IconeChevron
                            taille={14}
                            className={`shrink-0 transition-transform ${
                              ouverte ? "rotate-90 text-accent-fort" : "text-muted"
                            }`}
                          />
                          {formaterDateHeure(evenement.horodatage)}
                        </span>
                      </Td>
                      {colonnesActives.map((colonne) => (
                        <Td key={colonne.cle} className={colonne.classe}>
                          {colonne.rendu(evenement)}
                        </Td>
                      ))}
                    </Tr>
                    {ouverte && (
                      <TrDetail colonnes={1 + colonnesActives.length}>
                        <DetailEvenement evenement={evenement} />
                      </TrDetail>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </Table>

          <Pagination
            total={evenements.data?.total ?? 0}
            limit={liste.limit}
            offset={liste.offset}
            onChangerOffset={liste.definirOffset}
          />
        </EtatRequete>
      </Card>
    </>
  );
}

/**
 * Les cinq filtres, en ligne dans le bandeau. Chacun est recopié dans l'URL après
 * une pause de frappe (même mécanisme que la recherche des autres listes) : un
 * identifiant tapé en entier ne déclenche qu'une requête.
 */
function FiltresAuditInline({
  valeurs,
  onDefinir,
  onReinitialiser,
}: {
  valeurs: Record<ChampFiltre, string>;
  onDefinir: (champ: ChampFiltre, valeur: string) => void;
  onReinitialiser?: () => void;
}) {
  return (
    <>
      {CHAMPS_FILTRE.map((champ) => (
        <FiltreAudit key={champ} champ={champ} valeurUrl={valeurs[champ]} onDefinir={onDefinir} />
      ))}
      {onReinitialiser && (
        <Button variante="discret" taille="sm" onClick={onReinitialiser}>
          Réinitialiser
        </Button>
      )}
    </>
  );
}

function FiltreAudit({
  champ,
  valeurUrl,
  onDefinir,
}: {
  champ: ChampFiltre;
  valeurUrl: string;
  onDefinir: (champ: ChampFiltre, valeur: string) => void;
}) {
  const [saisie, setSaisie] = useRechercheUrl(valeurUrl, (valeur) => onDefinir(champ, valeur));
  const { libelle, indice, largeur } = LIBELLES_FILTRE[champ];
  return (
    <div className={largeur}>
      <Field libelle={libelle} invisible>
        {(id) => (
          <Input
            id={id}
            value={saisie}
            placeholder={indice}
            title={champ === "action" ? "Action exacte, ex. json.edition ou document.import" : libelle}
            spellCheck={false}
            autoComplete="off"
            onChange={(e) => setSaisie(e.target.value)}
          />
        )}
      </Field>
    </div>
  );
}

/** Panneau déplié sous une ligne : contexte enregistré avec l'action, valeurs
 *  sensibles déjà rédigées côté serveur. */
function DetailEvenement({ evenement }: { evenement: EvenementAudit }) {
  const aDesDetails = evenement.details !== null && evenement.details !== undefined;
  return (
    <div className="grid gap-3 text-sm lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] content-start gap-x-3 gap-y-1 text-xs">
        <dt className="text-muted">Événement</dt>
        <dd className="font-mono">{evenement.id}</dd>
        <dt className="text-muted">Acteur</dt>
        <dd className="font-mono">
          {evenement.acteur_type}
          {evenement.acteur_id ? ` · ${evenement.acteur_id}` : ""}
        </dd>
        <dt className="text-muted">Cible</dt>
        <dd className="font-mono">
          {evenement.cible_type}#{evenement.cible_id}
        </dd>
        <dt className="text-muted">Corrélation</dt>
        <dd className="font-mono">{evenement.correlation_id ?? "—"}</dd>
      </dl>
      <div className="min-w-0">
        <p className="mb-1 text-xs font-medium text-muted">Détails</p>
        {aDesDetails ? (
          <pre className="max-h-80 overflow-auto rounded-md border border-line bg-surface p-3 font-mono text-xs">
            {JSON.stringify(evenement.details, null, 2)}
          </pre>
        ) : (
          <p className="text-xs text-muted">Aucun détail enregistré avec cet événement.</p>
        )}
      </div>
    </div>
  );
}
