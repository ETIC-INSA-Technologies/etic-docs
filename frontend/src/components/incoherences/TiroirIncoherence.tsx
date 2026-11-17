import {
  ButtonLink,
  DetailItem,
  DetailList,
  DetailSheet,
  SheetBody,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  StatusBadge,
  SubSection,
  formaterDateHeure,
} from "@etic-insa/ui";
import { ArrowRightIcon } from "lucide-react";
import { DetailsTechniques } from "../DetailsTechniques";
import { EcartIncoherence } from "./EcartIncoherence";
import { adresseEtude, libelleEtude } from "../../lib/etudes";
import type { Incoherence } from "../../types/api";

/** État d'une incohérence, du même ton partout (R7). */
export function BadgeEtatIncoherence({ incoherence }: { incoherence: Incoherence }) {
  return incoherence.levee_at ? (
    <StatusBadge ton="success">Levée</StatusBadge>
  ) : (
    <StatusBadge ton="warning">Ouverte</StatusBadge>
  );
}

function Contenu({ incoherence }: { incoherence: Incoherence }) {
  // La transaction n'est citée qu'une fois (R16) : l'écart la montre déjà quand il porte sur
  // elle (transaction supprimée, remplacée…).
  const transactionDansEcart = incoherence.comparaison.some((ligne) =>
    [ligne.hubspot, ligne.etic_docs].includes(incoherence.hubspot_deal_id),
  );
  return (
    <SheetBody>
      <SubSection titre="Écart" className="gap-3">
        <EcartIncoherence incoherence={incoherence} />
      </SubSection>

      {/* La correction se fait sur la fiche de l'étude, bloc « À traiter » : la liste y
          renvoie sans dupliquer l'action. Le seul lien vers l'étude du tiroir (R16). */}
      {incoherence.etude_id && (
        <ButtonLink
          href={adresseEtude(incoherence.etude_id)}
          variant={incoherence.levee_at ? "outline" : "default"}
          className="w-full sm:w-auto sm:self-start"
        >
          {incoherence.levee_at ? "Ouvrir l'étude" : "Traiter dans la fiche de l'étude"}
          <ArrowRightIcon data-icon="inline-end" />
        </ButtonLink>
      )}

      <DetailList className="grid-cols-2">
        <DetailItem libelle="Détectée le">{formaterDateHeure(incoherence.detectee_at)}</DetailItem>
        <DetailItem libelle="Vérifiée le">{formaterDateHeure(incoherence.verifiee_at)}</DetailItem>
        {incoherence.levee_at && (
          <DetailItem libelle="Levée le">{formaterDateHeure(incoherence.levee_at)}</DetailItem>
        )}
      </DetailList>

      {!transactionDansEcart && (
        <DetailsTechniques>
          <DetailList disposition="ligne">
            <DetailItem libelle="Transaction HubSpot">
              <span className="font-mono break-all">{incoherence.hubspot_deal_id}</span>
            </DetailItem>
          </DetailList>
        </DetailsTechniques>
      )}
    </SheetBody>
  );
}

/**
 * Détail d'une incohérence (`?incoherence=`) : l'écart côte à côte, ce qu'il faut faire, et
 * le chemin vers la fiche de l'étude où la corriger. `null` : l'incohérence n'est pas dans la
 * liste affichée ; `undefined` : la liste se charge encore.
 */
export function TiroirIncoherence({
  incoherence,
  ouvert,
  onOuvertChange,
}: {
  incoherence: Incoherence | null | undefined;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
}) {
  return (
    <DetailSheet
      element={incoherence}
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      taille="lg"
      introuvable={{
        titre: "Incohérence introuvable",
        message: "Cette incohérence n'est pas dans la liste affichée",
        description:
          "Elle a pu être levée, ou la liste a changé depuis que le lien a été copié.",
      }}
    >
      {(incoherence) => (
        <>
          <SheetHeader>
            <SheetTitle className="break-words">{incoherence.nature_libelle}</SheetTitle>
            <SheetDescription className="flex flex-wrap items-center gap-2">
              <BadgeEtatIncoherence incoherence={incoherence} />
              <span className="tabular-nums">
                {incoherence.etude_id
                  ? `Étude ${libelleEtude(incoherence.etude_numero, incoherence.etude_id)}`
                  : "Aucune étude"}
              </span>
            </SheetDescription>
          </SheetHeader>
          <Contenu incoherence={incoherence} />
        </>
      )}
    </DetailSheet>
  );
}
