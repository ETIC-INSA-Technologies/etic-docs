import { NavLink, Outlet, useLocation } from "react-router-dom";
import { PageContainer, PageHeader, cn, useDocumentTitle } from "@etic-insa/ui";

/** Sous-pages des paramètres, chacune à son adresse : un lien mène à l'onglet voulu. */
const SOUS_PAGES = [
  { chemin: "/parametres", libelle: "Généraux", titre: "Paramètres" },
  {
    chemin: "/parametres/correspondance-hubspot",
    libelle: "Correspondance HubSpot",
    titre: "Correspondance HubSpot",
  },
  { chemin: "/parametres/prompts-ia", libelle: "Analyse IA", titre: "Analyse IA" },
];

/**
 * Cadre des paramètres : le titre de la page, une barre d'onglets, puis la sous-page. Des liens
 * et non des onglets ARIA : chaque sous-page est une route, et quitter un formulaire modifié
 * passe par la garde de saisie de la sous-page.
 */
export function ParametresOnglets() {
  const { pathname } = useLocation();
  const active = SOUS_PAGES.find((page) => page.chemin === pathname.replace(/\/$/, ""));
  useDocumentTitle(`${active?.titre ?? "Paramètres"} | ETIC Docs`);

  return (
    <PageContainer largeur="lg">
      <PageHeader titre="Paramètres" />
      {/* Le trait de base est une ombre intérieure, sous le soulignement de l'onglet actif : un
          soulignement qui déborderait (`-mb-px` sur une bordure) ferait naître une barre de
          défilement verticale dans ce conteneur défilant (au téléphone, les onglets n'y
          tiennent pas en largeur). */}
      <nav
        aria-label="Paramètres"
        className="flex gap-4 overflow-x-auto shadow-[inset_0_-1px_0_var(--border)] sm:gap-6"
      >
        {SOUS_PAGES.map(({ chemin, libelle }) => (
          <NavLink
            key={chemin}
            to={chemin}
            end
            className={({ isActive }) =>
              cn(
                "border-b-2 pb-2.5 text-sm font-medium whitespace-nowrap no-underline transition-colors",
                isActive
                  ? "border-foreground text-foreground"
                  : "border-transparent text-muted-foreground hover:text-foreground",
              )
            }
          >
            {libelle}
          </NavLink>
        ))}
      </nav>
      <Outlet />
    </PageContainer>
  );
}
