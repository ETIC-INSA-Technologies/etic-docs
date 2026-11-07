import { type ReactNode, useCallback, useEffect, useState } from "react";
import { Navigate, useNavigate, useParams } from "react-router-dom";
import { usePrefetchQuery } from "@tanstack/react-query";
import {
  Alert,
  AlertDescription,
  Badge,
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  Button,
  ButtonLink,
  DetailHeader,
  EmptyState,
  ErrorBanner,
  PageContainer,
  QueryBoundary,
  SkeletonCard,
  SkeletonPage,
  StatusBadge,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Toggletip,
  formaterAnciennete,
  formaterDate,
  formaterDateHeure,
  useDocumentTitle,
} from "@etic-insa/ui";
import {
  ArrowLeftIcon,
  ExternalLinkIcon,
  FileJsonIcon,
  FilePlusIcon,
  RefreshCwIcon,
  Trash2Icon,
  UploadIcon,
} from "lucide-react";
import { LienRouteur } from "../app/LienRouteur";
import { ApercuEtude, type DemandeRattachement } from "../components/etude/ApercuEtude";
import { ATraiter } from "../components/etude/ATraiter";
import { GardeFiche } from "../components/etude/GardeFiche";
import { DocumentsEtude } from "../components/etude/DocumentsEtude";
import { EditeurJsonEtude } from "../components/etude/EditeurJsonEtude";
import { SuppressionEtude } from "../components/etude/SuppressionEtude";
import { PhasageEtude } from "../components/PhasageEtude";
import {
  optionsContenuCorrigeable,
  useContenuCorrigeable,
  useCorrections,
  useDossierDrive,
} from "../hooks/useActionsEtude";
import {
  optionsIntervenants,
  useEtude,
  useEtudeJson,
  useResynchroniserEtude,
} from "../hooks/useEtudes";
import { optionsIncoherences, useIncoherences } from "../hooks/useIncoherences";
import { optionsEtatPhasage, useEtatPhasage } from "../hooks/usePhasage";
import { analyseAttendUneDecision } from "../lib/phasage";
import { titreCorrectionHubspot } from "../lib/erreurs";
import {
  type OngletEtude as Onglet,
  adresseNouveauDocument,
  adresseOnglet,
  estOngletEtude as estOnglet,
  nomEtude,
  numeroConventionCadre,
} from "../lib/etudes";
import type { ElementARattacher, Etude, EtudeJson } from "../types/api";


/**
 * Fiche d'une étude (ADM-05, ADM-06).
 *
 * ⚠️ `/etudes/{id}` EST LA CIBLE DU LIEN PROFOND DE LA CARTE HUBSPOT (HUB-05) :
 * `ADMIN_BASE_URL/etudes/{id}`. Son chemin est un CONTRAT partagé avec `hubspot-card/` et
 * le backend (`ADMIN_BASE_URL`) — ne pas le renommer sans mettre à jour ARCHITECTURE.md §9
 * et la carte dans le même commit.
 *
 * L'en-tête dit l'état (type, fraîcheur et sa synchronisation), un seul bloc « À traiter »
 * réunit ce qui demande une action, puis quatre onglets adressables. « Nouveau document »
 * est l'action principale ; importer et supprimer passent dans « Plus d'actions ».
 */
export function EtudeDetailPage() {
  const { id = "", onglet: segment } = useParams();
  const onglet = segment ?? "apercu";
  const etude = useEtude(id);
  // L'identifiant tel que l'étude le porte, dès qu'elle est lue : celui des clés de la fiche.
  const lectures = useLecturesFiche(etude.data ? String(etude.data.id) : id);

  // L'aperçu n'a qu'une adresse, `/etudes/:id` (celle de la carte) ; un segment inconnu y ramène.
  if (!estOnglet(onglet) || segment === "apercu") {
    return <Navigate to={`/etudes/${id}`} replace />;
  }

  if (!etude.data) {
    return (
      <PageContainer>
        <QueryBoundary
          requete={etude}
          squelette={<SkeletonPage />}
          introuvable="Étude introuvable&nbsp;: elle a peut-être été supprimée."
        >
          {() => null}
        </QueryBoundary>
        {etude.isLoading ? null : (
          <div>
            <ButtonLink variant="outline" href="/etudes">
              <ArrowLeftIcon data-icon="inline-start" />
              Retour aux études
            </ButtonLink>
          </div>
        )}
      </PageContainer>
    );
  }

  // Une clé par étude : passer d'une étude à une autre (déjà en cache) repart d'une fiche
  // neuve, sans la saisie ni les dialogues de la précédente.
  return <FicheEtude key={etude.data.id} etude={etude.data} onglet={onglet} {...lectures} />;
}

/** Les incohérences ouvertes de l'étude, que « À traiter » liste. */
const filtresIncoherences = (etudeId: number) => ({ etude: etudeId, ouvertes_seulement: true });

/**
 * Ce que la fiche lit dès son premier rendu, lancé avec l'étude et non un aller-retour après
 * elle : chaque clé ne dépend que de l'identifiant. La fiche est l'écran d'arrivée de la carte
 * HubSpot.
 *
 * Le JSON (souvent absent : 404) et le dossier Drive (Drive muet : 502) sont observés ici et
 * passés à la fiche : un second observateur, monté avec elle, relirait une lecture en échec.
 * Le reste n'est que lancé, la fiche s'y abonne : les incohérences gardent la page précédente
 * pendant un changement de filtre (`useListePaginee`), qu'une étude ne doit pas montrer de la
 * précédente ; l'état du phasage s'interroge à cadence, une fois.
 */
function useLecturesFiche(id: string) {
  const json = useEtudeJson(id);
  const dossierDrive = useDossierDrive(id);
  usePrefetchQuery(optionsIncoherences(filtresIncoherences(Number(id))));
  usePrefetchQuery(optionsEtatPhasage(id));
  // Ce que l'Aperçu lit à son tour, une fois le JSON arrivé.
  usePrefetchQuery(optionsIntervenants());
  usePrefetchQuery(optionsContenuCorrigeable(id));
  return { json, dossierDrive };
}

function FicheEtude({
  etude,
  onglet,
  json,
  dossierDrive,
}: { etude: Etude; onglet: Onglet } & ReturnType<typeof useLecturesFiche>) {
  const id = String(etude.id);
  useDocumentTitle(`${nomEtude(etude)} | ETIC Docs`);
  const naviguer = useNavigate();
  const resync = useResynchroniserEtude(id);
  const incoherences = useIncoherences(filtresIncoherences(etude.id));
  // Lu ici et non seulement dans l'onglet : l'interrogation d'une analyse en cours continue
  // quel que soit l'onglet affiché, et « À traiter » dit quand elle attend une décision.
  const phasage = useEtatPhasage(id);
  // Sans incohérence ouverte, rien à corriger : une liste restée en cache ne s'affiche pas.
  const aCorriger = (incoherences.data?.items.length ?? 0) > 0;
  const corrections = useCorrections(id, aCorriger);
  const [suppressionOuverte, setSuppressionOuverte] = useState(false);
  // Chaque demande d'import de l'en-tête ouvre l'import de l'onglet Documents.
  const [demandesImport, setDemandesImport] = useState(0);
  // « Rattacher aux phases » de « À traiter » ouvre la correction du contenu dans l'Aperçu,
  // offert tant qu'elle s'ouvre (des phases, la lecture réussie). Le contenu est d'abord relu :
  // les rangs à rattacher visent celui en vigueur, pas une lecture qui a pu dater. Relu sans
  // phase, en échec ou interrompu par une autre lecture, rien ne s'ouvre. Un onglet de la fiche
  // à l'autre, la garde de navigation laisse passer.
  const contenu = useContenuCorrigeable(id);
  const [rattachement, setRattachement] = useState<DemandeRattachement | null>(null);
  const rattacher = (elements: readonly ElementARattacher[]) => {
    if (onglet !== "apercu") naviguer(adresseOnglet(id, "apercu"));
    void contenu.refetch().then((relu) => {
      if (relu.isSuccess && !relu.isFetching && relu.data.corrections) {
        setRattachement({ elements });
      }
    });
  };
  const oublierRattachement = useCallback(() => setRattachement(null), []);
  // L'éditeur du JSON n'est monté qu'à la première ouverture de son onglet, puis le reste.
  const [jsonOuvert, setJsonOuvert] = useState(onglet === "json");
  if (onglet === "json" && !jsonOuvert) setJsonOuvert(true);
  // Le retour d'un geste qui écrit (synchroniser, frais, taux, correction) : une annonce, pas un
  // état ; elle s'efface d'elle-même (R10).
  // Un objet neuf par annonce : la même phrase deux fois de suite relance la minuterie.
  const [annonce, setAnnonce] = useState<{ message: string } | null>(null);
  useEffect(() => {
    if (!annonce) return;
    const minuterie = setTimeout(() => setAnnonce(null), 8000);
    return () => clearTimeout(minuterie);
  }, [annonce]);
  const { reset: oublierRefusSynchro } = resync;
  const annoncer = useCallback(
    (message: string) => {
      // Un refus de synchronisation plus ancien ne masque pas le retour du dernier geste.
      oublierRefusSynchro();
      setAnnonce({ message });
    },
    [oublierRefusSynchro],
  );
  const synchroniser = () =>
    resync.mutate(undefined, {
      onSuccess: () =>
        annoncer("Synchronisation effectuée\xa0: montants, dates et personnes sont à jour."),
    });

  const analyse = phasage.data?.analyse;
  const phasageAttend = analyse != null && analyseAttendUneDecision(analyse.etat);
  // L'étude existe (la fiche est affichée) : un 404 sur son JSON dit qu'elle n'en a pas encore,
  // pas une panne. Aperçu et JSON d'étude disent alors comment le remplir.
  const sansJson = (
    <SansJsonEtude
      etudeId={id}
      phasageAttendu={phasage.data?.phasage_attendu}
      synchronisationEnCours={resync.isPending}
      onSynchroniser={synchroniser}
    />
  );

  return (
    <GardeFiche etudeId={id}>
    <PageContainer>
      <div className="flex flex-col gap-3">
        {/* Le fil s'arrête à la liste : le titre, juste dessous, nomme déjà l'étude (R16). Le
            `chemin` de `DetailHeader` y ajouterait le titre en entier. */}
        <Breadcrumb>
          <BreadcrumbList>
            <BreadcrumbItem>
              <BreadcrumbLink render={<LienRouteur href="/etudes" />}>Études</BreadcrumbLink>
            </BreadcrumbItem>
          </BreadcrumbList>
        </Breadcrumb>
        <DetailHeader
          titre={nomEtude(etude)}
          badges={
            <>
              <Badge variant="outline">{etude.type_contrat_libelle}</Badge>
              {json.data && <BadgeFraicheur json={json.data} />}
            </>
          }
          meta={
            <MetaEtude etude={etude} json={json.data} dossierDrive={dossierDrive.data ?? null} />
          }
          actions={
            <>
              {/* MET-09 — jamais bloquée par une incohérence : c'est justement la
                  synchronisation qui la lève une fois la transaction corrigée dans HubSpot. */}
              <Button variant="outline" enCours={resync.isPending} onClick={synchroniser}>
                <RefreshCwIcon data-icon="inline-start" />
                Synchroniser
              </Button>
              {/* Une action principale par écran (R1) : les onglets Analyse et JSON
                  ont la leur (déposer, confirmer, vérifier) ; « Nouveau document » y passe au
                  second plan. */}
              <ButtonLink
                href={adresseNouveauDocument(id)}
                variant={onglet === "phasage" || onglet === "json" ? "outline" : "default"}
              >
                <FilePlusIcon data-icon="inline-start" />
                Nouveau document
              </ButtonLink>
            </>
          }
          actionsSecondaires={[
            // L'onglet Documents porte « Importer » dans sa barre : pas deux fois sur la vue
            // (R16).
            ...(onglet === "documents"
              ? []
              : [
                  {
                    libelle: "Importer un document",
                    icone: UploadIcon,
                    onChoisir: () => {
                      setDemandesImport((n) => n + 1);
                      naviguer(adresseOnglet(id, "documents"));
                    },
                  },
                ]),
            {
              libelle: "Supprimer l'étude",
              icone: Trash2Icon,
              destructif: true,
              onChoisir: () => setSuppressionOuverte(true),
            },
          ]}
        />
      </div>

      {/* Un renommage de la transaction revient en refus explicite (le numéro n'est jamais
          réattribué automatiquement) : son titre dit que la correction se fait dans HubSpot. */}
      {resync.isError ? (
        <ErrorBanner erreur={resync.error} titre={titreCorrectionHubspot(resync.error)} />
      ) : annonce ? (
        <Alert variant="success">
          <AlertDescription>{annonce.message}</AlertDescription>
        </Alert>
      ) : null}

      <ATraiter
        etude={etude}
        incoherences={incoherences.data?.items ?? []}
        corrections={aCorriger ? (corrections.data ?? []) : []}
        onReussite={annoncer}
        onRattacher={contenu.data?.corrections ? rattacher : null}
        verificationMontants={json.data?.verification_montants?.message ?? null}
        analyse={analyse}
      />

      <Tabs
        value={onglet}
        onValueChange={(valeur) => naviguer(adresseOnglet(id, valeur as Onglet))}
      >
        {/* Pas de conteneur défilant : le soulignement de l'onglet actif dépasse sous la
            liste et y ferait naître une barre de défilement ; au téléphone, la liste de la
            bibliothèque passe à la ligne. */}
        <TabsList variant="line" aria-label="Vues de l'étude">
          <TabsTrigger value="apercu">Aperçu</TabsTrigger>
          <TabsTrigger value="documents">Documents</TabsTrigger>
          <TabsTrigger value="phasage">
            Analyse
            {phasageAttend && (
              <span aria-hidden="true" className="size-1.5 rounded-full bg-warning" />
            )}
          </TabsTrigger>
          <TabsTrigger value="json">JSON d'étude</TabsTrigger>
        </TabsList>

        {/* Une fois montés, les quatre le restent, masqués (`keepMounted`) : une saisie
            (correction du contenu, JSON, contexte, répartition) survit au changement d'onglet,
            et la retenue de navigation du JSON reste armée. Un contenu qui lit des données ou
            coûte à rendre attend d'être affiché une première fois (`actif` de l'onglet
            Documents ; l'éditeur du JSON, qui sérialise tout le JSON à chaque relecture). */}
        <TabsContent value="apercu" keepMounted className="pt-4">
          <QueryBoundary requete={json} squelette={<SkeletonCard />} introuvable={sansJson}>
            {(donnees) => (
              <ApercuEtude
                etudeId={id}
                json={donnees}
                rattachement={rattachement}
                onRattachementTraite={oublierRattachement}
                onReussite={annoncer}
              />
            )}
          </QueryBoundary>
        </TabsContent>

        <TabsContent value="documents" keepMounted className="pt-4">
          <DocumentsEtude
            etude={etude}
            actif={onglet === "documents"}
            demandesImport={demandesImport}
          />
        </TabsContent>

        <TabsContent value="phasage" keepMounted className="pt-4">
          <PhasageEtude etudeId={id} />
        </TabsContent>

        <TabsContent value="json" keepMounted className="pt-4">
          {jsonOuvert && (
            <QueryBoundary requete={json} squelette={<SkeletonCard />} introuvable={sansJson}>
              {(donnees) => (
                <EditeurJsonEtude id={id} json={donnees} onRecharger={() => void json.refetch()} />
              )}
            </QueryBoundary>
          )}
        </TabsContent>
      </Tabs>

      <SuppressionEtude
        etude={etude}
        ouvert={suppressionOuverte}
        onOuvertChange={setSuppressionOuverte}
      />
    </PageContainer>
    </GardeFiche>
  );
}

/** Une étude sans JSON d'étude : ce qui le remplit, et le geste qui y mène — déposer le phasage
 *  technique, ou synchroniser une convention cadre, qui n'a pas de phasage. Tant que l'état du
 *  phasage n'est pas connu (`undefined`), aucun geste n'est proposé plutôt qu'un faux. */
function SansJsonEtude({
  etudeId,
  phasageAttendu,
  synchronisationEnCours,
  onSynchroniser,
}: {
  etudeId: string;
  phasageAttendu: boolean | undefined;
  synchronisationEnCours: boolean;
  onSynchroniser: () => void;
}) {
  return (
    <EmptyState
      icone={FileJsonIcon}
      titre="Pas encore de JSON d'étude"
      description={
        phasageAttendu === false
          ? "Il se remplit à la synchronisation avec HubSpot."
          : "Il se remplit à la synchronisation avec HubSpot et à l'application d'une analyse."
      }
      action={
        phasageAttendu === undefined ? undefined : phasageAttendu ? (
          <ButtonLink variant="outline" href={adresseOnglet(etudeId, "phasage")}>
            Déposer un document
          </ButtonLink>
        ) : (
          <Button variant="outline" enCours={synchronisationEnCours} onClick={onSynchroniser}>
            Synchroniser
          </Button>
        )
      }
    />
  );
}

/** MET-08 — fraîcheur du JSON d'étude, calculée par le serveur (seuil configurable). Un JSON
 *  jamais synchronisé est tenu pour périmé. */
function BadgeFraicheur({ json }: { json: EtudeJson }) {
  if (!json.fraicheur.sync_at) return <StatusBadge ton="warning">Jamais synchronisée</StatusBadge>;
  // À jour, rien à signaler : « Synchronisée il y a… », sous le titre, suffit (R5).
  return json.fraicheur.perimee ? <StatusBadge ton="warning">Périmée</StatusBadge> : null;
}

/** Un élément de la ligne sous le titre, précédé d'un point. Le point est hors du lien (il ne
 *  se souligne pas au survol) ; celui d'un élément en début de rangée tombe dans la marge
 *  négative de `MetaEtude`, masquée : une rangée ne commence jamais par un point. */
function ElementMeta({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-center before:w-4 before:shrink-0 before:text-center before:content-['·']">
      {children}
    </span>
  );
}

/** Lien de la ligne sous le titre : discret, du ton de la ligne, souligné au survol ; une
 *  flèche sortante pour ce qui s'ouvre ailleurs (HubSpot, Drive). */
function LienMeta({
  href,
  externe = false,
  children,
}: {
  href: string;
  externe?: boolean;
  children: ReactNode;
}) {
  const classes =
    "inline-flex items-center gap-1 rounded-sm underline-offset-4 outline-none hover:text-foreground hover:underline focus-visible:ring-3 focus-visible:ring-ring/50";
  return externe ? (
    <a href={href} target="_blank" rel="noopener noreferrer" className={classes}>
      {children}
      <ExternalLinkIcon className="size-3.5" aria-hidden="true" />
    </a>
  ) : (
    <LienRouteur href={href} className={classes}>
      {children}
    </LienRouteur>
  );
}

/** Ligne discrète sous le titre, séparée par des points : convention cadre d'un bon de
 *  commande, transaction, dossier Drive, puis les dates (synchronisation, création). Tout y
 *  est du même ton : les liens s'y distinguent au survol, pas par la couleur d'accent. */
function MetaEtude({
  etude,
  json,
  dossierDrive,
}: {
  etude: Etude;
  json: EtudeJson | undefined;
  /** Lien du dossier Drive ; `null` tant qu'il n'existe pas, ou que Drive ne répond pas. */
  dossierDrive: string | null;
}) {
  const syncAt = json?.fraicheur.sync_at;
  return (
    // `overflow-hidden` masque le point de tête de chaque rangée, logé dans la marge négative
    // `-ml-4` ; le retrait `p-1 -m-1` laisse la place à l'anneau de focus des liens.
    <span className="-m-1 block overflow-hidden p-1">
      <span className="-ml-4 flex flex-wrap items-center gap-y-1">
      {etude.convention_cadre_id ? (
        <ElementMeta>
          <LienMeta href={`/etudes/${etude.convention_cadre_id}`}>
            Convention cadre {numeroConventionCadre(etude.numero)}
          </LienMeta>
        </ElementMeta>
      ) : null}
      <ElementMeta>
        {etude.lien_hubspot ? (
          <LienMeta href={etude.lien_hubspot} externe>
            Transaction HubSpot
          </LienMeta>
        ) : (
          `Transaction HubSpot ${etude.hubspot_deal_id}`
        )}
      </ElementMeta>
      {dossierDrive ? (
        <ElementMeta>
          <LienMeta href={dossierDrive} externe>
            Dossier Drive
          </LienMeta>
        </ElementMeta>
      ) : null}
      {/* Jamais synchronisée : le badge de l'en-tête le dit déjà. */}
      {syncAt ? (
        <ElementMeta>
          <Toggletip explication={`Dernière synchronisation le ${formaterDateHeure(syncAt)}`}>
            Synchronisée {formaterAnciennete(syncAt, { arrondie: true })}
          </Toggletip>
        </ElementMeta>
      ) : null}
      <ElementMeta>Créée le {formaterDate(etude.created_at)}</ElementMeta>
      </span>
    </span>
  );
}
