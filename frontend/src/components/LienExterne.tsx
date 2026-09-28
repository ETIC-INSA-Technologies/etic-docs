import type { ReactNode } from "react";
import { IconeExterne } from "./Icones";

/**
 * Lien vers un fichier hébergé ailleurs (Drive, PDF exporté) : il s'ouvre dans un autre
 * onglet, et le dit.
 *
 * Les deux attributs de sécurité vont ensemble et ne se recopient pas à la main : `target`
 * sans `rel="noopener noreferrer"` donnerait à la page ouverte une référence sur celle-ci.
 * La flèche sortante est posée ici aussi — un lien qui quitte l'application se signale
 * partout de la même façon.
 */
export function LienExterne({
  href,
  children,
  className,
}: {
  href: string;
  children: ReactNode;
  /** Classes propres au contexte (taille du texte, graisse) ; l'alignement est tenu ici. */
  className?: string;
}) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className={`inline-flex items-center gap-1.5${className ? ` ${className}` : ""}`}
    >
      {children}
      <IconeExterne className="text-muted" />
    </a>
  );
}
