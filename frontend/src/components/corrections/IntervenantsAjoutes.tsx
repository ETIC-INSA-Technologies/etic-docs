import { Alert, AlertDescription } from "@etic-insa/ui";

/**
 * Les intervenants servis depuis l'ouverture de la correction (ajoutés dans HubSpot entre-temps,
 * la répartition les a reçus) : une ligne dit d'y saisir leur part. Rien s'il n'y en a pas.
 */
export function IntervenantsAjoutes({
  intervenants,
  ouverture,
  className,
}: {
  /** Les intervenants servis maintenant. */
  intervenants: readonly string[];
  /** Ceux servis à l'ouverture de la correction. */
  ouverture: readonly string[];
  className?: string;
}) {
  const ajoutes = intervenants.filter((contact) => !ouverture.includes(contact));
  if (ajoutes.length === 0) return null;
  return (
    <Alert variant="warning" role="status" className={className}>
      <AlertDescription>
        {ajoutes.length === 1
          ? "Un intervenant a été ajouté à la transaction\xa0: saisissez sa part des JEH."
          : "Des intervenants ont été ajoutés à la transaction\xa0: saisissez leur part des JEH."}
      </AlertDescription>
    </Alert>
  );
}
