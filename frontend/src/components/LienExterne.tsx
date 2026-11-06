import type { ReactNode } from "react";
import { ButtonLink, DropdownMenuItem } from "@etic-insa/ui";
import { ExternalLinkIcon } from "lucide-react";

/** Ce que tout lien sortant porte : `target` ne va jamais sans `rel="noopener noreferrer"`,
 *  qui retire à la page ouverte toute référence sur celle-ci. */
const NOUVEL_ONGLET = { target: "_blank", rel: "noopener noreferrer" } as const;

/** La flèche sortante, et sa traduction pour un lecteur d'écran. */
function MarqueExterne({ className }: { className?: string }) {
  return (
    <>
      <ExternalLinkIcon data-icon="inline-end" className={className} aria-hidden="true" />
      <span className="sr-only"> (nouvel onglet)</span>
    </>
  );
}

/**
 * Lien vers une page hébergée ailleurs (Drive, PDF exporté, HubSpot) : il s'ouvre dans un autre
 * onglet, et le dit. Dans le texte par défaut (`link`) ; `outline` ou `ghost` en bouton.
 */
export function LienExterne({
  href,
  children,
  variant = "link",
  className,
}: {
  href: string | null | undefined;
  children: ReactNode;
  variant?: "link" | "outline" | "ghost";
  className?: string;
}) {
  return (
    <ButtonLink
      lien="a"
      variant={variant}
      size={variant === "link" ? "inline" : undefined}
      href={href ?? undefined}
      className={className}
      {...NOUVEL_ONGLET}
    >
      {children}
      <MarqueExterne />
    </ButtonLink>
  );
}

/** Entrée d'un menu « … » qui ouvre une page ailleurs, dans un nouvel onglet. */
export function EntreeMenuExterne({ href, children }: { href: string; children: ReactNode }) {
  return (
    <DropdownMenuItem render={<a href={href} {...NOUVEL_ONGLET} />}>
      {children}
      <MarqueExterne className="ml-auto" />
    </DropdownMenuItem>
  );
}
