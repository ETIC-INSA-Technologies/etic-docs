import { emailDistinct, nomAffichage, useAuth } from "@etic-insa/auth";
import { AppShell, ErrorBoundary, initiales } from "@etic-insa/ui";
import type { AppShellSection } from "@etic-insa/ui";
import {
  BriefcaseIcon,
  FileTextIcon,
  FilesIcon,
  HistoryIcon,
  OctagonAlertIcon,
  SettingsIcon,
  TagsIcon,
  TriangleAlertIcon,
} from "lucide-react";
import { Outlet, useLocation } from "react-router-dom";
import { LogoEticDocs } from "../components/Logo";
import { useNombreErreursOuvertes } from "../hooks/useErreurs";
import { useNombreIncoherencesOuvertes } from "../hooks/useIncoherences";

/**
 * Navigation en trois sections : le travail de tous les jours, la configuration réglée
 * rarement, le suivi. Toutes les entrées, sans filtre : la coquille n'est rendue qu'à un
 * `eticdocs.manage` (`AccesAdmin`), qui a accès à chacune. L'entrée active est calculée au
 * rendu.
 */
const SECTIONS: AppShellSection[] = [
  {
    titre: "Travail courant",
    liens: [
      { href: "/etudes", libelle: "Études", icone: BriefcaseIcon },
      { href: "/documents", libelle: "Documents", icone: FileTextIcon },
      { href: "/incoherences", libelle: "Incohérences", icone: TriangleAlertIcon },
    ],
  },
  {
    titre: "Configuration",
    liens: [
      { href: "/types-document", libelle: "Types de documents", icone: FilesIcon },
      { href: "/balises", libelle: "Balises", icone: TagsIcon },
      { href: "/parametres", libelle: "Paramètres", icone: SettingsIcon },
    ],
  },
  {
    titre: "Suivi",
    liens: [
      { href: "/audit", libelle: "Journal", icone: HistoryIcon },
      { href: "/erreurs", libelle: "Erreurs", icone: OctagonAlertIcon },
    ],
  },
];

const APPLICATION = {
  nom: "ETIC Docs",
  sousTitre: "Administration",
  // Taille et alignement : ceux que la coquille donne à son logo.
  logo: <LogoEticDocs />,
};

/**
 * Coquille de l'admin (`AppShell` d'@etic-insa/ui) : navigation, menu du compte (thème,
 * changement de compte, déconnexion confirmée) et filet des erreurs de rendu de la page. Le filet est remonté à
 * chaque changement de route (`cleReinitialisation`) : une page qui plante garde la
 * navigation, et la quitter efface l'erreur.
 */
export function Layout() {
  const { me, estSuperadmin, theme, changerTheme, changerDeCompte, deconnecter } = useAuth();
  const { pathname } = useLocation();
  const erreursOuvertes = useNombreErreursOuvertes().data ?? 0;
  const incoherencesOuvertes = useNombreIncoherencesOuvertes().data ?? 0;
  const libelle = nomAffichage(me);
  const detail = [emailDistinct(me), estSuperadmin ? "Super administrateur" : null]
    .filter(Boolean)
    .join(" · ");

  // Pastilles de ce qui reste ouvert, par adresse ; rien à zéro.
  const pastilles: Record<string, number> = {
    "/incoherences": incoherencesOuvertes,
    "/erreurs": erreursOuvertes,
  };
  const sections = SECTIONS.map((section) => ({
    ...section,
    liens: section.liens.map((lien) => ({
      ...lien,
      badge: pastilles[lien.href],
      actif: pathname === lien.href || pathname.startsWith(`${lien.href}/`),
    })),
  }));

  return (
    <AppShell
      application={APPLICATION}
      sections={sections}
      compte={{
        nom: libelle,
        detail: detail || undefined,
        initiales: initiales(me?.nom_affichage, me?.email),
        onChangerDeCompte: () => changerDeCompte(),
        onSeDeconnecter: () => void deconnecter(),
      }}
      theme={{ valeur: theme, onValeurChange: changerTheme }}
    >
      <ErrorBoundary cleReinitialisation={pathname} portee="la page">
        <Outlet />
      </ErrorBoundary>
    </AppShell>
  );
}
