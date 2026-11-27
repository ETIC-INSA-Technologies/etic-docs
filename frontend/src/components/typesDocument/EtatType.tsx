import type { ReactNode } from "react";
import {
  Button,
  BoutonReessayer,
  SectionCard,
  Skeleton,
  TooltipButton,
  cn,
  compte,
  formaterHeure,
  type StatusTon,
} from "@etic-insa/ui";
import { ErreurApi } from "@etic-insa/auth";
import { CircleCheckIcon, CircleIcon, CircleXIcon, TriangleAlertIcon } from "lucide-react";
import {
  useBalisesTemplate,
  useTemplatesDrive,
  type LecturesTemplates,
} from "../../hooks/useTypesDocument";
import { memeCause, messageErreur } from "../../lib/erreurs";
import { TYPES_CONTRAT, libelleTypeContrat } from "../../lib/libelles";
import { retenus, saisieDe } from "../../lib/saisieType";
import {
  aUnTemplate,
  etatTemplate,
  templatesAComparer,
  type TemplateAComparer,
} from "../../lib/typesDocument";
import type { Balise, TypeContrat, TypeDocument } from "../../types/api";
import { Cle } from "../balises/ListeBalises";

type TonLigne = Exclude<StatusTon, "info">;

const ICONES: Record<TonLigne, { icone: typeof CircleIcon; classe: string; texte: string }> = {
  success: { icone: CircleCheckIcon, classe: "text-success", texte: "Fait" },
  warning: { icone: TriangleAlertIcon, classe: "text-warning", texte: "À revoir" },
  destructive: { icone: CircleXIcon, classe: "text-destructive", texte: "À corriger" },
  neutral: { icone: CircleIcon, classe: "text-muted-foreground", texte: "Information" },
};

/** Une ligne de l'état : ce qui est constaté, le détail, et le geste qui y répond. */
function LigneEtat({
  ton,
  titre,
  action,
  children,
}: {
  ton: TonLigne;
  titre: ReactNode;
  action?: ReactNode;
  children?: ReactNode;
}) {
  const { icone: Icone, classe, texte } = ICONES[ton];
  return (
    <li className="flex gap-3 py-3 first:pt-0 last:pb-0">
      <Icone aria-hidden="true" className={cn("mt-0.5 size-4 shrink-0", classe)} />
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
          <p className="min-w-0 text-sm font-medium">
            <span className="sr-only">{texte} : </span>
            {titre}
          </p>
          {action}
        </div>
        {children}
      </div>
    </li>
  );
}

/** Une lecture du Drive en échec, dite dans sa ligne d'état. Pas de bandeau imbriqué : la
 *  ligne dit déjà l'échec ; son message ne s'y ajoute que s'il en dit la cause — « service
 *  indisponible » redirait le constat. « Réessayer » est en tête de l'état, une fois. */
function LigneEchec({ titre, erreur }: { titre: string; erreur: unknown }) {
  const passager = erreur instanceof ErreurApi && erreur.serviceIndisponible;
  return (
    <LigneEtat ton="warning" titre={titre}>
      {!passager && <p className="text-sm text-muted-foreground">{messageErreur(erreur)}</p>}
    </LigneEtat>
  );
}

/** Des clés en tableau, chacune avec son geste éventuel (« Créer », « Retirer »). */
function ListeCles({ children }: { children: ReactNode }) {
  return <ul className="flex flex-col divide-y rounded-lg border">{children}</ul>;
}

function LigneCle({ cle, action }: { cle: string; action?: ReactNode }) {
  return (
    <li className="flex min-h-9 items-center justify-between gap-3 px-3 py-1">
      <Cle cle={cle} />
      {action}
    </li>
  );
}

/** Messages du serveur sur le template (marqueurs mal formés, signature à compléter). */
function ListeMessages({ messages }: { messages: { message: string }[] }) {
  return (
    <ul className="flex list-disc flex-col gap-1 pl-5 text-sm text-muted-foreground">
      {messages.map((constat, rang) => (
        <li key={`${rang}-${constat.message}`}>{constat.message}</li>
      ))}
    </ul>
  );
}

/** Gestes que l'état propose sur les balises du type. */
interface ActionsBalises {
  balisesType: readonly Balise[];
  occupe: boolean;
  onAjouter: (ids: number[]) => void;
  onRetirer: (ids: number[]) => void;
  onCreer: (cle: string) => void;
}

/**
 * Un template du type confronté à ses balises : ce qu'il écrit et que le type n'emploie pas
 * encore (à ajouter d'un geste, ou à créer s'il n'existe pas au référentiel), ce que le type
 * emploie sans que son texte le porte, et ce que le serveur trouve à corriger dans son texte.
 * Sa lecture est partagée avec la page (mêmes clés de requête : un seul appel au Drive).
 */
function ComparaisonTemplate({
  typeId,
  typeContrat,
  titre,
  balisesType,
  occupe,
  onAjouter,
  onRetirer,
  onCreer,
  erreurDrive,
  ecritesParLesTemplates,
}: ActionsBalises & {
  typeId: number;
  /** `null` : le template du type ; sinon celui d'une étude sous ce contrat. */
  typeContrat: TypeContrat | null;
  /** Titre du bloc quand le type a plusieurs templates ; `null` s'il n'en a qu'un. */
  titre: string | null;
  /** L'échec de la liste du Drive, que la ligne du template dit déjà ; `null` sans échec. */
  erreurDrive: unknown;
  /** Clés écrites par l'un au moins des templates du type, quand le type en a plusieurs et
   *  que toutes les lectures ont abouti ; `undefined` sinon. */
  ecritesParLesTemplates: Set<string> | undefined;
}) {
  const lecture = useBalisesTemplate(typeId, typeContrat);
  // Muette pour la même raison que la liste : la ligne du template l'a dit, une fois.
  if (memeCause(lecture.error, erreurDrive)) return null;
  const cles = lecture.data?.cles ?? [];
  const employees = new Set(balisesType.map((balise) => balise.id));
  const aAjouter = cles.filter((cle) => cle.balise_id !== null && !employees.has(cle.balise_id));
  const inconnues = cles.filter((cle) => cle.balise_id === null);
  const ecrites = new Set(cles.map((cle) => cle.cle));
  const nonEcrites = lecture.data ? balisesType.filter((balise) => !ecrites.has(balise.cle)) : [];
  // Avec plusieurs templates, une balise que celui-ci n'écrit pas mais qu'un autre écrit est
  // l'état normal (une variable propre au BC, par exemple) : une information, pas une alerte.
  // Celles qu'aucun n'écrit sont dites une fois, en tête de l'état, avec leur « Retirer ».
  // Tant que l'ensemble n'est pas connu (lecture en cours ou en échec), toutes restent à revoir.
  const propresAUnAutre = ecritesParLesTemplates
    ? nonEcrites.filter((balise) => ecritesParLesTemplates.has(balise.cle))
    : [];
  const absentes = ecritesParLesTemplates ? [] : nonEcrites;
  const constats = lecture.data?.constats ?? [];
  // Directives de signature absentes d'un type signable : la génération passe, l'envoi en
  // signature sera refusé. Non bloquant, donc dit à part, sans compter dans la concordance.
  const constatsSignature = lecture.data?.constats_signature ?? [];
  const aJour =
    aAjouter.length === 0 &&
    inconnues.length === 0 &&
    absentes.length === 0 &&
    constats.length === 0;

  let contenu: ReactNode;
  if (lecture.error) {
    contenu = <LigneEchec titre="Template non lu : balises non vérifiées." erreur={lecture.error} />;
  } else if (!lecture.data) {
    // Une ligne, la hauteur du verdict le plus courant (« concordent ») : un squelette de
    // tableau réserverait la place de plusieurs lignes, puis l'écran se replierait.
    contenu = (
      <li className="py-3 first:pt-0 last:pb-0">
        <Skeleton
          role="status"
          aria-label="Lecture du template en cours"
          className="h-5 w-72 max-w-full"
        />
      </li>
    );
  } else {
    contenu = (
      <>
        {constats.length > 0 && (
          <LigneEtat ton="destructive" titre={`Dans le template, à corriger (${constats.length})`}>
            <ListeMessages messages={constats} />
          </LigneEtat>
        )}
        {inconnues.length > 0 && (
          <LigneEtat ton="destructive" titre={`Dans le template, à créer (${inconnues.length})`}>
            <ListeCles>
              {inconnues.map((cle) => (
                <LigneCle
                  key={cle.cle}
                  cle={cle.cle}
                  action={
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={occupe}
                      onClick={() => onCreer(cle.cle)}
                    >
                      Créer
                      <span className="sr-only"> {`{{${cle.cle}}}`}</span>
                    </Button>
                  }
                />
              ))}
            </ListeCles>
          </LigneEtat>
        )}
        {aAjouter.length > 0 && (
          <LigneEtat
            ton="warning"
            titre={`Dans le template, pas encore employées (${aAjouter.length})`}
            action={
              <Button
                size="sm"
                variant="outline"
                enCours={occupe}
                onClick={() => onAjouter(aAjouter.map((cle) => cle.balise_id as number))}
              >
                Les ajouter
              </Button>
            }
          >
            <ListeCles>
              {aAjouter.map((cle) => (
                <LigneCle key={cle.cle} cle={cle.cle} />
              ))}
            </ListeCles>
          </LigneEtat>
        )}
        {absentes.length > 0 && (
          <LigneEtat ton="warning" titre={`Employées, absentes du template (${absentes.length})`}>
            <ListeCles>
              {absentes.map((balise) => (
                <LigneCle
                  key={balise.id}
                  cle={balise.cle}
                  // Les balises du type valent pour tous ses templates : avec plusieurs
                  // templates, une balise absente de celui-ci peut servir à un autre, et la
                  // retirer d'ici l'ôterait à tous.
                  action={
                    titre === null && (
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={occupe}
                        onClick={() => onRetirer([balise.id])}
                      >
                        Retirer
                        <span className="sr-only"> {`{{${balise.cle}}}`}</span>
                      </Button>
                    )
                  }
                />
              ))}
            </ListeCles>
          </LigneEtat>
        )}
        {constatsSignature.length > 0 && (
          <LigneEtat
            ton="warning"
            titre={`Signature électronique, à compléter (${constatsSignature.length})`}
          >
            <ListeMessages messages={constatsSignature} />
          </LigneEtat>
        )}
        {aJour && (
          <LigneEtat
            ton="success"
            titre={`Le template et les balises du type concordent (${compte(cles.length, "balise")}).`}
          />
        )}
      </>
    );
  }

  if (titre === null) return contenu;
  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <h3 className="mb-2 text-sm font-semibold">{titre}</h3>
      <ul className="flex flex-col divide-y">{contenu}</ul>
      {/* Sous les constats, sans séparateur : un renseignement, pas une ligne de l'état. */}
      {propresAUnAutre.length > 0 && (
        <ul className="mt-3">
          <LigneEtat
            ton="neutral"
            titre={`Servent seulement à un autre template du type (${propresAUnAutre.length})`}
          >
            <ListeCles>
              {propresAUnAutre.map((balise) => (
                <LigneCle key={balise.id} cle={balise.cle} />
              ))}
            </ListeCles>
          </LigneEtat>
        </ul>
      )}
    </li>
  );
}

/** Titre d'un template quand le type en a plusieurs : les contrats qui le retiennent — pour
 *  le template du type, ceux qui n'en ont pas un autre en propre. */
function titreTemplate(type: TypeDocument, { fichier }: TemplateAComparer) {
  const parContrat = retenus(saisieDe(type));
  const retenu = TYPES_CONTRAT.filter((contrat) => parContrat[contrat] === fichier);
  if (retenu.length === TYPES_CONTRAT.length) return "Template pour tous les contrats";
  if (retenu.length === 0) return "Template du type, retenu pour aucun contrat";
  return `Template pour : ${retenu.map(libelleTypeContrat).join(", ")}`;
}

/**
 * Le template du type, tel que la génération le verra : associé ou non, toujours dans le Drive
 * ou non. Chaque manque porte son geste : choisir un template, plus bas.
 */
function LigneTemplate({
  type,
  templates,
  onChoisirTemplate,
}: {
  type: TypeDocument;
  /** La liste des templates du Drive (`useTemplatesDrive`). */
  templates: ReturnType<typeof useTemplatesDrive>;
  onChoisirTemplate: () => void;
}) {
  const etat = etatTemplate(type, templates.data);
  const choisir = (
    <Button size="sm" variant="outline" onClick={onChoisirTemplate}>
      Choisir un template
    </Button>
  );
  // Sans liste du tout : une liste déjà lue reste affichée, sa relecture échouée ne se dit pas.
  const echec = (titre: string) =>
    templates.error && templates.data === undefined ? (
      <LigneEchec titre={titre} erreur={templates.error} />
    ) : null;

  switch (etat) {
    case "non_generable":
      return (
        <LigneEtat
          ton="neutral"
          titre={
            type.hors_categorie
              ? "Ce type ne se génère pas : ses documents s'importent."
              : "Une facture ne se génère pas : pas de template."
          }
        />
      );
    case "aucun":
      // Le choix d'un template, plus bas, attend la liste : l'échec se dit ici aussi.
      return (
        <>
          <LigneEtat
            ton="destructive"
            titre="Aucun template : le type n'est pas proposé à la génération."
            action={choisir}
          />
          {echec("La liste des templates du Drive est indisponible.")}
        </>
      );
    case "introuvable":
      return (
        <LigneEtat
          ton="destructive"
          titre="Un template n'est plus dans le dossier Templates du Drive."
          action={choisir}
        />
      );
    case "inconnu":
      return (
        echec("Templates non vérifiés : la liste du Drive est indisponible.") ?? (
          <li className="py-3 first:pt-0 last:pb-0">
            <Skeleton role="status" aria-label="Vérification du template" className="h-5 w-56" />
          </li>
        )
      );
    default: {
      // Contrats où aucun template ne s'applique : le type n'y est pas proposé.
      const sans = aUnTemplate(type)
        ? []
        : TYPES_CONTRAT.filter((contrat) => !type.templates_contrat[contrat]);
      return (
        <LigneEtat
          ton="success"
          titre={etat === "valide" && sans.length === 0 ? "Template associé" : "Templates associés"}
        >
          {sans.length > 0 && sans.length < TYPES_CONTRAT.length && (
            <p className="text-sm text-muted-foreground">
              Non proposé pour : {sans.map(libelleTypeContrat).join(", ")}.
            </p>
          )}
        </LigneEtat>
      );
    }
  }
}

/**
 * Les balises du type qu'aucun de ses templates n'écrit : les seules qu'on peut retirer sans
 * en priver un template. Tant qu'une lecture est en cours ou en erreur, on ne sait pas, et rien
 * ne s'affiche.
 */
function EmployeesParAucun({
  ecrites,
  balisesType,
  occupe,
  onRetirer,
}: Pick<ActionsBalises, "balisesType" | "occupe" | "onRetirer"> & {
  ecrites: Set<string> | undefined;
}) {
  if (ecrites === undefined) return null;
  const inutilisees = balisesType.filter((balise) => !ecrites.has(balise.cle));
  if (inutilisees.length === 0) return null;
  return (
    <LigneEtat ton="warning" titre={`Employées par aucun template (${inutilisees.length})`}>
      <ListeCles>
        {inutilisees.map((balise) => (
          <LigneCle
            key={balise.id}
            cle={balise.cle}
            action={
              <Button
                size="sm"
                variant="ghost"
                disabled={occupe}
                onClick={() => onRetirer([balise.id])}
              >
                Retirer
                <span className="sr-only"> {`{{${balise.cle}}}`}</span>
              </Button>
            }
          />
        ))}
      </ListeCles>
    </LigneEtat>
  );
}

/**
 * L'état du type, en tête de sa page : peut-il générer, et sinon, que faut-il faire. Le template
 * d'abord (associé, toujours dans le Drive), puis chaque template confronté aux balises du type
 * — lu à l'ouverture de la page, relu par « Vérifier le template » : il vient peut-être d'être
 * retouché dans le Drive. L'en-tête dit la lecture en cours, puis l'heure de la dernière : une
 * relecture au résultat identique se voit quand même. Le texte des notes d'une présentation
 * n'est pas lu : une balise qui n'y figure que là paraît absente.
 */
export function EtatType({
  type,
  lectures,
  onChoisirTemplate,
  onDesarchiver,
  desarchivageEnCours,
  ...actions
}: ActionsBalises & {
  type: TypeDocument;
  /** Les lectures des templates, partagées avec la liste des balises (`useLecturesTemplates`). */
  lectures: LecturesTemplates;
  onChoisirTemplate: () => void;
  onDesarchiver: () => void;
  desarchivageEnCours: boolean;
}) {
  const templates = templatesAComparer(type);
  const plusieurs = templates.length > 1;
  const listeDrive = useTemplatesDrive();
  // Sans liste du tout (une liste déjà lue reste affichée) : la ligne du template dit l'échec,
  // et les comparaisons muettes pour la même cause ne le redisent pas.
  const erreurDrive = listeDrive.data === undefined ? listeDrive.error : null;
  // Un seul geste en tête de l'état : « Réessayer » quand une lecture a échoué (il relit la
  // liste du Drive et chaque template), sinon « Vérifier le template ».
  const echec = erreurDrive !== null || lectures.echec;
  const reessayer = () => {
    // La liste du Drive seulement si c'est elle qui manque : chaque lecture est un appel Google.
    if (erreurDrive !== null) void listeDrive.refetch();
    lectures.relire();
  };

  return (
    <SectionCard
      titre="État du type"
      description={
        templates.length > 0 ? (
          <span role="status">
            {lectures.enLecture
              ? `Lecture ${plusieurs ? "des templates" : "du template"}…`
              : lectures.luA !== null && `Vérifié à ${formaterHeure(lectures.luA)}`}
          </span>
        ) : undefined
      }
      actions={
        echec ? (
          <BoutonReessayer
            size="default"
            enCours={listeDrive.isFetching || lectures.enLecture}
            onClick={reessayer}
          />
        ) : (
          <TooltipButton
            variant="outline"
            verrou={templates.length === 0 ? "Associez d'abord un template au type" : undefined}
            enCours={lectures.enLecture}
            onClick={lectures.relire}
          >
            Vérifier le template
          </TooltipButton>
        )
      }
    >
      <ul
        className={cn(
          "flex flex-col divide-y transition-opacity",
          lectures.enLecture && "opacity-60",
        )}
        aria-busy={lectures.enLecture || undefined}
      >
        {type.archive && (
          <LigneEtat
            ton="neutral"
            titre="Archivé : le type n'est plus proposé."
            action={
              <Button
                size="sm"
                variant="outline"
                enCours={desarchivageEnCours}
                onClick={onDesarchiver}
              >
                Désarchiver
              </Button>
            }
          />
        )}
        <LigneTemplate type={type} templates={listeDrive} onChoisirTemplate={onChoisirTemplate} />
        {plusieurs && (
          <EmployeesParAucun
            ecrites={lectures.ecrites}
            balisesType={actions.balisesType}
            occupe={actions.occupe}
            onRetirer={actions.onRetirer}
          />
        )}
        {templates.map((template) => (
          <ComparaisonTemplate
            key={template.fichier}
            typeId={type.id}
            // Le template du type se lit sans contrat ; un template propre, par l'un des
            // contrats qui le retiennent.
            typeContrat={template.duType ? null : template.contrats[0]}
            titre={plusieurs ? titreTemplate(type, template) : null}
            erreurDrive={erreurDrive}
            ecritesParLesTemplates={plusieurs ? lectures.ecrites : undefined}
            {...actions}
          />
        ))}
      </ul>
    </SectionCard>
  );
}
