import {
  CodeBlock,
  DetailItem,
  DetailList,
  StatusBadge,
  type StatusTon,
  SubSection,
  formaterDateHeure,
} from "@etic-insa/ui";
import type { ErreurJournal, NiveauErreur } from "../../types/api";
import { ValeurAbsente } from "../ValeurAbsente";

const TONS_NIVEAU: Record<NiveauErreur, StatusTon> = {
  warning: "warning",
  error: "destructive",
  critical: "destructive",
};

/** La gravité d'une erreur, en badge d'état. */
export function BadgeNiveau({ erreur }: { erreur: ErreurJournal }) {
  return <StatusBadge ton={TONS_NIVEAU[erreur.niveau]}>{erreur.niveau_libelle}</StatusBadge>;
}

/**
 * Détail d'une erreur du journal, sous sa ligne dépliée : son message entier, où, combien de
 * fois, puis le contexte et la trace de sa dernière occurrence, et son origine dans le code.
 */
export function DetailErreur({ erreur }: { erreur: ErreurJournal }) {
  return (
    <div className="flex flex-col gap-6 py-2">
      {/* Tronqué dans la ligne : ici en entier, coupé n'importe où (une URL n'a pas d'espace). */}
      <p className="text-sm font-medium [overflow-wrap:anywhere]">{erreur.message}</p>
      <DetailList>
        <DetailItem libelle="Gravité">
          <BadgeNiveau erreur={erreur} />
        </DetailItem>
        <DetailItem libelle="Domaine">{erreur.domaine_libelle}</DetailItem>
        <DetailItem libelle="Service">{erreur.service_libelle ?? <ValeurAbsente />}</DetailItem>
        <DetailItem libelle="Occurrences">
          <span className="tabular-nums">{erreur.occurrences}</span>
        </DetailItem>
        <DetailItem libelle="Première occurrence">
          {formaterDateHeure(erreur.premiere_occurrence)}
        </DetailItem>
        <DetailItem libelle="Dernière occurrence">
          {formaterDateHeure(erreur.derniere_occurrence)}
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
