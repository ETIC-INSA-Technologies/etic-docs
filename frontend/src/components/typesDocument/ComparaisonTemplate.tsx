import { useBalisesTemplate, type LecturesTemplates } from "../../hooks/useTypesDocument";
import { formaterHeure } from "../../lib/format";
import { TYPES_CONTRAT, libelleTypeContrat } from "../../lib/libelles";
import { templatesAComparer, type TemplateAComparer } from "../../lib/typesDocument";
import type { Balise, TypeContrat, TypeDocument } from "../../types/api";
import { Button } from "../Button";
import { Card, CardBody, CardHeader } from "../Card";
import { EtatRequete } from "../EtatRequete";
import { IconeCroix } from "../Icones";

function Cle({ cle }: { cle: string }) {
  return <code className="font-mono text-sm text-ink">{`{{${cle}}}`}</code>;
}

function Section({ titre, children }: { titre: string; children: React.ReactNode }) {
  return (
    <section>
      <h3 className="mb-1.5 text-xs font-semibold tracking-wide text-muted uppercase">{titre}</h3>
      <ul className="divide-y divide-line rounded-md border border-line">{children}</ul>
    </section>
  );
}

/** Actions communes à chaque template confronté. */
interface ActionsComparaison {
  balisesType: readonly Balise[];
  occupe: boolean;
  onAjouter: (ids: number[]) => void;
  onRetirer: (ids: number[]) => void;
  onCreer: (cle: string) => void;
}

/**
 * Un template du type confronté à ses balises : ce qu'il écrit et que le type n'emploie pas
 * encore (à ajouter d'un geste, ou à créer s'il n'existe pas au référentiel), et ce que le type
 * emploie sans que son texte le porte.
 */
function ComparaisonUnTemplate({
  typeId,
  typeContrat,
  titre,
  balisesType,
  occupe,
  onAjouter,
  onRetirer,
  onCreer,
}: ActionsComparaison & {
  typeId: number;
  /** `null` : le template du type ; sinon celui d'une étude sous ce contrat. */
  typeContrat: TypeContrat | null;
  /** Titre du bloc quand le type a plusieurs templates ; `null` s'il n'en a qu'un. */
  titre: string | null;
}) {
  const lecture = useBalisesTemplate(typeId, typeContrat);
  // Le texte du template ne change pas quand on ajoute une balise : il n'est lu qu'une fois,
  // et la confrontation à la sélection du type se refait ici, à chaque changement.
  const cles = lecture.data?.cles ?? [];
  const employees = new Set(balisesType.map((balise) => balise.id));
  const aAjouter = cles.filter((cle) => cle.balise_id !== null && !employees.has(cle.balise_id));
  const inconnues = cles.filter((cle) => cle.balise_id === null);
  const ecrites = new Set(cles.map((cle) => cle.cle));
  const absentes = lecture.data ? balisesType.filter((balise) => !ecrites.has(balise.cle)) : [];
  const constats = lecture.data?.constats ?? [];
  // SIG-03 — directives de signature absentes d'un type signable : la génération passe, l'envoi
  // en signature sera refusé. Non bloquant, donc dit à part, sans compter dans la concordance.
  const constatsSignature = lecture.data?.constats_signature ?? [];
  const aJour =
    aAjouter.length === 0 &&
    inconnues.length === 0 &&
    absentes.length === 0 &&
    constats.length === 0;

  const enTete = titre !== null && <h3 className="text-sm font-semibold text-ink">{titre}</h3>;
  if (lecture.isPending && !lecture.error) {
    // Une ligne, la hauteur du verdict le plus courant (« concordent ») : le squelette de
    // `EtatRequete` réservait la place de trois lignes de tableau, puis l'écran se repliait.
    return (
      <div className="grid gap-2">
        {enTete}
        <div
          role="status"
          aria-label="Lecture du template en cours"
          className="h-5 w-72 max-w-full animate-pulse rounded bg-canvas"
        />
      </div>
    );
  }

  return (
    <div className="grid gap-2">
      {enTete}
      <EtatRequete
        chargement={false}
        erreur={lecture.error}
        onReessayer={() => void lecture.refetch()}
      >
        {constatsSignature.length > 0 && (
          <div className="mb-4">
            <Section titre={`Signature électronique, à compléter (${constatsSignature.length})`}>
              {constatsSignature.map((constat, rang) => (
                <li key={`${rang}-${constat.message}`} className="px-3 py-2 text-sm text-warn">
                  {constat.message}
                </li>
              ))}
            </Section>
          </div>
        )}
        {aJour ? (
          <p role="status" className="text-sm text-ok">
            Le template et les balises du type concordent ({cles.length} balise
            {cles.length > 1 ? "s" : ""}).
          </p>
        ) : (
          <div className="grid gap-4">
            {constats.length > 0 && (
              <Section titre={`Dans le template, à corriger (${constats.length})`}>
                {constats.map((constat, rang) => (
                  <li key={`${rang}-${constat.message}`} className="px-3 py-2 text-sm text-danger">
                    {constat.message}
                  </li>
                ))}
              </Section>
            )}
            {aAjouter.length > 0 && (
              <Section titre={`Dans le template, pas encore employées (${aAjouter.length})`}>
                {aAjouter.map((cle) => (
                  <li key={cle.cle} className="px-3 py-2">
                    <Cle cle={cle.cle} />
                  </li>
                ))}
                <li className="px-3 py-2">
                  <Button
                    taille="sm"
                    variante="primaire"
                    occupe={occupe}
                    onClick={() => onAjouter(aAjouter.map((cle) => cle.balise_id as number))}
                  >
                    Les ajouter
                  </Button>
                </li>
              </Section>
            )}
            {inconnues.length > 0 && (
              <Section titre={`Dans le template, à créer (${inconnues.length})`}>
                {inconnues.map((cle) => (
                  <li
                    key={cle.cle}
                    className="flex items-center justify-between gap-3 px-3 py-1.5"
                  >
                    <Cle cle={cle.cle} />
                    <Button taille="sm" variante="secondaire" onClick={() => onCreer(cle.cle)}>
                      Créer
                    </Button>
                  </li>
                ))}
              </Section>
            )}
            {absentes.length > 0 && (
              <Section titre={`Employées, absentes du template (${absentes.length})`}>
                {absentes.map((balise) => (
                  <li
                    key={balise.id}
                    className="flex items-center justify-between gap-3 px-3 py-1.5"
                  >
                    <Cle cle={balise.cle} />
                    {/* Les balises du type valent pour tous ses templates : avec plusieurs
                        templates, une balise absente de celui-ci peut servir à un autre, et la
                        retirer d'ici l'ôterait à tous. */}
                    {titre === null && (
                      <Button
                        taille="sm"
                        variante="discret"
                        disabled={occupe}
                        onClick={() => onRetirer([balise.id])}
                      >
                        Retirer
                      </Button>
                    )}
                  </li>
                ))}
              </Section>
            )}
          </div>
        )}
      </EtatRequete>
    </div>
  );
}

/**
 * Les balises du type qu'aucun de ses templates n'écrit : les seules qu'on peut retirer sans
 * en priver un template. Mêmes requêtes que les blocs (mêmes clés : une seule lecture du Drive) ;
 * tant qu'une lecture est en cours ou en erreur, on ne sait pas, et rien ne s'affiche.
 */
function EmployeesParAucun({
  ecrites,
  balisesType,
  occupe,
  onRetirer,
}: Pick<ActionsComparaison, "balisesType" | "occupe" | "onRetirer"> & {
  ecrites: Set<string> | undefined;
}) {
  if (ecrites === undefined) return null;
  const inutilisees = balisesType.filter((balise) => !ecrites.has(balise.cle));
  if (inutilisees.length === 0) return null;
  return (
    <Section titre={`Employées par aucun template (${inutilisees.length})`}>
      {inutilisees.map((balise) => (
        <li key={balise.id} className="flex items-center justify-between gap-3 px-3 py-1.5">
          <Cle cle={balise.cle} />
          <Button
            taille="sm"
            variante="discret"
            disabled={occupe}
            onClick={() => onRetirer([balise.id])}
          >
            Retirer
          </Button>
        </li>
      ))}
    </Section>
  );
}

/** Titre d'un template quand le type en a plusieurs : les contrats qui le retiennent — pour
 *  le template du type, ceux qui n'en ont pas un autre en propre. */
function titreTemplate(type: TypeDocument, { fichier, duType, contrats }: TemplateAComparer) {
  const retenu = duType
    ? TYPES_CONTRAT.filter((contrat) => {
        const propre = type.templates_contrat[contrat];
        return !propre || propre === fichier;
      })
    : contrats;
  if (retenu.length === TYPES_CONTRAT.length) return "Template pour tous les contrats";
  if (retenu.length === 0) return "Template du type, retenu pour aucun contrat";
  return `Template pour : ${retenu.map(libelleTypeContrat).join(", ")}`;
}

/**
 * Les templates du type confrontés à ses balises, chacun à son tour : le template du type, et
 * celui de chaque type de contrat qui en a un — un fichier repris pour plusieurs n'est lu
 * qu'une fois. Les balises du type valent pour tous ses templates. Le texte des notes d'une
 * présentation n'est pas lu : une balise qui n'y figure que là paraît absente. L'en-tête dit
 * la lecture en cours, puis l'heure de la dernière : chaque relecture se voit.
 */
export function ComparaisonTemplate({
  type,
  lectures,
  onFermer,
  ...actions
}: ActionsComparaison & {
  type: TypeDocument;
  /** Les lectures des templates, partagées avec l'onglet (`useLecturesTemplates`). */
  lectures: LecturesTemplates;
  onFermer: () => void;
}) {
  const templates = templatesAComparer(type);
  const plusieurs = templates.length > 1;

  return (
    <Card className="mb-4">
      <CardHeader
        titre={plusieurs ? "Comparaison avec les templates" : "Comparaison avec le template"}
        // Une relecture au résultat identique se voit quand même : l'heure change.
        description={
          <span role="status">
            {lectures.enLecture
              ? `Lecture ${plusieurs ? "des templates" : "du template"}…`
              : lectures.luA !== null && `Relu à ${formaterHeure(lectures.luA)}`}
          </span>
        }
        actions={
          <Button taille="sm" variante="discret" onClick={onFermer} aria-label="Fermer">
            <IconeCroix />
          </Button>
        }
      />
      <CardBody
        className={lectures.enLecture ? "opacity-60 transition-opacity" : "transition-opacity"}
      >
        <div className="grid gap-6" aria-busy={lectures.enLecture || undefined}>
          {plusieurs && (
            <EmployeesParAucun
              ecrites={lectures.ecrites}
              balisesType={actions.balisesType}
              occupe={actions.occupe}
              onRetirer={actions.onRetirer}
            />
          )}
          {templates.map((template) => (
            <ComparaisonUnTemplate
              key={template.fichier}
              typeId={type.id}
              // Le template du type se lit sans contrat ; un template propre, par l'un des
              // contrats qui le retiennent.
              typeContrat={template.duType ? null : template.contrats[0]}
              titre={plusieurs ? titreTemplate(type, template) : null}
              {...actions}
            />
          ))}
        </div>
      </CardBody>
    </Card>
  );
}
