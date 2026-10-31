import { useMemo, useState, type MouseEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ChampRecherche } from "../components/ChampRecherche";
import { CellulesColonnes, EnTetesColonnes } from "../components/Colonnes";
import { EnTeteTriable } from "../components/EnTeteTriable";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { MenuActions } from "../components/MenuActions";
import { OutilsListe } from "../components/OutilsListe";
import { PageHeader } from "../components/PageHeader";
import { SelecteurColonnes } from "../components/SelecteurColonnes";
import { Table, Td, Th, Tr } from "../components/Table";
import { BadgeReference } from "../components/typesDocument/BadgeReference";
import { CelluleTemplate } from "../components/typesDocument/CelluleTemplate";
import { LienDossierTemplates } from "../components/typesDocument/LienDossierTemplates";
import { ModaleCreationType } from "../components/typesDocument/ModaleCreationType";
import { ModaleSuppressionType } from "../components/typesDocument/ModaleSuppressionType";
import { useColonnes, type Colonne } from "../hooks/useColonnes";
import { useParametresListe } from "../hooks/useParametresListe";
import { useModifierTypeDocument, useTypesDocument } from "../hooks/useTypesDocument";
import { formaterDateHeure } from "../lib/format";
import { estActivationLigne } from "../lib/ligne";
import { correspondance } from "../lib/recherche";
import { actionsType, roleAvenants } from "../lib/typesDocument";
import type { TypeDocument } from "../types/api";

/** Clés de tri, côté navigateur — chacune désigne une valeur comparable du type. */
const CLES_TRI = ["code", "libelle", "famille", "role_destinataire", "balises", "updated_at"] as const;
type TriTypes = (typeof CLES_TRI)[number];

const VALEUR_TRI: Record<TriTypes, (type: TypeDocument) => string | number> = {
  code: (type) => type.code,
  libelle: (type) => type.libelle.toLocaleLowerCase("fr-FR"),
  famille: (type) => type.famille_libelle,
  role_destinataire: (type) => type.role_destinataire_libelle,
  balises: (type) => type.balises_ids.length,
  updated_at: (type) => type.updated_at,
};

/** Place d'un type parmi les avenants, en clair : « Reçoit », « Avenant de CE, CC », rien. */
function CelluleAvenants({
  type,
  codeParId,
}: {
  type: TypeDocument;
  codeParId: ReadonlyMap<number, string>;
}) {
  const role = roleAvenants(type);
  if (role === "recoit") return <span>Reçoit</span>;
  if (role === "aucun") return <span className="text-muted">—</span>;
  return (
    <span>
      Avenant de{" "}
      <span className="font-mono text-xs">
        {type.types_parents_ids.map((id) => codeParId.get(id) ?? "?").join(", ")}
      </span>
    </span>
  );
}

/** Colonnes facultatives — le code, lui, est toujours là. */
const colonnes = (codeParId: ReadonlyMap<number, string>): Colonne<TypeDocument, TriTypes>[] => [
  {
    cle: "libelle",
    libelle: "Libellé",
    tri: "libelle",
    rendu: (type) => (
      <span className="flex items-center gap-2">
        <span className={type.archive ? "text-muted" : undefined}>{type.libelle}</span>
        <BadgeReference type={type} />
        {type.archive && <Badge>Archivé</Badge>}
      </span>
    ),
  },
  { cle: "template", libelle: "Template", rendu: (type) => <CelluleTemplate type={type} /> },
  {
    cle: "balises",
    libelle: "Balises",
    tri: "balises",
    rendu: (type) =>
      type.balises_ids.length > 0 ? (
        type.balises_ids.length
      ) : (
        <span className="text-muted">—</span>
      ),
    classe: "tabular-nums",
  },
  {
    cle: "avenants",
    libelle: "Avenants",
    rendu: (type) => <CelluleAvenants type={type} codeParId={codeParId} />,
  },
  { cle: "famille", libelle: "Famille", tri: "famille", rendu: (type) => type.famille_libelle },
  {
    cle: "role_destinataire",
    libelle: "Destinataire",
    tri: "role_destinataire",
    // Rôle MÉTIER : le nom interne HubSpot n'apparaît jamais côté front.
    rendu: (type) => type.role_destinataire_libelle,
  },
  {
    cle: "updated_at",
    libelle: "Modifié le",
    tri: "updated_at",
    rendu: (type) => formaterDateHeure(type.updated_at),
    classe: "whitespace-nowrap text-muted",
  },
];

/** Par défaut, le minimum : ce qu'on cherche d'un coup d'œil — un template, des balises. */
const VISIBLES_PAR_DEFAUT = ["libelle", "template", "balises"];

/**
 * Référentiel des types de documents : une liste à parcourir et à chercher. Un clic sur une
 * ligne ouvre la page du type, où tout se règle — informations, avenants, balises. Les actions
 * secondaires (archiver, supprimer) sont regroupées dans un menu par ligne.
 *
 * Le référentiel n'est pas paginé (quelques dizaines de types) : tri et recherche se font côté
 * navigateur. Archivés compris : un archivage doit rester réversible depuis l'interface.
 */
export function TypesDocumentPage() {
  const naviguer = useNavigate();
  const types = useTypesDocument();
  const archivage = useModifierTypeDocument();
  const liste = useParametresListe(CLES_TRI, { tri: "code", sens: "asc" });
  const recherche = liste.params.get("recherche") ?? "";
  const [creationOuverte, setCreationOuverte] = useState(false);
  const [aSupprimer, setASupprimer] = useState<TypeDocument | null>(null);

  const toutesColonnes = useMemo(
    () => colonnes(new Map((types.data ?? []).map((type) => [type.id, type.code]))),
    [types.data],
  );
  const { colonnesActives, selecteur } = useColonnes(
    "types-document-2",
    toutesColonnes,
    VISIBLES_PAR_DEFAUT,
  );

  const valeur = VALEUR_TRI[liste.tri];
  const sens = liste.sens === "asc" ? 1 : -1;
  const correspond = correspondance(recherche);
  const lignes = (types.data ?? [])
    .filter((type) =>
      correspond(type.code, type.code_affiche, type.libelle, type.famille_libelle),
    )
    .sort((a, b) => {
      const va = valeur(a);
      const vb = valeur(b);
      const ordre =
        typeof va === "number" && typeof vb === "number"
          ? va - vb
          : String(va).localeCompare(String(vb), "fr-FR");
      return sens * ordre || a.code.localeCompare(b.code, "fr-FR");
    });

  function ouvrir(type: TypeDocument, evenement: MouseEvent<HTMLTableRowElement>) {
    if (estActivationLigne(evenement)) naviguer(`/types-document/${type.id}`);
  }

  return (
    <>
      <PageHeader
        titre="Types de documents"
        actions={
          <>
            <LienDossierTemplates className="h-10 px-2 text-sm font-medium" />
            <Button variante="primaire" onClick={() => setCreationOuverte(true)}>
              Nouveau type
            </Button>
          </>
        }
      />

      <OutilsListe
        total={types.data ? lignes.length : undefined}
        nombre={lignes.length}
        sansPagination
        filtres={
          <ChampRecherche
            liste={liste}
            placeholder="Rechercher un type…"
            filtresActifs={recherche !== ""}
          />
        }
      >
        <SelecteurColonnes {...selecteur} />
      </OutilsListe>

      {archivage.error && (
        <div className="mb-3">
          <ErrorState erreur={archivage.error} compact />
        </div>
      )}

      <Card>
        <EtatRequete
          chargement={types.isPending}
          erreur={types.error}
          vide={lignes.length === 0}
          onReessayer={() => void types.refetch()}
          titreVide={recherche !== "" ? "Aucun type pour cette recherche" : "Aucun type"}
          descriptionVide={
            recherche !== ""
              ? "Aucun code, libellé ou famille ne contient ce texte."
              : "Créez le premier type de document."
          }
          lignesSquelette={6}
        >
          <Table>
            <thead>
              <tr>
                <EnTeteTriable libelle="Code" cle="code" etat={liste} onTrier={liste.trierPar} />
                <EnTetesColonnes colonnes={colonnesActives} etat={liste} onTrier={liste.trierPar} />
                <Th className="w-12">
                  <span className="sr-only">Actions</span>
                </Th>
              </tr>
            </thead>
            <tbody>
              {lignes.map((type) => (
                <Tr key={type.id} onClick={(evenement) => ouvrir(type, evenement)}>
                  <Td className="font-mono font-medium text-ink">{type.code_affiche}</Td>
                  <CellulesColonnes colonnes={colonnesActives} ligne={type} />
                  <Td className="text-right">
                    <MenuActions
                      libelle={`Actions sur le type ${type.code_affiche}`}
                      actions={[
                        {
                          libelle: "Ouvrir",
                          onChoisir: () => naviguer(`/types-document/${type.id}`),
                        },
                        ...actionsType(type, {
                          archivageEnCours: archivage.isPending,
                          basculerArchive: () =>
                            archivage.mutate({ id: type.id, corps: { archive: !type.archive } }),
                          supprimer: () => setASupprimer(type),
                        }),
                      ]}
                    />
                  </Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        </EtatRequete>
      </Card>

      {creationOuverte && <ModaleCreationType onFermer={() => setCreationOuverte(false)} />}
      {aSupprimer && (
        <ModaleSuppressionType
          key={aSupprimer.id}
          type={aSupprimer}
          onFermer={() => setASupprimer(null)}
        />
      )}
    </>
  );
}
