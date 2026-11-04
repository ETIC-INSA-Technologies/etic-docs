import { SiPermission } from "@etic-insa/auth";
import { Outlet } from "react-router-dom";
import { PERMISSION_MANAGE } from "../auth/permissions";
import { ProfilPage } from "../pages/ProfilPage";

/**
 * Barrière d'accès à l'admin (AUTH-08) : seul `eticdocs.manage` y entre.
 *
 * Placée juste sous `ProtectedRoute`, donc toujours rendue avec une session
 * résolue. Tout autre membre — `eticdocs.read`, `eticdocs.write` ou aucun
 * droit — voit sa page de profil, quelle que soit l'URL demandée : le lien
 * profond d'une étude ne mène ni à un écran vide ni à une redirection qui
 * perdrait l'adresse.
 *
 * ⚠️ COSMÉTIQUE : c'est le serveur qui refuse (403 sur toute route de données
 * de l'admin). Cette barrière évite seulement de rendre des écrans voués aux 403,
 * et dispense chaque page de toute variante lecture seule.
 */
export function AccesAdmin() {
  return (
    <SiPermission code={PERMISSION_MANAGE} sinon={<ProfilPage />}>
      <Outlet />
    </SiPermission>
  );
}
