import { useState } from "react";
import type { MouseEvent, ReactNode } from "react";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card, CardBody, CardHeader } from "../components/Card";
import { EnTeteTriable } from "../components/EnTeteTriable";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input, Select, Textarea } from "../components/Field";
import { Modal } from "../components/Modal";
import { OutilsListe } from "../components/OutilsListe";
import { PageHeader } from "../components/PageHeader";
import { SelecteurColonnes } from "../components/SelecteurColonnes";
import { Table, Td, Th, Tr } from "../components/Table";
import { useColonnes } from "../hooks/useColonnes";
import { useParametresListe } from "../hooks/useParametresListe";
import { useRechercheUrl } from "../hooks/useRechercheUrl";
import {
  useBalises,
  useCreerTypeDocument,
  useModifierTypeDocument,
  useRemplacerBalises,
  useTypesDocument,
} from "../hooks/useTypesDocument";
import {
  FAMILLES_DOCUMENT,
  ROLES_DESTINATAIRE,
  libelleFamille,
  libelleRole,
} from "../lib/libelles";
import { analyserBalises, memesBalises } from "../lib/balises";
import { estActivationLigne } from "../lib/ligne";
import { formaterDateHeure } from "../lib/format";
import type { FamilleDocument, RoleDestinataire, TypeDocument } from "../types/api";

/**
 * ADM-03 — Référentiel des types de documents : propriétés du type, template
 * Drive associé, balises.
 *
 * Deux règles structurent l'écran :
 *   • un type ne se supprime pas, il se DÉSACTIVE (`actif: false`). L'API
 *     n'expose aucune route de suppression et cette page n'en propose pas ;
 *   • le rôle destinataire est un rôle MÉTIER (§5.2). Les noms internes HubSpot
 *     (`signataire`, `signataire_decideur`) n'apparaissent jamais côté front —
 *     la traduction est le monopole du backend (MET-03).
 *
 * Le référentiel n'est pas paginé (une dizaine de types) : tri et recherche se
 * font côté navigateur, sur la liste complète.
 */
/** Formulaire de type, partagé par la création et la modification. */
interface SaisieType {
  code: string;
  libelle: string;
  famille: FamilleDocument;
  role_destinataire: RoleDestinataire;
  template_drive_file_id: string;
}

const SAISIE_VIDE: SaisieType = {
  code: "",
  libelle: "",
  famille: "contractuel",
  role_destinataire: "signataire",
  template_drive_file_id: "",
};

/** Clés de tri, côté navigateur — chacune désigne une valeur comparable du type. */
const CLES_TRI = ["code", "libelle", "famille", "role_destinataire", "actif", "updated_at"] as const;
type TriTypes = (typeof CLES_TRI)[number];

const VALEUR_TRI: Record<TriTypes, (type: TypeDocument) => string | number> = {
  code: (type) => type.code,
  libelle: (type) => type.libelle.toLocaleLowerCase("fr-FR"),
  famille: (type) => libelleFamille(type.famille),
  role_destinataire: (type) => libelleRole(type.role_destinataire),
  actif: (type) => (type.actif ? 0 : 1),
  updated_at: (type) => type.updated_at,
};

/** Une colonne facultative — le code, lui, est toujours là. */
interface Colonne {
  cle: string;
  libelle: string;
  tri?: TriTypes;
  rendu: (type: TypeDocument) => ReactNode;
  classe?: string;
}

const COLONNES: Colonne[] = [
  { cle: "libelle", libelle: "Libellé", tri: "libelle", rendu: (type) => type.libelle },
  { cle: "famille", libelle: "Famille", tri: "famille", rendu: (type) => libelleFamille(type.famille) },
  {
    cle: "role_destinataire",
    libelle: "Rôle destinataire",
    tri: "role_destinataire",
    // §5.2 : rôle MÉTIER. Le nom interne HubSpot n'apparaît jamais côté front.
    rendu: (type) => libelleRole(type.role_destinataire),
  },
  {
    cle: "template",
    libelle: "Template Drive",
    rendu: (type) => type.template_drive_file_id ?? "aucun",
    classe: "font-mono text-xs text-muted",
  },
  {
    cle: "etat",
    libelle: "État",
    tri: "actif",
    rendu: (type) =>
      type.actif ? <Badge ton="ok">Actif</Badge> : <Badge ton="neutre">Désactivé</Badge>,
  },
  {
    cle: "updated_at",
    libelle: "Modifié le",
    tri: "updated_at",
    rendu: (type) => formaterDateHeure(type.updated_at),
    classe: "whitespace-nowrap text-muted",
  },
];

const TOUTES_CLES = COLONNES.map((colonne) => colonne.cle);
const COLONNE_PAR_CLE = new Map(COLONNES.map((colonne) => [colonne.cle, colonne]));
const VISIBLES_PAR_DEFAUT = ["libelle", "famille", "role_destinataire", "template", "etat"];

function correspond(type: TypeDocument, recherche: string): boolean {
  const aiguille = recherche.trim().toLocaleLowerCase("fr-FR");
  if (aiguille === "") return true;
  return [type.code, type.libelle, libelleFamille(type.famille), libelleRole(type.role_destinataire)]
    .join(" ")
    .toLocaleLowerCase("fr-FR")
    .includes(aiguille);
}

export function TypesDocumentPage() {
  // Référentiel entier, actifs ET désactivés : la page affiche l'état de chacun,
  // sans quoi une désactivation serait irréversible depuis l'interface.
  const types = useTypesDocument();
  const liste = useParametresListe(CLES_TRI, { tri: "code", sens: "asc" });
  const rechercheUrl = liste.params.get("recherche") ?? "";
  const [recherche, setRecherche] = useRechercheUrl(rechercheUrl, (valeur) =>
    liste.definirFiltre("recherche", valeur),
  );
  const [typeSelectionne, setTypeSelectionne] = useState<number | null>(null);
  const [creationOuverte, setCreationOuverte] = useState(false);
  const [typeEnEdition, setTypeEnEdition] = useState<TypeDocument | null>(null);

  const { preferences, basculer, reordonner } = useColonnes(
    "types-document",
    TOUTES_CLES,
    VISIBLES_PAR_DEFAUT,
  );
  const colonnesActives = preferences.ordre
    .filter((cle) => preferences.visibles.includes(cle))
    .map((cle) => COLONNE_PAR_CLE.get(cle))
    .filter((colonne): colonne is Colonne => colonne !== undefined);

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
          <>
            <div className="w-60">
              <Field libelle="Rechercher" invisible>
                {(id) => (
                  <Input
                    id={id}
                    type="search"
                    value={recherche}
                    placeholder="Rechercher un type…"
                    autoComplete="off"
                    onChange={(e) => setRecherche(e.target.value)}
                  />
                )}
              </Field>
            </div>
            {rechercheUrl !== "" && (
              <Button
                variante="discret"
                taille="sm"
                onClick={() => {
                  setRecherche("");
                  liste.reinitialiserFiltres();
                }}
              >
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
          chargement={types.isPending}
          erreur={types.error}
          vide={lignes.length === 0}
          onReessayer={() => void types.refetch()}
          titreVide={rechercheUrl !== "" ? "Aucun type pour cette recherche" : "Référentiel vide"}
          descriptionVide={
            rechercheUrl !== ""
              ? "Aucun code, libellé, famille ou rôle ne contient ce texte."
              : "Aucun type de document n'est enregistré. Le référentiel en contient six par défaut : CE, CC, BC, FA, FI et FS."
          }
          lignesSquelette={6}
        >
          <Table>
            <thead>
              <tr>
                <EnTeteTriable libelle="Code" cle="code" etat={liste} onTrier={liste.trierPar} />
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
                />
              ))}
            </tbody>
          </Table>
        </EtatRequete>
      </Card>

      {typeSelectionne !== null && (
        <div className="mt-4">
          <Balises typeId={typeSelectionne} />
        </div>
      )}

      <ModaleType
        ouvert={creationOuverte}
        type={null}
        onFermer={() => setCreationOuverte(false)}
      />
      <ModaleType
        ouvert={typeEnEdition !== null}
        type={typeEnEdition}
        onFermer={() => setTypeEnEdition(null)}
      />
    </>
  );
}

function LigneType({
  type,
  colonnes,
  balisesOuvertes,
  onBasculerBalises,
  onEditer,
}: {
  type: TypeDocument;
  colonnes: Colonne[];
  balisesOuvertes: boolean;
  onBasculerBalises: () => void;
  onEditer: () => void;
}) {
  const modification = useModifierTypeDocument();

  function editer(evenement: MouseEvent<HTMLTableRowElement>) {
    if (!estActivationLigne(evenement)) return;
    onEditer();
  }

  return (
    <Tr onClick={editer} title="Modifier le type">
      <Td className="font-mono font-medium text-ink">{type.code}</Td>
      {colonnes.map((colonne) => (
        <Td key={colonne.cle} className={colonne.classe}>
          {colonne.rendu(type)}
        </Td>
      ))}
      <Td>
        <div className="flex flex-wrap justify-end gap-1">
          <Button taille="sm" variante="discret" onClick={onBasculerBalises}>
            {balisesOuvertes ? "Masquer les balises" : "Balises"}
          </Button>
          {/* Désactivation LOGIQUE : les documents déjà classés continuent de
              désigner leur type. Aucune suppression n'existe au contrat. */}
          <Button
            taille="sm"
            variante="discret"
            disabled={modification.isPending}
            onClick={() => modification.mutate({ id: type.id, corps: { actif: !type.actif } })}
          >
            {type.actif ? "Désactiver" : "Réactiver"}
          </Button>
        </div>
        {modification.error && (
          <div className="mt-2">
            <ErrorState erreur={modification.error} compact />
          </div>
        )}
      </Td>
    </Tr>
  );
}

/**
 * Création et modification partagent le même formulaire : les champs sont les
 * mêmes, seul `code` est figé après création (le changer romprait la lecture des
 * documents déjà classés — il est d'ailleurs absent du schéma de modification).
 */
function ModaleType({
  ouvert,
  type,
  onFermer,
}: {
  ouvert: boolean;
  type: TypeDocument | null;
  onFermer: () => void;
}) {
  const creation = useCreerTypeDocument();
  const modification = useModifierTypeDocument();
  const mutation = type === null ? creation : modification;

  const [saisie, setSaisie] = useState<SaisieType>(SAISIE_VIDE);
  // Réinitialise la saisie à chaque ouverture : une modale rouverte ne doit pas
  // reproposer le contenu de la précédente.
  const [cleOuverture, setCleOuverture] = useState<string | null>(null);
  const cle = `${ouvert}-${type?.id ?? "nouveau"}`;
  if (ouvert && cleOuverture !== cle) {
    setCleOuverture(cle);
    setSaisie(
      type === null
        ? SAISIE_VIDE
        : {
            code: type.code,
            libelle: type.libelle,
            famille: type.famille,
            role_destinataire: type.role_destinataire,
            template_drive_file_id: type.template_drive_file_id ?? "",
          },
    );
    mutation.reset();
  }

  const complet = saisie.libelle.trim() !== "" && (type !== null || saisie.code.trim() !== "");

  function enregistrer() {
    // Le template est facultatif : une chaîne vide vaut « aucun template », donc
    // `null` au contrat — et non la chaîne vide, que le backend stockerait.
    const template = saisie.template_drive_file_id.trim() || null;
    if (type === null) {
      creation.mutate(
        {
          code: saisie.code.trim(),
          libelle: saisie.libelle.trim(),
          famille: saisie.famille,
          role_destinataire: saisie.role_destinataire,
          template_drive_file_id: template,
        },
        { onSuccess: onFermer },
      );
    } else {
      modification.mutate(
        {
          id: type.id,
          corps: {
            libelle: saisie.libelle.trim(),
            famille: saisie.famille,
            role_destinataire: saisie.role_destinataire,
            template_drive_file_id: template,
          },
        },
        { onSuccess: onFermer },
      );
    }
  }

  return (
    <Modal
      ouvert={ouvert}
      titre={type === null ? "Nouveau type de document" : `Modifier le type ${type.code}`}
      description="Le code identifie le type dans l'explorateur et la carte HubSpot ; il n'est plus modifiable après création."
      onFermer={onFermer}
      actions={
        <>
          <Button variante="secondaire" onClick={onFermer}>
            Annuler
          </Button>
          <Button
            variante="primaire"
            disabled={!complet || mutation.isPending}
            onClick={enregistrer}
          >
            {mutation.isPending ? "Enregistrement…" : "Enregistrer"}
          </Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field libelle="Code" indice="Court, en majuscules : CE, CC, BC, FA…">
          {(id) => (
            <Input
              id={id}
              value={saisie.code}
              maxLength={20}
              disabled={type !== null}
              onChange={(e) => setSaisie({ ...saisie, code: e.target.value })}
            />
          )}
        </Field>

        <Field libelle="Libellé affiché">
          {(id) => (
            <Input
              id={id}
              value={saisie.libelle}
              maxLength={200}
              onChange={(e) => setSaisie({ ...saisie, libelle: e.target.value })}
            />
          )}
        </Field>

        <Field libelle="Famille" indice="Détermine la section de la carte HubSpot.">
          {(id) => (
            <Select
              id={id}
              value={saisie.famille}
              onChange={(e) =>
                setSaisie({ ...saisie, famille: e.target.value as FamilleDocument })
              }
            >
              {FAMILLES_DOCUMENT.map((famille) => (
                <option key={famille} value={famille}>
                  {libelleFamille(famille)}
                </option>
              ))}
            </Select>
          )}
        </Field>

        <Field libelle="Rôle destinataire par défaut">
          {(id) => (
            <Select
              id={id}
              value={saisie.role_destinataire}
              onChange={(e) =>
                setSaisie({ ...saisie, role_destinataire: e.target.value as RoleDestinataire })
              }
            >
              {ROLES_DESTINATAIRE.map((role) => (
                <option key={role} value={role}>
                  {libelleRole(role)}
                </option>
              ))}
            </Select>
          )}
        </Field>

        <div className="sm:col-span-2">
          <Field
            libelle="Template Drive"
            indice="Identifiant du fichier de ETIC Docs/Templates. Laisser vide pour n'associer aucun template."
          >
            {(id) => (
              <Input
                id={id}
                value={saisie.template_drive_file_id}
                spellCheck={false}
                className="font-mono"
                onChange={(e) =>
                  setSaisie({ ...saisie, template_drive_file_id: e.target.value })
                }
              />
            )}
          </Field>
        </div>
      </div>

      {mutation.error && (
        <div className="mt-3">
          <ErrorState erreur={mutation.error} compact />
        </div>
      )}
    </Modal>
  );
}

/**
 * Balises d'un type : liste éditable et persistée (ADM-03).
 *
 * Le Lot 1 stocke la DÉFINITION des balises ; leur résolution en valeurs à la
 * génération relève du Lot 2 (§8.3). La saisie est volontairement textuelle —
 * une ligne « clé = description » — parce que l'édition porte sur une liste
 * courte, et que le contrat impose un remplacement intégral.
 */
function Balises({ typeId }: { typeId: number }) {
  const balises = useBalises(typeId);
  const remplacement = useRemplacerBalises(typeId);

  const texteInitial = (balises.data ?? [])
    .slice()
    .sort((a, b) => a.ordre - b.ordre)
    .map((balise) => (balise.description ? `${balise.cle} = ${balise.description}` : balise.cle))
    .join("\n");

  const [texte, setTexte] = useState<string | null>(null);
  const [cleType, setCleType] = useState(typeId);
  if (cleType !== typeId) {
    setCleType(typeId);
    setTexte(null);
    remplacement.reset();
  }

  const valeur = texte ?? texteInitial;
  // Comparaison des balises ANALYSÉES, pas du texte : `cle=desc` et
  // `cle = desc` sont la même balise, et « Enregistrer » ne doit pas rester
  // actif sur une liste que le serveur vient d'enregistrer.
  const modifie = !memesBalises(analyserBalises(valeur), balises.data ?? []);

  return (
    <Card>
      <CardHeader
        titre="Balises du type"
        description="Une balise par ligne, sous la forme « cle = description ». La description est facultative ; l'ordre des lignes est l'ordre d'affichage."
      />
      <CardBody>
        <EtatRequete
          chargement={balises.isPending}
          erreur={balises.error}
          // Jamais d'état vide : la zone de saisie doit s'afficher même sans
          // balise — c'est par elle qu'on ajoute la première.
          vide={false}
          onReessayer={() => void balises.refetch()}
          titreVide="Aucune balise définie"
          lignesSquelette={3}
        >
          <div className="space-y-3">
            <Textarea
              rows={6}
              value={valeur}
              spellCheck={false}
              aria-label="Balises du type"
              onChange={(e) => setTexte(e.target.value)}
            />
            <div className="flex items-center gap-2">
              <Button
                variante="primaire"
                taille="sm"
                disabled={!modifie || remplacement.isPending}
                onClick={() => remplacement.mutate(analyserBalises(valeur))}
              >
                {remplacement.isPending ? "Enregistrement…" : "Enregistrer les balises"}
              </Button>
              {modifie && (
                <Button variante="discret" taille="sm" onClick={() => setTexte(null)}>
                  Annuler
                </Button>
              )}
              {remplacement.isSuccess && !modifie && (
                <span className="text-xs text-ok">Balises enregistrées.</span>
              )}
            </div>
            {remplacement.error && <ErrorState erreur={remplacement.error} compact />}
          </div>
        </EtatRequete>
      </CardBody>
    </Card>
  );
}
