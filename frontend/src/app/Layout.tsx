import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth/context";
import { nomAffichage } from "../auth/nomAffichage";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { env } from "../env";
import { PageBoundary } from "./PageBoundary";

interface EntreeNavigation {
  chemin: string;
  libelle: string;
}

/** Toutes les entrées, sans filtre : le Layout n'est rendu qu'à un `eticdocs.manage`
 *  (`AccesAdmin`), qui a accès à chacune. */
const NAVIGATION: EntreeNavigation[] = [
  { chemin: "/documents", libelle: "Documents" },
  { chemin: "/etudes", libelle: "Études" },
  { chemin: "/incoherences", libelle: "Incohérences" },
  { chemin: "/types-document", libelle: "Types de documents" },
  { chemin: "/parametres", libelle: "Paramètres" },
  { chemin: "/audit", libelle: "Journal d'audit" },
];

export function Layout() {
  const { me, isSuperadmin, logout } = useAuth();

  const libelle = nomAffichage(me);

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[15rem_1fr]">
      {/* Colonne de gauche : marque en haut, navigation au milieu, session en
          bas — même disposition que l'administration ETIC Members. */}
      <aside className="flex flex-col border-b border-line bg-surface lg:sticky lg:top-0 lg:h-screen lg:border-r lg:border-b-0">
        <div className="flex items-center gap-2 px-5 py-4">
          <span className="size-2.5 rounded-full bg-accent" aria-hidden="true" />
          <span className="text-sm font-semibold text-ink">ETIC Docs</span>
          {env.APP_ENV !== "prod" && <Badge ton="warn">{env.APP_ENV}</Badge>}
        </div>

        <nav
          aria-label="Navigation principale"
          className="min-h-0 flex-1 overflow-y-auto px-2 pb-4"
        >
          <ul className="space-y-0.5">
            {NAVIGATION.map((entree) => (
              <li key={entree.chemin}>
                <NavLink
                  to={entree.chemin}
                  className={({ isActive }) =>
                    `block rounded-md px-3 py-2 text-sm no-underline ${
                      isActive
                        ? "bg-accent/10 font-medium text-accent"
                        : "text-ink hover:bg-canvas"
                    }`
                  }
                >
                  {entree.libelle}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>

        {/* Pied de colonne : qui est connecté, puis la déconnexion sur toute la
            largeur. `mt-auto` le colle en bas même quand la navigation est courte. */}
        <div className="mt-auto border-t border-line px-3 py-3">
          <div className="px-1 pb-2">
            {/* Le nom vient d'ETIC Members, seule source des identités : « Prénom
                Nom » pour une personne, le rôle pour un compte fonctionnel.
                `break-words` : un libellé long s'enroule au lieu de déborder
                d'une colonne de 15rem. */}
            <p className="text-sm font-medium break-words text-ink">{libelle}</p>
            {/* L'e-mail n'est rappelé que s'il n'est PAS déjà le libellé : deux
                fois la même ligne ne renseigne personne. */}
            {me?.email && me.email !== libelle && (
              <p className="mt-0.5 text-xs break-words text-muted">{me.email}</p>
            )}
            {isSuperadmin && (
              <div className="mt-1.5">
                <Badge ton="accent">superadmin</Badge>
              </div>
            )}
          </div>
          <Button
            taille="sm"
            variante="secondaire"
            className="w-full"
            onClick={() => void logout()}
          >
            Se déconnecter
          </Button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-col">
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
