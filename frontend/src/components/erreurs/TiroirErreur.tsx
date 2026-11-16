import {
  Button,
  CodeBlock,
  CopyButton,
  DetailItem,
  DetailList,
  DetailSheet,
  ErrorBanner,
  SheetBody,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
  StatusBadge,
  type StatusTon,
  SubSection,
  formaterDateHeure,
} from "@etic-insa/ui";
import type { ErreurJournal, NiveauErreur } from "../../types/api";
import { DetailsTechniques } from "../DetailsTechniques";

const TONS_NIVEAU: Record<NiveauErreur, StatusTon> = {
  warning: "warning",
  error: "destructive",
  critical: "destructive",
};

/**
 * L'erreur en brut, comme une ligne de journal de conteneur : horodatage, niveau, logger,
 * message, puis les champs en `clé=valeur`, le contexte en JSON et la trace telle quelle.
 * Tout ce que le tiroir montre, détails techniques compris, déjà masqué par le serveur.
 */
function texteBrutErreur(erreur: ErreurJournal): string {
  const champs = {
    source: erreur.source,
    domaine: erreur.domaine,
    service: erreur.service,
    code: erreur.code,
    correlation_id: erreur.correlation_id,
    occurrences: erreur.occurrences,
    premiere_occurrence: erreur.premiere_occurrence,
  };
  const lignes = [
    `${erreur.derniere_occurrence} ${erreur.niveau.toUpperCase()} ${erreur.logger} ` +
      erreur.message,
    Object.entries(champs)
      .filter(([, valeur]) => valeur !== null && valeur !== undefined)
      .map(([cle, valeur]) => `${cle}=${valeur}`)
      .join(" "),
  ];
  if (erreur.details) lignes.push(JSON.stringify(erreur.details));
  if (erreur.trace) lignes.push(erreur.trace);
  return lignes.join("\n");
}

/** La gravité d'une erreur, en badge d'état. */
export function BadgeNiveau({ erreur }: { erreur: ErreurJournal }) {
  return <StatusBadge ton={TONS_NIVEAU[erreur.niveau]}>{erreur.niveau_libelle}</StatusBadge>;
}

function Contenu({ erreur }: { erreur: ErreurJournal }) {
  return (
    <div className="flex flex-col gap-6">
      <DetailList>
        <DetailItem libelle="Gravité">
          <BadgeNiveau erreur={erreur} />
        </DetailItem>
        <DetailItem libelle="Domaine">{erreur.domaine_libelle}</DetailItem>
        <DetailItem libelle="Service">{erreur.service_libelle}</DetailItem>
        <DetailItem libelle="Occurrences">
          <span className="tabular-nums">{erreur.occurrences}</span>
        </DetailItem>
        <DetailItem libelle="Première occurrence">
          {formaterDateHeure(erreur.premiere_occurrence)}
        </DetailItem>
        {erreur.traitee_le && (
          <DetailItem libelle="Traitée le">{formaterDateHeure(erreur.traitee_le)}</DetailItem>
        )}
      </DetailList>

      {/* Contexte et trace de la dernière occurrence, déjà masqués par le serveur : c'est ce
          qu'on vient lire ici pour dépanner. */}
      <SubSection titre="Contexte">
        {erreur.details ? (
          <CodeBlock valeur={erreur.details} className="max-h-60" />
        ) : (
          <p className="text-sm text-muted-foreground">Aucun contexte.</p>
        )}
      </SubSection>
      {erreur.trace && (
        <SubSection titre="Trace">
          <CodeBlock valeur={erreur.trace} className="max-h-80" />
        </SubSection>
      )}

      <DetailsTechniques>
        <DetailList disposition="ligne">
          <DetailItem libelle="Origine">
            <span className="font-mono break-all">
              {erreur.logger}
              {erreur.source ? ` · ${erreur.source}` : ""}
            </span>
          </DetailItem>
          {erreur.code && (
            <DetailItem libelle="Code">
              <span className="font-mono break-all">{erreur.code}</span>
            </DetailItem>
          )}
          {erreur.correlation_id && (
            <DetailItem libelle="Corrélation">
              <span className="font-mono break-all">{erreur.correlation_id}</span>
            </DetailItem>
          )}
          {erreur.traitee_par && (
            <DetailItem libelle="Traitée par">
              <span className="font-mono break-all">{erreur.traitee_par}</span>
            </DetailItem>
          )}
        </DetailList>
      </DetailsTechniques>
    </div>
  );
}

/**
 * Détail d'une erreur du journal (`?erreur=`) : où, combien de fois, puis le contexte et la
 * trace de la dernière occurrence ; au pied, sa copie en brut et, tant qu'elle est
 * ouverte, « Marquer traitée ».
 * `null` : l'erreur n'est pas dans la page affichée ; `undefined` : elle se charge encore.
 */
export function TiroirErreur({
  erreur,
  ouvert,
  onOuvertChange,
  marquage,
  onMarquer,
}: {
  erreur: ErreurJournal | null | undefined;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  /** Le marquage de CETTE erreur : en cours, ou refusé. */
  marquage: { enCours: boolean; erreur: unknown };
  onMarquer: (erreur: ErreurJournal) => void;
}) {
  return (
    <DetailSheet
      element={erreur}
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      taille="xl"
      introuvable={{
        titre: "Erreur introuvable",
        message: "Cette erreur n'est pas dans la page affichée",
        description: "Retrouvez-la par les filtres du journal des erreurs.",
      }}
    >
      {(erreur) => (
        <>
          <SheetHeader>
            <SheetTitle className="break-words">{erreur.message}</SheetTitle>
            <SheetDescription>
              Dernière occurrence le {formaterDateHeure(erreur.derniere_occurrence)}
            </SheetDescription>
          </SheetHeader>
          <SheetBody className="gap-4">
            <ErrorBanner erreur={marquage.erreur} />
            <Contenu erreur={erreur} />
          </SheetBody>
          <SheetFooter className="flex-row justify-between border-t">
            <CopyButton
              valeur={texteBrutErreur(erreur)}
              libelle="Copier l'erreur"
              size="icon"
            />
            {!erreur.traitee_le && (
              <Button enCours={marquage.enCours} onClick={() => onMarquer(erreur)}>
                Marquer traitée
              </Button>
            )}
          </SheetFooter>
        </>
      )}
    </DetailSheet>
  );
}
