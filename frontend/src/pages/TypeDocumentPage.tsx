import { useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  Badge,
  Button,
  ButtonLink,
  ConfirmDialog,
  DetailHeader,
  EmptyState,
  ErrorBanner,
  PageContainer,
  QueryErrorBanner,
  SaveBar,
  SkeletonPage,
  StatusBadge,
  UnsavedChangesDialog,
  useDocumentTitle,
  accorde,
} from "@etic-insa/ui";
import { TiroirBalise } from "../components/balises/TiroirBalise";
import { useTiroirBalise } from "../components/balises/useTiroirBalise";
import { DialogueAjoutBalises } from "../components/typesDocument/DialogueAjoutBalises";
import { EtatType } from "../components/typesDocument/EtatType";
import { SectionAvenants } from "../components/typesDocument/SectionAvenants";
import { SectionBalises } from "../components/typesDocument/SectionBalises";
import { SectionProprietes } from "../components/typesDocument/SectionProprietes";
import { ID_SECTION_TEMPLATE, SectionTemplate } from "../components/typesDocument/SectionTemplate";
import { useBalises } from "../hooks/useBalises";
import {
  useConfigurerAvenants,
  useLecturesTemplates,
  useModifierTypeDocument,
  useRemplacerBalisesType,
  useSupprimerTypeDocument,
  useTypesDocument,
} from "../hooks/useTypesDocument";
import { refusChamp } from "../lib/erreurs";
import { parTypeContrat } from "../lib/libelles";
import {
  avenantsModifies,
  balisesModifiees,
  basculerParContrat,
  proprietesModifiees,
  retenus,
  saisieDe,
  saisieIncomplete,
  type SaisieType,
} from "../lib/saisieType";
import { libelleTypeDocument, templatePossible } from "../lib/typesDocument";
import type { TypeDocument } from "../types/api";

/** `details.raison` des refus (409) qui tiennent à la famille : documents classés, liens
 *  d'avenant, balises d'intervenant, type de référence. */
const RAISONS_FAMILLE = [
  "famille_type_utilise",
  "famille_type_lie",
  "balises_hors_famille",
  "famille_type_reference",
];

/**
 * Page d'un type de document : d'abord son état (peut-il générer, et sinon que faire), puis ses
 * propriétés, son template, sa place parmi les avenants et ses balises, enregistrés d'un seul
 * geste par la barre qui clôt la page. Une balise s'ouvre dans un tiroir, dont l'adresse est
 * dans l'URL (`?balise=12`). Archiver et supprimer sont dans « Plus d'actions ».
 *
 * Le type est lu dans la liste du référentiel : les sections en ont besoin de toute façon
 * (codes des autres types pour les avenants).
 */
export function TypeDocumentPage() {
  const { id = "" } = useParams();
  const types = useTypesDocument();
  const type = types.data?.find((candidat) => String(candidat.id) === id);

  if (types.data && type) return <FicheType key={type.id} type={type} types={types.data} />;

  return (
    <PageContainer largeur="xl">
      {types.isError ? (
        <QueryErrorBanner requete={types} />
      ) : types.isPending ? (
        <SkeletonPage />
      ) : (
        <EmptyState
          titre="Type introuvable"
          description="Ce type de document n'existe pas, ou plus."
          action={
            <ButtonLink href="/types-document" variant="outline">
              Retour aux types de documents
            </ButtonLink>
          }
        />
      )}
    </PageContainer>
  );
}

function FicheType({ type, types }: { type: TypeDocument; types: TypeDocument[] }) {
  useDocumentTitle(`${type.code_affiche} · ${type.libelle} | ETIC Docs`);
  const naviguer = useNavigate();

  /* -- Propriétés, template, avenants, balises : une saisie, un enregistrement ------------ */
  const modification = useModifierTypeDocument();
  const configuration = useConfigurerAvenants();
  const remplacement = useRemplacerBalisesType(type.id);
  const [saisie, setSaisie] = useState<SaisieType>(() => saisieDe(type));
  const [enregistre, setEnregistre] = useState(false);
  const proprietes = proprietesModifiees(saisie, type);
  const avenants = avenantsModifies(saisie, type);
  const balises = balisesModifiees(saisie, type);
  const modifie =
    Object.keys(proprietes).length > 0 ||
    avenants !== null ||
    balises.ajoutees.length > 0 ||
    balises.retirees.length > 0;
  const incomplet = saisieIncomplete(saisie);
  const enCours = modification.isPending || configuration.isPending || remplacement.isPending;
  const [annonce, setAnnonce] = useState<string | null>(null);

  /** Oublie les refus des enregistrements : ils visaient la saisie d'avant. */
  function oublierRefus() {
    for (const mutation of [modification, configuration, remplacement]) {
      if (mutation.isError) mutation.reset();
    }
    setAnnonce(null);
  }

  function changer(suivante: Partial<SaisieType> | ((actuelle: SaisieType) => SaisieType)) {
    setEnregistre(false);
    oublierRefus();
    setSaisie((actuelle) =>
      typeof suivante === "function" ? suivante(actuelle) : { ...actuelle, ...suivante },
    );
  }

  function annuler() {
    oublierRefus();
    setSaisie(saisieDe(type));
  }

  async function enregistrer() {
    if (!modifie || incomplet || enCours) return;
    oublierRefus();
    try {
      // Avec des propriétés ou des avenants, les retraits de balises partent d'abord (une balise
      // d'intervenant ou d'avenant retirée laisse changer la famille ou le rôle), puis la
      // famille, dont dépendent les avenants proposés, et les ajouts en dernier (une balise
      // d'avenant attend que le type en soit un). Sinon, un seul remplacement.
      const autres = Object.keys(proprietes).length > 0 || avenants !== null;
      if (autres && balises.retirees.length > 0) {
        await remplacement.mutateAsync(type.balises_ids.filter((id) => saisie.balises.includes(id)));
      }
      if (Object.keys(proprietes).length > 0) {
        await modification.mutateAsync({ id: type.id, corps: proprietes });
      }
      if (avenants !== null) await configuration.mutateAsync({ id: type.id, corps: avenants });
      if (balises.ajoutees.length > 0 || (!autres && balises.retirees.length > 0)) {
        await remplacement.mutateAsync(saisie.balises);
      }
      setEnregistre(true);
    } catch {
      // Le refus s'affiche sous le champ qu'il vise, dans les balises, ou au-dessus de
      // « Enregistrer ». Ce qui est déjà parti n'est plus une modification.
    }
  }

  const refusFamille = refusChamp(modification.error, "famille", RAISONS_FAMILLE);
  const refusTemplate = refusChamp(modification.error, "template_drive_file_id");
  const refusContrat = parTypeContrat((contrat) =>
    refusChamp(modification.error, `templates_contrat.${contrat}`),
  );
  const refusParents = refusChamp(configuration.error, "types_parents_ids");
  const refusAvenants = refusChamp(configuration.error, "types_avenant_ids");
  // Seuls les refus d'un champ affiché : celui de l'autre mode de template tombe en bandeau.
  const refusAffiche = [
    refusFamille,
    ...(saisie.parContrat ? Object.values(refusContrat) : [refusTemplate]),
  ].some((refus) => refus !== null);
  const bandeau =
    (refusAffiche ? null : modification.error) ??
    (refusParents === null && refusAvenants === null ? configuration.error : null);
  // Une facture ne se génère pas : pas de template, sauf un reste à détacher. L'autre document
  // non plus, et il n'a ni avenant ni balise : seules ses propriétés se règlent.
  const horsCategorie = type.hors_categorie;
  const avecTemplate =
    templatePossible(saisie.famille, horsCategorie) ||
    Object.values(retenus(saisie)).some(Boolean);

  /* -- Archivage, suppression ----------------------------------------------------------- */
  const archivage = useModifierTypeDocument();
  const suppression = useSupprimerTypeDocument();
  const [suppressionOuverte, setSuppressionOuverte] = useState(false);
  const basculerArchive = () =>
    archivage.mutate({ id: type.id, corps: { archive: !type.archive } });

  /* -- Balises du type : la saisie, enregistrée avec le reste -------------------------- */
  const referentiel = useBalises();
  const lectures = useLecturesTemplates(type);
  const [ajoutOuvert, setAjoutOuvert] = useState(false);
  const employees = saisie.balises;
  const balisesType = useMemo(() => {
    const ids = new Set(employees);
    return (referentiel.data ?? []).filter((balise) => ids.has(balise.id));
  }, [referentiel.data, employees]);

  /** « Titre », ou « 3 balises ». */
  function nommer(ids: number[]) {
    const titre = ids.length === 1 && referentiel.data?.find((b) => b.id === ids[0])?.titre;
    return titre ? `« ${titre} »` : `${ids.length} balises`;
  }

  const ajouter = (ids: number[]) =>
    changer((actuelle) => ({
      ...actuelle,
      balises: [...actuelle.balises, ...ids.filter((id) => !actuelle.balises.includes(id))],
    }));
  const retirer = (ids: number[]) =>
    changer((actuelle) => ({
      ...actuelle,
      balises: actuelle.balises.filter((id) => !ids.includes(id)),
    }));

  // Ce qu'« Enregistrer » fera des balises, et ce qu'« Annuler » défera.
  const enAttente = [
    balises.ajoutees.length > 0 &&
      `${nommer(balises.ajoutees)} ${accorde(balises.ajoutees.length, "ajoutée")}`,
    balises.retirees.length > 0 &&
      `${nommer(balises.retirees)} ${accorde(balises.retirees.length, "retirée")}`,
  ].filter(Boolean);
  const annonceBalises =
    [enAttente.length > 0 && `Non enregistré : ${enAttente.join(", ")}.`, annonce]
      .filter(Boolean)
      .join(" ") || null;

  /* -- Tiroir d'une balise, par l'URL ; saisie jamais perdue sans qu'on l'ait voulu ------- */
  // Le type supprimé, la page se quitte sans retenue : lu au moment de naviguer.
  const sortie = useRef(false);
  const tiroir = useTiroirBalise(referentiel, () => modifie && !sortie.current);

  function choisirTemplate() {
    const section = document.getElementById(ID_SECTION_TEMPLATE);
    section?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    section?.querySelector<HTMLElement>("select:not(:disabled), [role=radio]")?.focus({
      preventScroll: true,
    });
  }

  return (
    <PageContainer largeur="xl">
      <DetailHeader
        chemin={[{ libelle: "Types de documents", href: "/types-document" }]}
        titre={type.libelle}
        meta={<span className="font-mono">{type.code_affiche}</span>}
        badges={
          <>
            {type.reference && <Badge variant="outline">Référence</Badge>}
            {type.archive && <StatusBadge ton="neutral">Archivé</StatusBadge>}
          </>
        }
        actionsSecondaires={[
          {
            libelle: type.archive ? "Désarchiver" : "Archiver",
            onChoisir: basculerArchive,
            verrou: archivage.isPending ? "Archivage en cours." : undefined,
          },
          {
            libelle: "Supprimer le type",
            destructif: true,
            onChoisir: () => setSuppressionOuverte(true),
            verrou: type.reference
              ? "Type de référence : il s'archive, mais ne se supprime pas."
              : undefined,
          },
        ]}
      />
      <ErrorBanner erreur={archivage.error} />

      <EtatType
        type={type}
        lectures={lectures}
        balisesType={balisesType}
        occupe={enCours}
        onAjouter={ajouter}
        onRetirer={retirer}
        onCreer={tiroir.creer}
        onChoisirTemplate={choisirTemplate}
        onDesarchiver={basculerArchive}
        desarchivageEnCours={archivage.isPending}
      />

      <form
        className="flex flex-col gap-6"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void enregistrer();
        }}
      >
        <fieldset disabled={enCours} className="contents">
          <SectionProprietes
            type={type}
            saisie={saisie}
            onChanger={changer}
            refusFamille={refusFamille}
          />
          {avecTemplate && (
            <SectionTemplate
              saisie={saisie}
              refusTemplate={refusTemplate}
              refusContrat={refusContrat}
              onParContrat={(parContrat) =>
                changer((actuelle) => basculerParContrat(actuelle, parContrat))
              }
              onTemplate={(template) =>
                changer({ template, templates: parTypeContrat(() => template) })
              }
              onTemplateContrat={(contrat, valeur) =>
                changer((actuelle) => ({
                  ...actuelle,
                  templates: { ...actuelle.templates, [contrat]: valeur },
                }))
              }
            />
          )}
          {!horsCategorie && (
            <SectionAvenants
              type={type}
              types={types}
              saisie={saisie}
              onChanger={changer}
              refusParents={refusParents}
              refusAvenants={refusAvenants}
            />
          )}
        </fieldset>
      </form>

      {!horsCategorie && (
        <SectionBalises
          nombre={employees.length}
          balisesType={balisesType}
          referentiel={referentiel}
          ecrites={lectures.ecrites}
          occupe={enCours}
          annonce={annonceBalises}
          erreur={remplacement.error}
          onOuvrir={tiroir.ouvrir}
          onRetirer={retirer}
          actions={
            <>
              <Button variant="ghost" onClick={() => tiroir.creer()}>
                Nouvelle balise
              </Button>
              <Button variant="outline" onClick={() => setAjoutOuvert(true)}>
                Ajouter des balises
              </Button>
            </>
          }
        />
      )}

      {/* Après les balises : la barre enregistre toute la page, balises comprises. */}
      <ErrorBanner erreur={bandeau} />
      {modifie && incomplet && (
        <p className="text-sm text-muted-foreground" role="status">
          {incomplet}
        </p>
      )}
      <SaveBar
        collante
        masqueeAuRepos
        modifie={modifie}
        enCours={enCours}
        desactive={!modifie || incomplet !== null}
        enregistre={enregistre}
        onEnregistrer={() => void enregistrer()}
        onAnnuler={modifie ? annuler : undefined}
      />

      <DialogueAjoutBalises
        type={type}
        employees={employees}
        ouvert={ajoutOuvert}
        onOuvertChange={setAjoutOuvert}
        onAjouter={ajouter}
      />

      <TiroirBalise
        ouverture={tiroir.ouverture}
        onModification={tiroir.onModification}
        onFermer={tiroir.fermer}
        onEnregistree={(balise) => {
          // La balise est enregistrée au référentiel ; une création s'ajoute à la saisie du type.
          const creation = !(tiroir.ouverture && "balise" in tiroir.ouverture);
          if (creation) ajouter([balise.id]);
          setAnnonce(`« ${balise.titre} » ${creation ? "créée" : "enregistrée"}.`);
        }}
      />

      <ConfirmDialog
        ouvert={suppressionOuverte}
        onOuvertChange={setSuppressionOuverte}
        titre="Supprimer le type"
        description={`Le type ${libelleTypeDocument(type)} sera supprimé définitivement.`}
        libelleConfirmer="Supprimer"
        onConfirmer={async () => {
          await suppression.mutateAsync(type.id);
          sortie.current = true;
          naviguer("/types-document");
        }}
      >
        <p className="text-sm text-muted-foreground">
          Ses balises et son template restent disponibles.
        </p>
      </ConfirmDialog>

      <UnsavedChangesDialog
        blocage={tiroir.blocage}
        description={
          tiroir.modifie
            ? "La balise n'est pas enregistrée. Si vous quittez, la saisie sera perdue."
            : "Les modifications du type ne sont pas enregistrées. Si vous quittez la page, elles seront perdues."
        }
      />
    </PageContainer>
  );
}
