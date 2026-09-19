/** Icônes en SVG inline, à trait : pas de bibliothèque d'icônes pour trois pictogrammes. */

interface IconeProps {
  taille?: number;
  className?: string;
}

function Trait({
  taille,
  className,
  children,
}: IconeProps & { taille: number; children: React.ReactNode }) {
  return (
    <svg
      className={className}
      width={taille}
      height={taille}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

/** Chevron pointant à droite ; une rotation CSS le fait pointer vers le bas. */
export function IconeChevron({ taille = 16, className }: IconeProps) {
  return (
    <Trait taille={taille} className={className}>
      <path d="m9 18 6-6-6-6" />
    </Trait>
  );
}

/** Poignée de glisser-déposer (six points). */
export function IconePoignee({ taille = 14, className }: IconeProps) {
  return (
    <svg
      className={className}
      width={taille}
      height={taille}
      viewBox="0 0 24 24"
      fill="currentColor"
      aria-hidden="true"
    >
      <circle cx="9" cy="6" r="1.8" />
      <circle cx="15" cy="6" r="1.8" />
      <circle cx="9" cy="12" r="1.8" />
      <circle cx="15" cy="12" r="1.8" />
      <circle cx="9" cy="18" r="1.8" />
      <circle cx="15" cy="18" r="1.8" />
    </svg>
  );
}

/** Flèche sortante : lien qui ouvre dans un autre onglet (Drive). */
export function IconeExterne({ taille = 14, className }: IconeProps) {
  return (
    <Trait taille={taille} className={className}>
      <path d="M14 4h6v6" />
      <path d="M20 4 10 14" />
      <path d="M18 13v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h5" />
    </Trait>
  );
}
