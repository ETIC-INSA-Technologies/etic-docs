import { useId } from "react";
import type {
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from "react";

const CONTROLE =
  "w-full rounded-md border border-line bg-surface px-3 text-sm text-ink " +
  "placeholder:text-muted focus:border-accent disabled:bg-canvas disabled:text-muted";

// Hauteur commune aux contrôles d'une ligne de formulaire (Input, Select).
// Une seule valeur : un contrôle d'une autre hauteur casserait
// l'alignement de toute la ligne.
const HAUTEUR_CONTROLE = "h-9";

// Étiquette d'un Field.
const ETIQUETTE = "mb-1 block text-xs font-medium text-muted";

export function Field({
  libelle,
  indice,
  invisible = false,
  children,
}: {
  libelle: ReactNode;
  indice?: ReactNode;
  /** Étiquette réservée aux technologies d'assistance : pour un filtre en ligne dont le
   *  `placeholder` dit déjà tout à l'écran. */
  invisible?: boolean;
  children: (id: string) => ReactNode;
}) {
  const id = useId();
  return (
    <div className="min-w-0">
      <label htmlFor={id} className={invisible ? "sr-only" : ETIQUETTE}>
        {libelle}
      </label>
      {children(id)}
      {indice && <p className="mt-1 text-xs text-muted">{indice}</p>}
    </div>
  );
}

export function Input({ className = "", ...reste }: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...reste} className={`${CONTROLE} ${HAUTEUR_CONTROLE} ${className}`} />;
}

export function Select({ className = "", ...reste }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...reste} className={`${CONTROLE} ${HAUTEUR_CONTROLE} ${className}`} />;
}

export function Textarea({ className = "", ...reste }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...reste} className={`${CONTROLE} py-2 font-mono ${className}`} />;
}
