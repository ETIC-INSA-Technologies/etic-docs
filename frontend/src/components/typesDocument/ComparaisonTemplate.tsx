import { useBalisesTemplate } from "../../hooks/useTypesDocument";
import type { Balise } from "../../types/api";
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

/**
 * Le template du type confronté à ses balises : ce que le template écrit et que le type
 * n'emploie pas encore (à ajouter d'un geste, ou à créer s'il n'existe pas au référentiel), et
 * ce que le type emploie sans que le texte du template le porte. Le texte des notes d'une
 * présentation n'est pas lu : une balise qui n'y figure que là paraît absente.
 */
export function ComparaisonTemplate({
  typeId,
  balisesType,
  occupe,
  onAjouter,
  onRetirer,
  onCreer,
  onFermer,
}: {
  typeId: number;
  balisesType: readonly Balise[];
  occupe: boolean;
  onAjouter: (ids: number[]) => void;
  onRetirer: (ids: number[]) => void;
  onCreer: (cle: string) => void;
  onFermer: () => void;
}) {
  const lecture = useBalisesTemplate(typeId);
  // Le texte du template ne change pas quand on ajoute une balise : il n'est lu qu'une fois,
  // et la confrontation à la sélection du type se refait ici, à chaque changement.
  const cles = lecture.data?.cles ?? [];
  const employees = new Set(balisesType.map((balise) => balise.id));
  const aAjouter = cles.filter((cle) => cle.balise_id !== null && !employees.has(cle.balise_id));
  const inconnues = cles.filter((cle) => cle.balise_id === null);
  const ecrites = new Set(cles.map((cle) => cle.cle));
  const absentes = lecture.data ? balisesType.filter((balise) => !ecrites.has(balise.cle)) : [];
  const aJour = aAjouter.length === 0 && inconnues.length === 0 && absentes.length === 0;

  return (
    <Card className="mb-4">
      <CardHeader
        titre="Comparaison avec le template"
        actions={
          <Button taille="sm" variante="discret" onClick={onFermer} aria-label="Fermer">
            <IconeCroix />
          </Button>
        }
      />
      <CardBody>
        <EtatRequete
          chargement={lecture.isPending}
          erreur={lecture.error}
          onReessayer={() => void lecture.refetch()}
          lignesSquelette={3}
        >
          {aJour ? (
            <p role="status" className="text-sm text-ok">
              Le template et les balises du type concordent ({cles.length} balise
              {cles.length > 1 ? "s" : ""}).
            </p>
          ) : (
            <div className="grid gap-4">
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
              )}
            </div>
          )}
        </EtatRequete>
      </CardBody>
    </Card>
  );
}
