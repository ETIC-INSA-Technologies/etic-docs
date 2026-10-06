import { useMemo, useState } from "react";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ChampRecherche } from "../components/ChampRecherche";
import { EnTetesColonnes } from "../components/Colonnes";
import { EnTeteTriable } from "../components/EnTeteTriable";
import { EtatRequete } from "../components/EtatRequete";
import { OutilsListe } from "../components/OutilsListe";
import { PageHeader } from "../components/PageHeader";
import { SelecteurColonnes } from "../components/SelecteurColonnes";
import { Table, Th } from "../components/Table";
import { BalisesType } from "../components/typesDocument/BalisesType";
import { CelluleParents } from "../components/typesDocument/CelluleParents";
import { CelluleTemplate } from "../components/typesDocument/CelluleTemplate";
import { LigneType } from "../components/typesDocument/LigneType";
import { ModaleType } from "../components/typesDocument/ModaleType";
import { ModaleSuppressionType } from "../components/typesDocument/ModaleSuppressionType";
import { useColonnes, type Colonne } from "../hooks/useColonnes";
import { useParametresListe } from "../hooks/useParametresListe";
import { useTypesDocument } from "../hooks/useTypesDocument";
import { formaterDateHeure } from "../lib/format";
import type { TypeDocument } from "../types/api";

/** Clés de tri, côté navigateur — chacune désigne une valeur comparable du type. */
const CLES_TRI = ["code", "libelle", "famille", "role_destinataire", "archive", "updated_at"] as const;
type TriTypes = (typeof CLES_TRI)[number];

const VALEUR_TRI: Record<TriTypes, (type: TypeDocument) => string | number> = {
  code: (type) => type.code,
  libelle: (type) => type.libelle.toLocaleLowerCase("fr-FR"),
  famille: (type) => type.famille_libelle,
  role_destinataire: (type) => type.role_destinataire_libelle,
  archive: (type) => (type.archive ? 1 : 0),
  updated_at: (type) => type.updated_at,
};

/** Colonnes facultatives — le code, lui, est toujours là. `codeParId` nomme les types
 *  qu'un avenant complète. */
const colonnes = (codeParId: ReadonlyMap<number, string>): Colonne<TypeDocument, TriTypes>[] => [
  { cle: "libelle", libelle: "Libellé", tri: "libelle", rendu: (type) => type.libelle },
  { cle: "famille", libelle: "Famille", tri: "famille", rendu: (type) => type.famille_libelle },
  {
    cle: "role_destinataire",
    libelle: "Rôle destinataire",
    tri: "role_destinataire",
    // §5.2 : rôle MÉTIER. Le nom interne HubSpot n'apparaît jamais côté front.
    rendu: (type) => type.role_destinataire_libelle,
  },
  {
    cle: "template",
    libelle: "Template Drive",
    // Le NOM du fichier, pas son identifiant : c'est sous ce nom que les membres le
    // connaissent dans le Drive. Le composant lit la même liste que le formulaire.
    rendu: (type) => <CelluleTemplate type={type} />,
  },
  {
    cle: "avenant_de",
    libelle: "Avenant de",
    rendu: (type) => (
      <CelluleParents
        codes={(type.types_parents_ids ?? []).map((id) => codeParId.get(id) ?? `#${id}`)}
      />
    ),
  },
  {
    cle: "etat",
    libelle: "État",
    tri: "archive",
    rendu: (type) =>
      type.archive ? <Badge ton="neutre">Archivé</Badge> : <Badge ton="ok">Actif</Badge>,
  },
  {
    cle: "updated_at",
    libelle: "Modifié le",
    tri: "updated_at",
    rendu: (type) => formaterDateHeure(type.updated_at),
    classe: "whitespace-nowrap text-muted",
  },
];

const VISIBLES_PAR_DEFAUT = [
  "libelle",
  "famille",
  "role_destinataire",
  "template",
  "avenant_de",
  "etat",
];

function correspond(type: TypeDocument, recherche: string): boolean {
  const aiguille = recherche.trim().toLocaleLowerCase("fr-FR");
  if (aiguille === "") return true;
  return [type.code, type.libelle, type.famille_libelle, type.role_destinataire_libelle]
    .join(" ")
    .toLocaleLowerCase("fr-FR")
    .includes(aiguille);
}

/**
 * ADM-03 — Référentiel des types de documents : propriétés du type, template
 * Drive associé, balises avec leur source et leur format.
 *
 * Deux listes déroulantes, le même geste : le serveur propose, l'écran choisit. Les
 * sources de balises viennent du code du serveur ; les templates viennent du DRIVE, qui
 * fait autorité sur son dossier « Templates ». Aucun identifiant Drive ne se saisit plus
 * à la main — c'est précisément ce qu'ADM-03 supprime : un identifiant libre n'est refusé
 * qu'à l'enregistrement, ou pire, découvert invalide à la première génération.
 *
 * Deux règles structurent l'écran :
 *   • un type s'ARCHIVE (`archive: true`) ou se supprime ; le serveur refuse la
 *     suppression d'un type que des documents utilisent encore ;
 *   • le rôle destinataire est un rôle MÉTIER (§5.2). Les noms internes HubSpot
 *     (`signataire`, `signataire_decideur`) n'apparaissent jamais côté front —
 *     la traduction est le monopole du backend (MET-03).
 *
 * Le référentiel n'est pas paginé (une dizaine de types) : tri et recherche se
 * font côté navigateur, sur la liste complète.
 */
export function TypesDocumentPage() {
  // Référentiel entier, archivés compris : la page affiche l'état de chacun,
  // sans quoi un archivage serait irréversible depuis l'interface.
  const types = useTypesDocument();
  const liste = useParametresListe(CLES_TRI, { tri: "code", sens: "asc" });
  const rechercheUrl = liste.params.get("recherche") ?? "";
  const [typeSelectionne, setTypeSelectionne] = useState<number | null>(null);
  const [creationOuverte, setCreationOuverte] = useState(false);
  const [typeEnEdition, setTypeEnEdition] = useState<TypeDocument | null>(null);
  const [typeASupprimer, setTypeASupprimer] = useState<TypeDocument | null>(null);

  const toutesColonnes = useMemo(
    () => colonnes(new Map((types.data ?? []).map((type) => [type.id, type.code]))),
    [types.data],
  );
  const { colonnesActives, selecteur } = useColonnes(
    "types-document",
    toutesColonnes,
    VISIBLES_PAR_DEFAUT,
  );

  // La famille du type commande les sources proposables à ses balises (GEN-07) : le
  // panneau reçoit donc le TYPE, et pas seulement son identifiant.
  const typeOuvert = (types.data ?? []).find((type) => type.id === typeSelectionne);

  const valeur = VALEUR_TRI[liste.tri];
  const sens = liste.sens === "asc" ? 1 : -1;
  const lignes = (types.data ?? [])
    .filter((type) => correspond(type, rechercheUrl))
    .sort((a, b) => {
      const va = valeur(a);
      const vb = valeur(b);
      const ordre =
        typeof va === "number" && typeof vb === "number"
          ? va - vb
          : String(va).localeCompare(String(vb), "fr-FR");
      // Départage par code, pour un ordre stable à valeurs égales.
      return sens * ordre || a.code.localeCompare(b.code, "fr-FR");
    });

  return (
    <>
      <PageHeader
        titre="Types de documents"
        description="Référentiel configurable : code, libellé, famille, rôle destinataire par défaut, template Drive et balises de génération. Un clic sur une ligne ouvre le type en modification."
        actions={
          <Button variante="primaire" onClick={() => setCreationOuverte(true)}>
            Nouveau type
          </Button>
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
            filtresActifs={rechercheUrl !== ""}
          />
        }
      >
        <SelecteurColonnes {...selecteur} />
      </OutilsListe>

      <Card>
        <EtatRequete
          chargement={types.isPending}
          erreur={types.error}
          vide={lignes.length === 0}
          onReessayer={() => void types.refetch()}
          titreVide={rechercheUrl !== "" ? "Aucun type pour cette recherche" : "Référentiel vide"}
          descriptionVide={
            rechercheUrl !== ""
              ? "Aucun code, libellé, famille ou rôle ne contient ce texte."
              : "Aucun type de document n'est enregistré."
          }
          lignesSquelette={6}
        >
          <Table>
            <thead>
              <tr>
                <EnTeteTriable libelle="Code" cle="code" etat={liste} onTrier={liste.trierPar} />
                <EnTetesColonnes colonnes={colonnesActives} etat={liste} onTrier={liste.trierPar} />
                <Th />
              </tr>
            </thead>
            <tbody>
              {lignes.map((type) => (
                <LigneType
                  key={type.id}
                  type={type}
                  colonnes={colonnesActives}
                  balisesOuvertes={typeSelectionne === type.id}
                  onBasculerBalises={() =>
                    setTypeSelectionne((actuel) => (actuel === type.id ? null : type.id))
                  }
                  onEditer={() => setTypeEnEdition(type)}
                  onSupprimer={() => setTypeASupprimer(type)}
                />
              ))}
            </tbody>
          </Table>
        </EtatRequete>
      </Card>

      {/* Remontées à chaque changement de type ou ouverture : la saisie et l'état de la
          mutation ne survivent pas d'un type, ni d'une ouverture, à l'autre. */}
      {typeOuvert && (
        <div className="mt-4">
          <BalisesType key={typeOuvert.id} type={typeOuvert} />
        </div>
      )}

      {creationOuverte && <ModaleType type={null} onFermer={() => setCreationOuverte(false)} />}
      {typeEnEdition && (
        <ModaleType
          key={typeEnEdition.id}
          type={typeEnEdition}
          onFermer={() => setTypeEnEdition(null)}
        />
      )}
      {typeASupprimer && (
        <ModaleSuppressionType
          key={typeASupprimer.id}
          type={typeASupprimer}
          onFermer={() => setTypeASupprimer(null)}
        />
      )}
    </>
  );
}
