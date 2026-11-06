import { ConfirmDialog, QueryBoundary, Skeleton } from "@etic-insa/ui";
import { useActionSignature, useApercuSignature } from "../../hooks/useDocuments";
import type { ActionSignature, ApercuSignature, Document } from "../../types/api";
import { TEXTES_SIGNATURE } from "./presentation";
import { RecapDocument } from "./RecapDocument";

/** Les signataires de l'aperçu, dans l'ordre de signature : nom et e-mail, ou ce qui manque. */
function SignatairesPrevus({ apercu }: { apercu: ApercuSignature }) {
  const signataires = [...apercu.signataires].sort((a, b) => a.ordre - b.ordre);
  return (
    <ol aria-label="Signataires" className="flex flex-col divide-y rounded-lg border">
      {signataires.map((signataire) => (
        <li key={signataire.role} className="flex flex-col gap-0.5 px-3 py-2 text-sm">
          <span className="font-medium">
            {signataire.ordre}. {signataire.role_libelle}
          </span>
          {signataire.refus ? (
            <span className="text-destructive">{signataire.refus}</span>
          ) : (
            <span className="break-words text-muted-foreground">
              {signataire.nom}
              {signataire.email && <> · {signataire.email}</>}
            </span>
          )}
        </li>
      ))}
    </ol>
  );
}

/**
 * SIG-04, SIG-08 — confirmation d'une action de signature électronique : envoi, relance ou
 * annulation. L'échec s'affiche dans le dialogue, qui reste ouvert ; la liste est relue dans
 * les deux cas (un refus peut dire que le prestataire a clos l'envoi).
 *
 * L'envoi lit d'abord ses signataires (SIG-02), dans l'ordre où ils signeront, et reste
 * verrouillé tant que le serveur ne dit pas l'aperçu `envoyable`. L'emplacement des signatures
 * dans le PDF n'est contrôlé qu'à l'envoi : son refus arrive alors ici.
 */
export function DialogueSignature({
  document,
  action,
  ouvert,
  onOuvertChange,
  onReussite,
}: {
  document: Document;
  action: ActionSignature;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  onReussite: (message: string) => void;
}) {
  const textes = TEXTES_SIGNATURE[action];
  const envoi = action === "envoyer";
  const apercu = useApercuSignature(document.id, ouvert && envoi);
  const mutation = useActionSignature();

  function verrou(): string | undefined {
    if (!envoi) return undefined;
    if (apercu.isPending) return "Lecture des signataires en cours.";
    if (apercu.isError) return "Les signataires n'ont pas pu être lus.";
    if (!apercu.data.envoyable) {
      return "L'envoi n'est pas possible tant que ce qui est indiqué ci-dessus n'est pas corrigé.";
    }
    return undefined;
  }

  async function confirmer() {
    await mutation.mutateAsync({ id: document.id, action });
    onReussite(textes.reussite(document.nom_fichier));
  }

  return (
    <ConfirmDialog
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      titre={textes.libelle}
      description={textes.explication}
      destructif={action === "annuler"}
      taille="md"
      libelleConfirmer={textes.confirmer}
      // « Annuler » à côté de « Annuler l'envoi » prêterait à confusion.
      libelleAnnuler={action === "annuler" ? "Garder l'envoi" : "Annuler"}
      verrou={verrou()}
      onConfirmer={confirmer}
    >
      <div className="flex flex-col gap-4">
        <RecapDocument document={document} />
        {envoi && (
          <QueryBoundary requete={apercu} squelette={<Skeleton className="h-16 w-full" />}>
            {(donnees) => <SignatairesPrevus apercu={donnees} />}
          </QueryBoundary>
        )}
      </div>
    </ConfirmDialog>
  );
}
