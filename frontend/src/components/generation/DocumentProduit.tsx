import { useExporterPdf } from "../../hooks/useGeneration";
import type { AvertissementGeneration, Document } from "../../types/api";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { Card, CardBody, CardHeader } from "../Card";
import { ErrorState } from "../ErrorState";
import { LienExterne } from "../LienExterne";

/**
 * GEN-03, GEN-05 — le document produit, et son export PDF.
 *
 * L'export est **à la demande** : le document Google reste éditable, et c'est une fois relu
 * qu'un PDF a un sens. Un second export remplace le précédent, dont le fichier part à la
 * corbeille du Drive — d'où un bouton qui reste disponible, et non un export qui disparaît
 * après le premier clic.
 *
 * Le document produit n'est **pas** recopié dans un état local : l'export rend le document mis
 * à jour, et `onExporte` le remonte là où il est déjà stocké. Une copie locale restait sur le
 * premier résultat quand une seconde génération suivait sans démontage du composant — la fiche
 * montrait alors un lien Drive vers le fichier que le remplacement venait de mettre à la
 * corbeille.
 */
export function DocumentProduit({
  document: courant,
  avertissements = [],
  onExporte,
}: {
  document: Document;
  /** Ce que la génération laisse à reprendre à la main (GEN-12) : une diapositive dont le
   *  texte déborde de son cadre. Les messages, rédigés par le serveur, s'affichent tels quels. */
  avertissements?: AvertissementGeneration[];
  onExporte: (document: Document) => void;
}) {
  const pdf = useExporterPdf();

  return (
    <Card>
      <CardHeader
        titre="Document généré"
        actions={<Badge ton="ok">{courant.statut_libelle}</Badge>}
      />
      <CardBody className="space-y-3">
        <p className="text-sm">
          {courant.lien_drive ? (
            <LienExterne href={courant.lien_drive} className="font-medium">
              {courant.nom_fichier}
            </LienExterne>
          ) : (
            <span className="font-medium text-ink">{courant.nom_fichier}</span>
          )}
        </p>

        {avertissements.length > 0 && (
          <ul
            role="status"
            className="space-y-1 rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-sm text-ink"
          >
            {avertissements.map((avertissement) => (
              <li key={avertissement.message}>{avertissement.message}</li>
            ))}
          </ul>
        )}

        <div className="flex flex-wrap items-center gap-3">
          <Button
            taille="sm"
            variante="secondaire"
            occupe={pdf.isPending}
            onClick={() => pdf.mutate(courant.id, { onSuccess: onExporte })}
          >
            {courant.lien_pdf ? "Réexporter en PDF" : "Exporter en PDF"}
          </Button>
          {courant.lien_pdf && (
            <LienExterne href={courant.lien_pdf} className="text-sm">
              Ouvrir le PDF
            </LienExterne>
          )}
        </div>

        {pdf.error && <ErrorState erreur={pdf.error} compact />}
      </CardBody>
    </Card>
  );
}
