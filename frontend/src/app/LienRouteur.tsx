import type { ComponentProps } from "react";
import { Link } from "react-router-dom";

/**
 * Lien du routeur pour les composants d'@etic-insa/ui qui en rendent un (`AppShell`,
 * `DetailHeader`, `ButtonLink`…) : ils passent `href` comme à un `<a>`. Donné une fois pour
 * toutes par le `LienProvider` de `Root` ; défini au niveau du module, donc stable (un
 * composant écrit en ligne serait nouveau à chaque rendu, et React remonterait tous les liens).
 */
export function LienRouteur({ href, ...props }: ComponentProps<"a">) {
  return <Link to={href ?? "/"} {...props} />;
}
