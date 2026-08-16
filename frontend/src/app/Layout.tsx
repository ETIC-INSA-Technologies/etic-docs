import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth/context";
import { PERMISSION_MANAGE, PERMISSION_READ } from "../auth/permissions";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { env } from "../env";
import { PageBoundary } from "./PageBoundary";

interface EntreeNavigation {
  chemin: string;
  libelle: string;
  reference: string;
  /** Droits qui rendent la page utile. ⚠️ Cosmétique : masquer une entrée de
   *  menu n'interdit pas l'URL — le serveur reste seul juge. */
  anyOf: readonly string[];
}

const NAVIGATION: EntreeNavigation[] = [
  { chemin: "/documents", libelle: "Documents", reference: "ADM-01", anyOf: [PERMISSION_READ] },
  { chemin: "/etudes", libelle: "Études", reference: "ADM-05", anyOf: [PERMISSION_READ] },
  {
    chemin: "/types-document",
    libelle: "Types de documents",
    reference: "ADM-03",
    anyOf: [PERMISSION_READ],
  },
  { chemin: "/parametres", libelle: "Paramètres", reference: "ADM-04", anyOf: [PERMISSION_READ] },
  { chemin: "/audit", libelle: "Journal d'audit", reference: "NFR-04", anyOf: [PERMISSION_MANAGE] },
];

export function Layout() {
  const { me, isSuperadmin, hasPermission, logout } = useAuth();

  const entrees = NAVIGATION.filter(
    (entree) => isSuperadmin || entree.anyOf.some((code) => hasPermission(code)),
  );

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[15rem_1fr]">
      <aside className="border-b border-line bg-surface lg:min-h-screen lg:border-r lg:border-b-0">
        <div className="flex items-center gap-2 px-5 py-4">
          <span className="size-2.5 rounded-full bg-accent" aria-hidden="true" />
          <span className="text-sm font-semibold text-ink">ETIC Docs</span>
          {env.APP_ENV !== "prod" && <Badge ton="warn">{env.APP_ENV}</Badge>}
        </div>

        <nav aria-label="Navigation principale" className="px-2 pb-4">
          {entrees.length === 0 && (
            <p className="px-3 py-2 text-xs text-muted">
              Aucun droit ETIC Docs n'est attribué à ce compte.
            </p>
          )}
          <ul className="space-y-0.5">
            {entrees.map((entree) => (
              <li key={entree.chemin}>
                <NavLink
                  to={entree.chemin}
                  className={({ isActive }) =>
                    `flex items-center justify-between rounded-md px-3 py-2 text-sm no-underline ${
                      isActive
                        ? "bg-accent/10 font-medium text-accent"
                        : "text-ink hover:bg-canvas"
                    }`
                  }
                >
                  <span>{entree.libelle}</span>
                  <span className="font-mono text-[10px] text-muted">{entree.reference}</span>
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      </aside>

      <div className="flex min-w-0 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-surface px-6 py-3">
          <div className="min-w-0 text-sm">
            <span className="text-ink">{me?.email ?? me?.membre_id ?? "Session"}</span>
            <span className="ml-2 inline-flex gap-1 align-middle">
              {isSuperadmin && <Badge ton="accent">superadmin</Badge>}
              {hasPermission(PERMISSION_MANAGE) && <Badge ton="ok">manage</Badge>}
              {hasPermission(PERMISSION_READ) && <Badge ton="info">read</Badge>}
            </span>
          </div>
          <Button taille="sm" variante="secondaire" onClick={() => void logout()}>
            Se déconnecter
          </Button>
        </header>

        <main className="min-w-0 flex-1 p-6">
          {/* Frontière remontée à chaque changement de route : une page qui
              plante conserve la navigation ci-contre. */}
          <PageBoundary>
            <Outlet />
          </PageBoundary>
        </main>
      </div>
    </div>
  );
}
