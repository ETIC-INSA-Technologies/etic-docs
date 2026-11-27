import {
  ButtonLink,
  CodeBlock,
  DetailItem,
  DetailList,
  EmptyValue,
  StatusBadge,
  type StatusTon,
  SubSection,
  formaterDateHeure,
} from "@etic-insa/ui";
import { useAudit } from "../../hooks/useAudit";
import { Acteur, Cible } from "../journal/presentation";
import type { ErreurJournal, NiveauErreur } from "../../types/api";

const TONS_NIVEAU: Record<NiveauErreur, StatusTon> = {
  info: "info",
  warning: "warning",
  error: "destructive",
  critical: "destructive",
};

/** La gravité d'une erreur, en badge d'état. */
export function BadgeNiveau({ erreur }: { erreur: ErreurJournal }) {
  return <StatusBadge ton={TONS_NIVEAU[erreur.niveau]}>{erreur.niveau_libelle}</StatusBadge>;
}

/** Les cinq événements du journal au plus : de quoi nommer l'action, sans recopier le journal. */
const EVENEMENTS_AFFICHES = 5;

/**
 * L'action à l'origine de l'erreur : les événements du journal portant la même corrélation que
 * la requête (action, cible, acteur, date). Un confort de lecture : sans événement, en cours de
 * lecture ou en échec, rien ne s'affiche.
 */
function JournalCorrelation({ correlationId }: { correlationId: string }) {
  const evenements = useAudit({ correlation_id: correlationId, limit: EVENEMENTS_AFFICHES });
  const items = evenements.data?.items ?? [];
  if (items.length === 0) return null;
  const total = evenements.data?.total ?? items.length;
  return (
    <SubSection titre="Journal">
      <ul className="flex flex-col gap-2 text-sm">
        {items.map((evenement) => (
          <li key={evenement.id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="font-medium">{evenement.action_libelle}</span>
            <Cible evenement={evenement} />
            <Acteur evenement={evenement} />
            <span className="whitespace-nowrap text-muted-foreground tabular-nums">
              {formaterDateHeure(evenement.horodatage)}
            </span>
          </li>
        ))}
      </ul>
      {total > items.length && (
        <ButtonLink
          href={`/audit?correlation_id=${encodeURIComponent(correlationId)}`}
          variant="link"
          size="inline"
        >
          Voir dans le journal
        </ButtonLink>
      )}
    </SubSection>
  );
}

/**
 * Détail d'une erreur du journal, sous sa ligne dépliée (le message entier est dans la ligne) :
 * ce que le tableau ne montre pas (colonnes masquées), l'action à l'origine, le contexte et la
 * trace de la dernière occurrence, et l'origine dans le code.
 */
export function DetailErreur({
  erreur,
  visibilite,
}: {
  erreur: ErreurJournal;
  /** Colonnes du tableau à l'écran, par identifiant : le champ de l'erreur qu'elles montrent. */
  visibilite: Readonly<Record<string, boolean>>;
}) {
  const masquee = (colonne: keyof ErreurJournal) => visibilite[colonne] === false;
  const champs = [
    masquee("niveau") && (
      <DetailItem key="niveau" libelle="Gravité">
        <BadgeNiveau erreur={erreur} />
      </DetailItem>
    ),
    masquee("domaine") && (
      <DetailItem key="domaine" libelle="Domaine">
        {erreur.domaine_libelle}
      </DetailItem>
    ),
    masquee("service") && (
      <DetailItem key="service" libelle="Service">
        {erreur.service_libelle ?? <EmptyValue />}
      </DetailItem>
    ),
    masquee("occurrences") && (
      <DetailItem key="occurrences" libelle="Occurrences">
        <span className="tabular-nums">{erreur.occurrences}</span>
      </DetailItem>
    ),
    masquee("premiere_occurrence") && (
      <DetailItem key="premiere" libelle="Première occurrence">
        {formaterDateHeure(erreur.premiere_occurrence)}
      </DetailItem>
    ),
    masquee("derniere_occurrence") && (
      <DetailItem key="derniere" libelle="Dernière occurrence">
        {formaterDateHeure(erreur.derniere_occurrence)}
      </DetailItem>
    ),
    masquee("traitee_le") && erreur.traitee_le && (
      <DetailItem key="traitee" libelle="Traitée le">
        {formaterDateHeure(erreur.traitee_le)}
      </DetailItem>
    ),
  ].filter(Boolean);
  return (
    <div className="flex flex-col gap-6 py-2">
      {champs.length > 0 && <DetailList>{champs}</DetailList>}

      {erreur.correlation_id && <JournalCorrelation correlationId={erreur.correlation_id} />}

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
    </div>
  );
}
