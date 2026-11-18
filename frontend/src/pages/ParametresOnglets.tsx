import { Outlet, useLocation } from "react-router-dom";
import { NavTabs, PageContainer, PageHeader, useDocumentTitle } from "@etic-insa/ui";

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
  const chemin = pathname.replace(/\/$/, "");
  const active = SOUS_PAGES.find((page) => page.chemin === chemin);
  useDocumentTitle(`${active?.titre ?? "Paramètres"} | ETIC Docs`);

  return (
    <PageContainer largeur="lg">
      <PageHeader
        titre="Paramètres"
        description="Réglages de l'application et de ses intégrations."
      />
      <NavTabs
        libelle="Paramètres"
        liens={SOUS_PAGES.map((page) => ({
          libelle: page.libelle,
          href: page.chemin,
          actif: page === active,
        }))}
      />
      <Outlet />
    </PageContainer>
  );
}
