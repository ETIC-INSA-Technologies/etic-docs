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

export function Field({
  libelle,
  indice,
  children,
}: {
  libelle: ReactNode;
  indice?: ReactNode;
  children: (id: string) => ReactNode;
}) {
  const id = useId();
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-muted">
        {libelle}
      </label>
      {children(id)}
      {indice && <p className="mt-1 text-xs text-muted">{indice}</p>}
    </div>
  );
}

export function Input({ className = "", ...reste }: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...reste} className={`${CONTROLE} h-9 ${className}`} />;
}

export function Select({ className = "", ...reste }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...reste} className={`${CONTROLE} h-9 ${className}`} />;
}

export function Textarea({ className = "", ...reste }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...reste} className={`${CONTROLE} py-2 font-mono ${className}`} />;
}
