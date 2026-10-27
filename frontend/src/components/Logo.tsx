import logoEtic from "../assets/etic-logo.svg";
import logoEticDocs from "../assets/etic-docs-clair.svg";

/**
 * Marques affichées par l'admin — POINT UNIQUE d'emploi des logos.
 *
 * Deux marques, deux emplois distincts :
 *   • `LogoEtic` — le logo de l'association, sur les écrans PLEINE PAGE où l'on
 *     arrive avant d'entrer dans l'outil (connexion) ;
 *   • `LogoEticDocs` — le logo de l'application, partout où c'est ETIC Docs lui-même
 *     qui parle (colonne de navigation, page de profil).
 *
 * L'onglet du navigateur, lui, porte la variante SOMBRE : `public/favicon.svg` est une
 * copie à l'identique d'`assets/etic-docs-sombre.svg` — un second fichier est inévitable,
 * `index.html` le référençant en dur avant le bundle, donc hors de portée d'un import.
 * Retoucher le logo oblige à modifier les deux.
 *
 * Les fichiers de `src/assets/` sont importés en URL (Vite les émet hashés) et rendus
 * par `<img>`, jamais inlinés en JSX : les dégradés du logo ETIC portent des `id`
 * génériques (`g`, `gh`, `gn`) qui se télescoperaient avec ceux d'un autre SVG inliné
 * dans la même page.
 *
 * Les deux logos sont DÉCORATIFS (`alt=""`) : un libellé textuel les accompagne
 * partout, et un `alt` le répéterait aux lecteurs d'écran.
 *
 * La variante sombre ne sert QUE de favicon : l'interface est en thème clair (CHA-01,
 * aucun `prefers-color-scheme` dans le front) et n'a donc pas d'emploi pour elle.
 */

interface ProprietesLogo {
  /** Taille, en utilitaires Tailwind. Toujours fixer la hauteur et laisser la largeur
   *  suivre le ratio : le logo ETIC est au format paysage, celui d'ETIC Docs est carré. */
  className?: string;
}

/** Logo de l'association ETIC — format paysage (201 × 107, cadré au plus près). */
export function LogoEtic({ className = "h-12 w-auto" }: ProprietesLogo) {
  // `width`/`height` intrinsèques : le navigateur réserve la place avant le chargement
  // du SVG et la page ne saute pas. Ils suivent le `viewBox` du fichier — les changer
  // sans lui déformerait le logo.
  return <img src={logoEtic} alt="" width={201} height={107} className={className} />;
}

/** Logo de l'application ETIC Docs — carré. */
export function LogoEticDocs({ className = "size-6" }: ProprietesLogo) {
  return <img src={logoEticDocs} alt="" width={512} height={512} className={className} />;
}
