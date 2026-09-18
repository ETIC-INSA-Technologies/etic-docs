import type { ReactNode } from "react";

export type TonBadge = "neutre" | "accent" | "ok" | "warn" | "danger" | "info";

const TONS: Record<TonBadge, string> = {
  neutre: "bg-canvas text-muted border-line",
  // Texte `accent-fort` : l'orange lui-même tombe à 2,3:1 sur ce fond.
  accent: "bg-accent/10 text-accent-fort border-accent/30",
  ok: "bg-ok/10 text-ok border-ok/30",
  warn: "bg-warn/10 text-warn border-warn/30",
  danger: "bg-danger/10 text-danger border-danger/30",
  info: "bg-info/10 text-info border-info/30",
};

export function Badge({
  ton = "neutre",
  children,
  title,
}: {
  ton?: TonBadge;
  children: ReactNode;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium whitespace-nowrap ${TONS[ton]}`}
    >
      {children}
    </span>
  );
}
