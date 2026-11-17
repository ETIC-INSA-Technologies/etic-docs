import { creerLienRouteur } from "@etic-insa/ui";
import { Link } from "react-router-dom";

/**
 * Lien du routeur pour les composants d'@etic-insa/ui qui en rendent un (`AppShell`,
 * `DetailHeader`, `ButtonLink`…) : ils passent `href` comme à un `<a>`. Donné une fois pour
 * toutes par le `LienProvider` de `Root`.
 */
export const LienRouteur = creerLienRouteur(Link);
