import { emailDistinct, nomAffichage, useAuth, type Me } from "@etic-insa/auth";
import { AppShell, ErrorBoundary } from "@etic-insa/ui";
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

/** Pastille du compte, comme dans ETIC Members : les initiales du nom (« Camille Martin » →
 *  « CM »), sinon la première lettre de l'e-mail. */
function initiales(me: Me | null): string {
  const mots = me?.nom_affichage?.trim().split(/\s+/).filter(Boolean) ?? [];
  const nom = mots
    .slice(0, 2)
    .map((mot) => mot[0])
    .join("");
  return (nom || me?.email?.trim()[0] || "?").toUpperCase();
}

/**
 * Coquille de l'admin (`AppShell` d'@etic-insa/ui) : navigation, menu du compte (thème,
 * déconnexion confirmée) et filet des erreurs de rendu de la page. Le filet est remonté à
 * chaque changement de route (`cleReinitialisation`) : une page qui plante garde la
 * navigation, et la quitter efface l'erreur.
 */
export function Layout() {
  const { me, estSuperadmin, theme, changerTheme, deconnecter } = useAuth();
  const { pathname } = useLocation();
  const erreursOuvertes = useNombreErreursOuvertes().data ?? 0;
  const libelle = nomAffichage(me);
  const detail = [emailDistinct(me), estSuperadmin ? "Super administrateur" : null]
    .filter(Boolean)
    .join(" · ");

  const sections = SECTIONS.map((section) => ({
    ...section,
    liens: section.liens.map((lien) => ({
      ...lien,
      // Compteur des erreurs ouvertes dans le libellé : `AppShell` n'a pas de pastille.
      libelle:
        lien.href === "/erreurs" && erreursOuvertes > 0
          ? `${lien.libelle} (${erreursOuvertes})`
          : lien.libelle,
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
        initiales: initiales(me),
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
