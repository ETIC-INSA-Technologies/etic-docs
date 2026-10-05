import type { ButtonHTMLAttributes, ReactNode } from "react";

type Variante = "primaire" | "secondaire" | "discret" | "danger";
type Taille = "sm" | "md";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variante?: Variante;
  taille?: Taille;
  /** Affiche un état occupé et neutralise le clic — un bouton ne doit jamais
   *  pouvoir déclencher deux fois la même mutation. */
  occupe?: boolean;
  children?: ReactNode;
}

const BASE =
  "inline-flex items-center justify-center gap-2 rounded-md border font-medium transition " +
  "disabled:cursor-not-allowed disabled:opacity-50";

// `bg-accent` provient du thème Tailwind (src/index.css) : c'est le seul point
// de définition de l'orange HubSpot (CHA-01). Le survol est une dérivée
// calculée, jamais une seconde valeur hexadécimale. Texte ENCRE et non blanc :
// le blanc sur cet orange plafonne à 2,6:1, l'encre atteint 6,9:1 (WCAG AA).
const VARIANTES: Record<Variante, string> = {
  primaire: "border-transparent bg-accent text-ink hover:brightness-95 active:brightness-90",
  secondaire: "border-line bg-surface text-ink hover:bg-canvas",
  discret: "border-transparent bg-transparent text-muted hover:bg-canvas hover:text-ink",
  // Action destructrice : blanc sur `danger` atteint 6,5:1.
  danger: "border-transparent bg-danger text-white hover:brightness-95 active:brightness-90",
};

const TAILLES: Record<Taille, string> = {
  sm: "h-8 px-3 text-sm",
  md: "h-10 px-4 text-sm",
};

export function Button({
  variante = "secondaire",
  taille = "md",
  occupe = false,
  disabled,
  className = "",
  children,
  ...reste
}: ButtonProps) {
  return (
    <button
      type="button"
      {...reste}
      disabled={disabled || occupe}
      aria-busy={occupe || undefined}
      className={`${BASE} ${VARIANTES[variante]} ${TAILLES[taille]} ${className}`}
    >
      {occupe && (
        <span
          aria-hidden="true"
          className="size-3.5 animate-spin rounded-full border-2 border-current border-t-transparent"
        />
      )}
      {children}
    </button>
  );
}
