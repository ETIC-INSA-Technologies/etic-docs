import {
  DetailItem,
  DetailList,
  DetailSheet,
  SheetBody,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  formaterDateHeure,
  CodeBlock,
} from "@etic-insa/ui";
import type { EvenementAudit } from "../../types/api";
import { DetailsTechniques } from "../DetailsTechniques";
import { Acteur, Cible, LibelleIdentifiant } from "./presentation";

function Contenu({ evenement }: { evenement: EvenementAudit }) {
  const aDesDetails = evenement.details !== null && evenement.details !== undefined;
  return (
    <SheetBody>
      <DetailList>
        <DetailItem libelle="Auteur">
          <Acteur evenement={evenement} />
        </DetailItem>
        <DetailItem libelle="Cible">
          <Cible evenement={evenement} />
        </DetailItem>
      </DetailList>

      {/* Ce qui ne sert qu'au dépannage (R11, R17) : les identifiants que demandent les
          filtres du journal, la corrélation de la requête, et le contexte enregistré —
          valeurs sensibles déjà caviardées par le serveur (NFR-04). */}
      <DetailsTechniques defautOuvert>
        <DetailList disposition="ligne">
          {evenement.acteur_id && (
            <DetailItem libelle={<LibelleIdentifiant quoi="acteur" />}>
              <span className="font-mono break-all">{evenement.acteur_id}</span>
            </DetailItem>
          )}
          <DetailItem libelle={<LibelleIdentifiant quoi="cible" />}>
            <span className="font-mono break-all">{evenement.cible_id}</span>
          </DetailItem>
          {evenement.correlation_id && (
            <DetailItem libelle={<LibelleIdentifiant quoi="correlation" />}>
              <span className="font-mono break-all">{evenement.correlation_id}</span>
            </DetailItem>
          )}
        </DetailList>
        {aDesDetails && <CodeBlock valeur={evenement.details} className="max-h-96" />}
      </DetailsTechniques>
    </SheetBody>
  );
}

/**
 * Détail d'un événement du journal (`?evenement=`), en lecture seule : qui, sur quoi, et, sous
 * « Détails techniques », le contexte enregistré. `null` : l'événement n'est pas dans la page affichée ;
 * `undefined` : elle se charge encore.
 */
export function TiroirEvenement({
  evenement,
  ouvert,
  onOuvertChange,
}: {
  evenement: EvenementAudit | null | undefined;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
}) {
  return (
    <DetailSheet
      element={evenement}
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      taille="lg"
      introuvable={{
        titre: "Événement introuvable",
        message: "Cet événement n'est pas dans la page affichée",
        description: "Retrouvez-le par les filtres du journal.",
      }}
    >
      {(evenement) => (
        <>
          <SheetHeader>
            <SheetTitle className="break-words">{evenement.action_libelle}</SheetTitle>
            <SheetDescription>{formaterDateHeure(evenement.horodatage)}</SheetDescription>
          </SheetHeader>
          <Contenu evenement={evenement} />
        </>
      )}
    </DetailSheet>
  );
}
