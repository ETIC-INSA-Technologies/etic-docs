import type { ErreurApi } from "@etic-insa/auth";
import { Button } from "../Button";
import { ErrorState } from "../ErrorState";

/**
 * Pied d'un formulaire de la page d'un type : l'erreur qui ne vise aucun champ, « Enregistrer »
 * tant que quelque chose a changé, « Annuler » pour revenir à ce qui est enregistré, et
 * « Enregistré » une fois la saisie partie.
 */
export function BarreEnregistrement({
  modifie,
  incomplet = false,
  mutation,
  erreur,
  onEnregistrer,
  onAnnuler,
}: {
  modifie: boolean;
  /** Modifié mais pas encore enregistrable (champ requis vide…). */
  incomplet?: boolean;
  mutation: { isPending: boolean; isSuccess: boolean };
  /** Erreur à afficher en bandeau — `null` quand elle est déjà sous le champ qu'elle vise. */
  erreur: ErreurApi | null;
  onEnregistrer: () => void;
  onAnnuler: () => void;
}) {
  return (
    <>
      {erreur && <ErrorState erreur={erreur} compact />}
      <div className="flex items-center gap-2">
        <Button
          variante="primaire"
          disabled={!modifie || incomplet}
          occupe={mutation.isPending}
          onClick={onEnregistrer}
        >
          Enregistrer
        </Button>
        {modifie && (
          <Button variante="discret" onClick={onAnnuler}>
            Annuler
          </Button>
        )}
        {mutation.isSuccess && !modifie && (
          <span role="status" className="text-sm text-ok">
            Enregistré
          </span>
        )}
      </div>
    </>
  );
}
