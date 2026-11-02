import { NavLink, Outlet } from "react-router-dom";
import { classeOnglet } from "../components/Onglets";

/** Sous-pages des paramètres, chacune à son adresse : un lien mène à l'onglet voulu. */
const SOUS_PAGES = [
  { chemin: "/parametres", libelle: "Généraux" },
  { chemin: "/parametres/correspondance-hubspot", libelle: "Correspondance HubSpot" },
  { chemin: "/parametres/prompts-ia", libelle: "Prompts IA" },
];

/**
 * Cadre des paramètres : une barre d'onglets (même rendu que `Onglets`), puis la
 * sous-page. Des liens et non des onglets ARIA : chaque sous-page est une route,
 * et quitter un formulaire modifié passe par le blocage de navigation.
 */
export function ParametresOnglets() {
  return (
    <>
      <nav aria-label="Paramètres" className="mb-5 flex flex-wrap gap-x-6 border-b border-line">
        {SOUS_PAGES.map(({ chemin, libelle }) => (
          <NavLink
            key={chemin}
            to={chemin}
            end
            className={({ isActive }) => `${classeOnglet(isActive)} no-underline`}
          >
            {libelle}
          </NavLink>
        ))}
      </nav>
      <Outlet />
    </>
  );
}
