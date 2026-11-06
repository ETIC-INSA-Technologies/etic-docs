import {
  Alert,
  AlertDescription,
  ErrorBanner,
  SectionCard,
  StatusBadge,
  TooltipButton,
} from "@etic-insa/ui";
import type { ReactNode } from "react";
import { useExporterPdf } from "../../hooks/useGeneration";
import type { AvertissementGeneration, Document } from "../../types/api";
import { LienExterne } from "../LienExterne";

/**
 * GEN-03, GEN-05 — le document produit, et son export PDF : le résultat de la génération,
 * sur la page où elle a été lancée.
 *
 * L'export est **à la demande** : le document Google reste éditable, et c'est une fois relu
 * qu'un PDF a un sens. Un second export remplace le précédent, dont le fichier part à la
 * corbeille du Drive — d'où un bouton qui reste disponible.
 *
 * Le document produit n'est **pas** recopié dans un état local : l'export rend le document mis
 * à jour, et `onExporte` le remonte là où il est déjà stocké.
 */
export function DocumentProduit({
  document: courant,
  avertissements = [],
  onExporte,
  actions,
}: {
  document: Document;
  /** Ce que la génération laisse à reprendre à la main (GEN-12) : une diapositive dont le
   *  texte déborde de son cadre. Les messages, rédigés par le serveur, s'affichent tels quels. */
  avertissements?: AvertissementGeneration[];
  onExporte: (document: Document) => void;
  /** Suites proposées par la page (retour aux documents, nouveau document). */
  actions?: ReactNode;
}) {
  const pdf = useExporterPdf();

  return (
    <SectionCard
      titre="Document généré"
      actions={<StatusBadge ton="neutral">{courant.statut_libelle}</StatusBadge>}
    >
      <div className="flex flex-col gap-4">
        <p className="text-sm">
          {courant.lien_drive ? (
            <LienExterne href={courant.lien_drive}>{courant.nom_fichier}</LienExterne>
          ) : (
            <span className="font-medium">{courant.nom_fichier}</span>
          )}
        </p>

        {avertissements.length > 0 && (
          <Alert variant="warning">
            <AlertDescription>
              <ul className="flex flex-col gap-1">
                {avertissements.map((avertissement) => (
                  <li key={avertissement.message}>{avertissement.message}</li>
                ))}
              </ul>
            </AlertDescription>
          </Alert>
        )}

        <div className="flex flex-wrap items-center gap-3">
          <TooltipButton
            variant="outline"
            enCours={pdf.isPending}
            infobulle={courant.lien_pdf ? "Remplace le PDF précédent." : undefined}
            onClick={() => pdf.mutate(courant.id, { onSuccess: onExporte })}
          >
            Exporter en PDF
          </TooltipButton>
          {courant.lien_pdf && (
            <LienExterne href={courant.lien_pdf}>Ouvrir le PDF</LienExterne>
          )}
        </div>

        {pdf.error ? <ErrorBanner erreur={pdf.error} /> : null}
        {actions && <div className="flex flex-wrap gap-2 border-t pt-4">{actions}</div>}
      </div>
    </SectionCard>
  );
}
