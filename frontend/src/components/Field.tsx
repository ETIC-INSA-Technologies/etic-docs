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

// Hauteur commune aux contrôles d'une ligne de formulaire (Input, Select,
// FieldAction). Une seule valeur : un contrôle d'une autre hauteur casserait
// l'alignement de toute la ligne.
const HAUTEUR_CONTROLE = "h-9";

// Étiquette d'un Field. FieldAction reprend exactement ces classes pour
// réserver la même hauteur au-dessus de son contenu.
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

/** Emplacement d'action (bouton « Réinitialiser », etc.) dans une ligne de
 *  Field. Réserve la hauteur de l'étiquette puis aligne son contenu sur la
 *  hauteur des contrôles : le bouton se cale ainsi sur les champs voisins et
 *  non sur le bas de la cellule, qui varie avec la présence d'un indice. */
export function FieldAction({ children }: { children: ReactNode }) {
  return (
    <div className="min-w-0">
      <span aria-hidden="true" className={ETIQUETTE}>
        &nbsp;
      </span>
      <div className={`flex items-stretch gap-2 *:h-full ${HAUTEUR_CONTROLE}`}>{children}</div>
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
