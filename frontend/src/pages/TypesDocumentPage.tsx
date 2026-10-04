import { useMemo, useState } from "react";
import type { MouseEvent } from "react";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card, CardBody, CardHeader } from "../components/Card";
import { ChampRecherche } from "../components/ChampRecherche";
import { CellulesColonnes, EnTetesColonnes } from "../components/Colonnes";
import { EnTeteTriable } from "../components/EnTeteTriable";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input, Select } from "../components/Field";
import { Modal } from "../components/Modal";
import { OutilsListe } from "../components/OutilsListe";
import { PageHeader } from "../components/PageHeader";
import { SelecteurColonnes } from "../components/SelecteurColonnes";
import { Table, Td, Th, Tr } from "../components/Table";
import { useColonnes, type Colonne } from "../hooks/useColonnes";
import { useParametresListe } from "../hooks/useParametresListe";
import {
  useBalises,
  useCreerTypeDocument,
  useModifierTypeDocument,
  useRemplacerBalises,
  useSourcesBalises,
  useTemplatesDrive,
  useTypesDocument,
} from "../hooks/useTypesDocument";
import {
  FAMILLES_DOCUMENT,
  ROLES_DESTINATAIRE,
  libelleFamille,
  libelleFormat,
  libelleRole,
} from "../lib/libelles";
import {
  clesAConfigurer,
  corpsBalises,
  formatApresChangementDeSource,
  formatsAdmis,
  grouperSources,
  memesBalises,
  saisieDepuisBalise,
  saisieVide,
  sourceDuCatalogue,
  sourcesProposables,
  type SaisieBalise,
} from "../lib/balises";
import type { Groupe } from "../lib/grouper";
import { estActivationLigne } from "../lib/ligne";
import { formaterDateHeure } from "../lib/format";
import { estTypeIntervenant, grouperTemplates, templateAssocie } from "../lib/typesDocument";
import type {
  FamilleDocument,
  FormatBalise,
  RoleDestinataire,
  SourceBalise,
  TypeDocument,
} from "../types/api";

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

/** Saisie de départ : vide pour une création, les valeurs du type pour une modification. */
function saisieInitiale(type: TypeDocument | null): SaisieType {
  if (type === null) {
    return {
      code: "",
      libelle: "",
      famille: "contractuel",
      role_destinataire: "signataire",
      template_drive_file_id: "",
    };
  }
  return {
    code: type.code,
    libelle: type.libelle,
    famille: type.famille,
    role_destinataire: type.role_destinataire,
    template_drive_file_id: type.template_drive_file_id ?? "",
  };
}

/** Clés de tri, côté navigateur — chacune désigne une valeur comparable du type. */
const CLES_TRI = ["code", "libelle", "famille", "role_destinataire", "actif", "updated_at"] as const;
type TriTypes = (typeof CLES_TRI)[number];

const VALEUR_TRI: Record<TriTypes, (type: TypeDocument) => string | number> = {
  code: (type) => type.code,
  libelle: (type) => type.libelle.toLocaleLowerCase("fr-FR"),
  famille: (type) => type.famille_libelle,
  role_destinataire: (type) => type.role_destinataire_libelle,
  actif: (type) => (type.actif ? 0 : 1),
  updated_at: (type) => type.updated_at,
};

/** Colonnes facultatives — le code, lui, est toujours là. */
const COLONNES: Colonne<TypeDocument, TriTypes>[] = [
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

const VISIBLES_PAR_DEFAUT = ["libelle", "famille", "role_destinataire", "template", "etat"];

function correspond(type: TypeDocument, recherche: string): boolean {
  const aiguille = recherche.trim().toLocaleLowerCase("fr-FR");
  if (aiguille === "") return true;
  return [type.code, type.libelle, type.famille_libelle, type.role_destinataire_libelle]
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
  const [typeSelectionne, setTypeSelectionne] = useState<number | null>(null);
  const [creationOuverte, setCreationOuverte] = useState(false);
  const [typeEnEdition, setTypeEnEdition] = useState<TypeDocument | null>(null);

  const { colonnesActives, selecteur } = useColonnes(
    "types-document",
    COLONNES,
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
              : "Aucun type de document n'est enregistré. Le référentiel en contient six par défaut : CE, CC, BC, FA, FI et FS."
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
          <Balises key={typeOuvert.id} type={typeOuvert} />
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
    </>
  );
}

/**
 * Template d'un type, dans la liste — trois états, jamais confondus (ADM-03) :
 *
 *   • aucun template associé : le type existe, mais rien ne s'en génère ;
 *   • template associé et toujours dans le Drive : son nom ;
 *   • template associé mais ABSENT de la liste du Drive : le fichier a été déplacé, mis à la
 *     corbeille ou supprimé. L'écran le signale au lieu de prétendre que rien n'est configuré,
 *     et n'efface rien : l'association reste en base jusqu'à ce qu'un membre en choisisse une
 *     autre.
 *
 * Tant que la liste du Drive n'est pas là — en cours de chargement, ou Google qui ne répond
 * pas —, l'écran dit seulement qu'un template est associé : sans la liste, il ne sait pas s'il
 * existe encore, et il ne l'invente pas.
 */
function CelluleTemplate({ type }: { type: TypeDocument }) {
  const templates = useTemplatesDrive();

  if (type.template_drive_file_id === null) return <span className="text-muted">aucun</span>;
  const associe = templateAssocie(type, templates.data);
  if (associe) return <span>{associe.nom}</span>;
  // La liste du Drive obtenue sans ce template dedans : le fichier a bien disparu. Tant
  // qu'elle n'est pas là, on ne sait rien — et rien ne serait plus faux que de crier à la
  // disparition.
  if (templates.data !== undefined) {
    return <Badge ton="warn">Introuvable dans le Drive</Badge>;
  }
  return <span className="text-muted">Template associé</span>;
}

function LigneType({
  type,
  colonnes,
  balisesOuvertes,
  onBasculerBalises,
  onEditer,
}: {
  type: TypeDocument;
  colonnes: Colonne<TypeDocument>[];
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
      <CellulesColonnes colonnes={colonnes} ligne={type} />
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
function ModaleType({ type, onFermer }: { type: TypeDocument | null; onFermer: () => void }) {
  const creation = useCreerTypeDocument();
  const modification = useModifierTypeDocument();
  const mutation = type === null ? creation : modification;

  const [saisie, setSaisie] = useState(() => saisieInitiale(type));

  const complet = saisie.libelle.trim() !== "" && (type !== null || saisie.code.trim() !== "");

  function enregistrer() {
    // Le template est facultatif : une chaîne vide vaut « aucun template », donc
    // `null` au contrat — et non la chaîne vide, que le backend stockerait.
    const template = saisie.template_drive_file_id || null;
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
            // Le template n'est envoyé que s'il CHANGE : un `PATCH` distingue « je ne parle
            // pas du template » de « je le détache » (`null`). C'est ce qui permet de
            // renommer un type quand le Drive ne répond pas — le serveur ne revérifie alors
            // rien — et ce qui garantit qu'un template disparu du Drive n'est jamais effacé
            // par une modification qui ne le visait pas.
            ...(template === type.template_drive_file_id
              ? {}
              : { template_drive_file_id: template }),
          },
        },
        { onSuccess: onFermer },
      );
    }
  }

  return (
    <Modal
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
          <ChampTemplate
            valeur={saisie.template_drive_file_id}
            onChanger={(valeur) => setSaisie({ ...saisie, template_drive_file_id: valeur })}
          />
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
 * Template Drive d'un type : CHOISI dans la liste des Google Docs et Google Slides de
 * « ETIC Docs/Templates » (ADM-03, §8.3), jamais saisi.
 *
 * Aucun champ de saisie libre, même en secours : un identifiant tapé à la main est exactement
 * ce que l'exigence supprime. Il ne se vérifie qu'à l'enregistrement, quand il n'est pas
 * découvert invalide bien plus tard, au refus d'une génération. Quand le Drive ne répond pas,
 * l'écran ne propose donc PAS de le taper : il le dit, garde l'association en place et laisse
 * le reste du formulaire s'enregistrer — un libellé se corrige sans Google.
 *
 * Un template associé qui n'est plus dans la liste (fichier déplacé, mis à la corbeille ou
 * supprimé) reste sélectionné et signalé comme introuvable. Le faire disparaître du menu
 * l'effacerait au premier enregistrement, en silence.
 */
function ChampTemplate({
  valeur,
  onChanger,
}: {
  valeur: string;
  onChanger: (valeur: string) => void;
}) {
  const templates = useTemplatesDrive();
  const liste = templates.data;
  const disparu = valeur !== "" && liste !== undefined && !liste.some((t) => t.drive_file_id === valeur);

  // Drive injoignable : l'écran reste utilisable, sans choix de template et sans saisie.
  if (templates.error) {
    return (
      <div className="rounded-md border border-line px-3 py-3">
        <p className="text-xs font-medium text-muted">Template Drive</p>
        <p className="mt-1 text-sm text-ink">
          {valeur === ""
            ? "La liste des templates est indisponible : enregistrez le type sans template, puis associez-en un quand le Drive répondra."
            : "La liste des templates est indisponible : le template déjà associé est conservé, et le reste du formulaire s'enregistre normalement."}
        </p>
        <div className="mt-2">
          <ErrorState
            erreur={templates.error}
            compact
            onReessayer={() => void templates.refetch()}
          />
        </div>
      </div>
    );
  }

  const indice = disparu
    ? "Le template associé n'est plus dans le dossier Templates du Drive : choisissez-en un autre, sinon aucun document de ce type ne pourra être généré."
    : liste?.length === 0
      ? "Aucun template n'a encore été déposé dans le dossier Templates du Drive ETIC Docs."
      : "Google Docs ou Google Slides déposé dans le dossier Templates du Drive ETIC Docs. Sans template, aucun document de ce type ne se génère.";

  return (
    <Field libelle="Template Drive" indice={indice}>
      {(id) => (
        <Select
          id={id}
          value={valeur}
          disabled={templates.isPending}
          aria-invalid={disparu || undefined}
          onChange={(e) => onChanger(e.target.value)}
        >
          <option value="">Aucun template</option>
          {grouperTemplates(liste ?? []).map((groupe) => (
            <optgroup key={groupe.cle} label={groupe.libelle}>
              {groupe.elements.map((template) => (
                <option key={template.drive_file_id} value={template.drive_file_id}>
                  {template.nom}
                </option>
              ))}
            </optgroup>
          ))}
          {/* Le template associé garde son option tant que la liste n'est pas là : sans
              elle, afficher « Aucun template » serait un mensonge le temps d'un appel. */}
          {templates.isPending && valeur !== "" && (
            <option value={valeur}>Template associé…</option>
          )}
          {disparu && <option value={valeur}>{valeur} (template introuvable)</option>}
        </Select>
      )}
    </Field>
  );
}

/**
 * Balises d'un type : liste éditable et persistée, chacune avec sa SOURCE et son FORMAT
 * (ADM-03, GEN-02).
 *
 * La source n'est pas un chemin libre : c'est une entrée du catalogue servi par l'API, avec
 * son libellé lisible et les formats qu'elle admet. D'où une liste déroulante et non un
 * champ texte — une source hors catalogue est refusée à l'enregistrement, et la laisser
 * saisir ne ferait que reporter le refus. Le catalogue est nécessaire pour éditer : l'écran
 * attend donc qu'il soit là plutôt que de proposer un choix incomplet.
 *
 * Une balise SANS source est « à configurer » : le serveur l'accepte — c'est l'état de
 * toutes celles créées avant que les sources existent — mais aucun document de ce type ne se
 * génère tant qu'il en reste une. L'écran le dit en tête plutôt que de le laisser découvrir
 * à la première génération refusée.
 *
 * L'enregistrement est un remplacement INTÉGRAL de la liste : c'est le contrat, et il évite
 * les états intermédiaires incohérents entre deux appels.
 */
function Balises({ type }: { type: TypeDocument }) {
  const balises = useBalises(type.id);
  const catalogue = useSourcesBalises();
  const remplacement = useRemplacerBalises(type.id);

  // GEN-07 — les données de l'intervenant n'existent que sur un document intervenant :
  // ailleurs, elles ne seraient jamais remplies.
  const documentIntervenant = estTypeIntervenant(type);
  // Le catalogue compte près de cent entrées et ne bouge pas d'une frappe à l'autre : filtrer
  // et regrouper à chaque caractère saisi reconstruirait toutes les options de toutes les
  // lignes. Le regroupement est celui de la PAGE, passé aux lignes — pas un par ligne.
  const proposables = useMemo(
    () => sourcesProposables(catalogue.data, { documentIntervenant }),
    [catalogue.data, documentIntervenant],
  );
  const groupes = useMemo(() => grouperSources(proposables), [proposables]);

  const lignesServeur = useMemo(
    () =>
      (balises.data ?? [])
        .slice()
        .sort((a, b) => a.ordre - b.ordre)
        .map((balise) => saisieDepuisBalise(balise, catalogue.data)),
    [balises.data, catalogue.data],
  );

  // `null` tant que rien n'est saisi : l'écran montre alors la version du serveur et suit
  // d'elle-même un enregistrement. Une saisie en cours, elle, n'est jamais écrasée.
  const [saisies, setSaisies] = useState<SaisieBalise[] | null>(null);
  const lignes = saisies ?? lignesServeur;
  // Comparaison des valeurs ANALYSÉES et non du texte saisi : le serveur rogne les espaces,
  // et « Enregistrer » ne doit pas rester actif sur une liste qu'il vient d'enregistrer.
  const modifie = !memesBalises(lignes, balises.data ?? []);
  const aConfigurer = clesAConfigurer(lignes);

  function modifierLigne(index: number, ligne: SaisieBalise) {
    setSaisies(lignes.map((actuelle, rang) => (rang === index ? ligne : actuelle)));
  }

  return (
    <Card>
      <CardHeader
        titre={`Balises du type ${type.code}`}
        description="Une balise s'écrit « {{clé}} » dans le template. Chacune porte la donnée qu'elle affiche et son format de rendu ; l'ordre des lignes est l'ordre d'affichage."
        actions={
          aConfigurer.length > 0 ? (
            <Badge ton="warn">
              {aConfigurer.length} balise{aConfigurer.length > 1 ? "s" : ""} à configurer
            </Badge>
          ) : undefined
        }
      />
      <CardBody>
        <EtatRequete
          chargement={balises.isPending || catalogue.isPending}
          erreur={balises.error ?? catalogue.error}
          // Jamais d'état vide : la liste doit s'afficher même sans balise — c'est par
          // « Ajouter une balise » qu'on crée la première.
          vide={false}
          onReessayer={() => {
            void balises.refetch();
            void catalogue.refetch();
          }}
          titreVide="Aucune balise définie"
          lignesSquelette={3}
        >
          <div className="space-y-3">
            {aConfigurer.length > 0 && (
              <p
                role="status"
                className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-sm text-ink"
              >
                Aucun document de ce type ne peut être généré tant qu'une balise n'a pas de
                donnée associée : la génération refuse le document en les nommant.
              </p>
            )}

            {lignes.length === 0 ? (
              <p className="text-sm text-muted">
                Ce type n'a aucune balise : son template est copié tel quel à la génération.
              </p>
            ) : (
              <ul className="space-y-3">
                {lignes.map((ligne, index) => (
                  <li key={index}>
                    <LigneBalise
                      ligne={ligne}
                      groupes={groupes}
                      catalogue={catalogue.data}
                      onChanger={(nouvelle) => modifierLigne(index, nouvelle)}
                      onSupprimer={() =>
                        setSaisies(lignes.filter((_, rang) => rang !== index))
                      }
                    />
                  </li>
                ))}
              </ul>
            )}

            <div className="flex flex-wrap items-center gap-2">
              <Button
                variante="secondaire"
                taille="sm"
                onClick={() => setSaisies([...lignes, saisieVide()])}
              >
                Ajouter une balise
              </Button>
              <Button
                variante="primaire"
                taille="sm"
                disabled={!modifie || remplacement.isPending}
                onClick={() =>
                  remplacement.mutate(corpsBalises(lignes), { onSuccess: () => setSaisies(null) })
                }
              >
                {remplacement.isPending ? "Enregistrement…" : "Enregistrer les balises"}
              </Button>
              {modifie && (
                <Button variante="discret" taille="sm" onClick={() => setSaisies(null)}>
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

/**
 * Une balise en cours d'édition.
 *
 * Le rang n'apparaît que pour une donnée qui est une LISTE : il désigne alors un élément
 * précis, compté à partir de 1 — « phase 1 » est la première phase du document, quel que
 * soit son numéro. Laissé vide, la balise porte la liste entière, une ligne par élément.
 *
 * Le format suit la source : changer de donnée retient le format de celle-ci, sauf si celui
 * déjà choisi lui convient encore — le remplacer sans nécessité serait une surprise.
 */
function LigneBalise({
  ligne,
  groupes,
  catalogue,
  onChanger,
  onSupprimer,
}: {
  ligne: SaisieBalise;
  /** Sources proposables, déjà groupées par la page : les options sont les mêmes pour toutes
   *  les lignes, et les regrouper ici les reconstruirait à chaque frappe. */
  groupes: Groupe<SourceBalise>[];
  catalogue: SourceBalise[] | undefined;
  onChanger: (ligne: SaisieBalise) => void;
  onSupprimer: () => void;
}) {
  const source = sourceDuCatalogue(ligne.chemin, catalogue);
  // Une source enregistrée que le catalogue ne connaît pas reste affichée : la faire
  // disparaître du menu la remplacerait en silence à l'enregistrement suivant.
  const inconnue = ligne.chemin !== "" && source === undefined;
  const admis = formatsAdmis(ligne, catalogue);

  /** Chaque changement de source ou de rang revalide le format : c'est la source qui décide
   *  de ce qui a du sens, et un format devenu inadmissible serait refusé à l'écriture. */
  function changer(modifications: Partial<SaisieBalise>) {
    const suivante = { ...ligne, ...modifications };
    onChanger({ ...suivante, format: formatApresChangementDeSource(suivante, catalogue) });
  }

  return (
    <div className="rounded-md border border-line px-3 py-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field libelle="Clé" indice="Telle qu'elle est écrite dans le template, sans accolades.">
          {(id) => (
            <Input
              id={id}
              value={ligne.cle}
              maxLength={100}
              spellCheck={false}
              className="font-mono"
              onChange={(e) => onChanger({ ...ligne, cle: e.target.value })}
            />
          )}
        </Field>
        <Field libelle="Description" indice="Facultative : à quoi sert cette balise.">
          {(id) => (
            <Input
              id={id}
              value={ligne.description}
              maxLength={1000}
              onChange={(e) => onChanger({ ...ligne, description: e.target.value })}
            />
          )}
        </Field>
      </div>

      <div className="mt-3 grid gap-3 sm:grid-cols-[minmax(0,2fr)_5rem_minmax(0,1fr)]">
        <Field
          libelle="Donnée affichée"
          indice={
            inconnue
              ? "Cette donnée ne figure pas dans la liste : choisissez-en une, sinon l'enregistrement sera refusé."
              : source?.liste && ligne.rang.trim() === ""
                ? "Liste : une ligne par élément, dans le style du paragraphe où la balise est posée."
                : undefined
          }
        >
          {(id) => (
            <Select
              id={id}
              value={ligne.chemin}
              aria-invalid={inconnue || undefined}
              onChange={(e) => changer({ chemin: e.target.value, rang: "" })}
            >
              <option value="">À configurer…</option>
              {groupes.map((groupe) => (
                <optgroup key={groupe.cle} label={groupe.libelle}>
                  {groupe.elements.map((entree) => (
                    <option key={entree.chemin} value={entree.chemin}>
                      {entree.libelle}
                    </option>
                  ))}
                </optgroup>
              ))}
              {inconnue && <option value={ligne.chemin}>{ligne.chemin} (donnée inconnue)</option>}
            </Select>
          )}
        </Field>

        {/* Rang d'un élément de liste : laissé vide, la balise porte la liste entière. */}
        {source?.indexable ? (
          <Field libelle="Rang" indice="Vide : toute la liste.">
            {(id) => (
              <Input
                id={id}
                value={ligne.rang}
                inputMode="numeric"
                maxLength={3}
                placeholder="—"
                onChange={(e) => changer({ rang: e.target.value.replace(/\D/g, "") })}
              />
            )}
          </Field>
        ) : (
          <div aria-hidden="true" />
        )}

        <Field
          libelle="Format"
          indice={
            ligne.rang !== ""
              ? "Le format admis par un élément désigné est confirmé à l'enregistrement."
              : undefined
          }
        >
          {(id) => (
            <Select
              id={id}
              value={ligne.format}
              onChange={(e) => onChanger({ ...ligne, format: e.target.value as FormatBalise })}
            >
              {admis.map((format) => (
                <option key={format} value={format}>
                  {libelleFormat(format)}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        {ligne.chemin === "" ? (
          <Badge ton="warn">À configurer</Badge>
        ) : (
          <span className="font-mono text-xs text-muted">{ligne.chemin}</span>
        )}
        <Button variante="discret" taille="sm" onClick={onSupprimer}>
          Supprimer
        </Button>
      </div>
    </div>
  );
}
