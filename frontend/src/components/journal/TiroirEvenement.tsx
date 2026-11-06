import {
  DetailItem,
  DetailList,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  formaterDateHeure,
} from "@etic-insa/ui";
import type { EvenementAudit } from "../../types/api";
import { BlocJson } from "../BlocJson";
import { DetailsTechniques } from "../DetailsTechniques";
import { CorpsTiroir, Tiroir } from "../Tiroir";
import { Acteur, Cible } from "./presentation";

function Contenu({ evenement }: { evenement: EvenementAudit }) {
  const aDesDetails = evenement.details !== null && evenement.details !== undefined;
  return (
    <CorpsTiroir>
      <DetailList>
        <DetailItem libelle="Acteur">
          <Acteur evenement={evenement} />
        </DetailItem>
        <DetailItem libelle="Cible">
          <Cible evenement={evenement} />
        </DetailItem>
      </DetailList>

      {/* Ce qui ne sert qu'au dépannage (R11, R17) : les identifiants que demandent les
          filtres du journal, la corrélation de la requête, et le contexte enregistré —
          valeurs sensibles déjà caviardées par le serveur (NFR-04). */}
      <DetailsTechniques>
        <DetailList disposition="ligne">
          {evenement.acteur_id && (
            <DetailItem libelle="Identifiant de l'acteur">
              <span className="font-mono break-all">{evenement.acteur_id}</span>
            </DetailItem>
          )}
          <DetailItem libelle="Identifiant de la cible">
            <span className="font-mono break-all">{evenement.cible_id}</span>
          </DetailItem>
          {evenement.correlation_id && (
            <DetailItem libelle="Corrélation">
              <span className="font-mono break-all">{evenement.correlation_id}</span>
            </DetailItem>
          )}
        </DetailList>
        {aDesDetails && <BlocJson valeur={evenement.details} className="max-h-96" />}
      </DetailsTechniques>
    </CorpsTiroir>
  );
}

/**
 * Détail d'un événement du journal (`?evenement=`), en lecture seule : qui, sur quoi, et, replié,
 * le contexte enregistré. `null` : l'événement n'est pas dans la page affichée ;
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
    <Tiroir
      element={evenement}
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      largeur="lg"
      absent={{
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
    </Tiroir>
  );
}
