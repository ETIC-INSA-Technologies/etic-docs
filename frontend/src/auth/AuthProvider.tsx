import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { getMe, postLogout } from "../api/auth";
import { ApiError, EVENEMENT_NON_AUTHENTIFIE } from "../api/client";
import type { Me } from "../types/api";
import { AuthContext, CLE_ME, type AuthContextValeur } from "./context";
import { hasPermission as calculerPermission } from "./permissions";

/**
 * Source unique de l'identité côté front (ARCHITECTURE.md §8).
 *
 * La session est un cookie httpOnly : le front ne peut pas la lire, il la
 * CONSTATE en appelant `GET /api/v1/auth/me`. C'est aussi ce qui rend la
 * révocation immédiate — le backend introspecte le jeton à chaque requête
 * (ARCHITECTURE.md §5.1) — sans que le navigateur ait à connaître une
 * quelconque expiration.
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();

  const requete = useQuery<Me | null, ApiError>({
    queryKey: CLE_ME,
    queryFn: async ({ signal }) => {
      try {
        return await getMe(signal);
      } catch (erreur) {
        // Absence de session = état NORMAL de l'écran de login, pas une panne :
        // on renvoie `null` plutôt qu'une erreur qui afficherait un état dégradé.
        if (erreur instanceof ApiError && erreur.status === 401) return null;
        throw erreur;
      }
    },
    retry: false,
    staleTime: 30_000,
  });

  const me = requete.data ?? null;

  // Un 401 sur N'IMPORTE QUELLE requête ramène vers /login. Le client HTTP
  // émet l'événement sans connaître le routeur ; la traduction en navigation
  // se fait ici, en un seul endroit.
  useEffect(() => {
    function surNonAuthentifie() {
      queryClient.setQueryData(CLE_ME, null);
      if (location.pathname === "/login") return;
      navigate("/login", {
        replace: true,
        state: { retour: `${location.pathname}${location.search}` },
      });
    }
    globalThis.addEventListener(EVENEMENT_NON_AUTHENTIFIE, surNonAuthentifie);
    return () => globalThis.removeEventListener(EVENEMENT_NON_AUTHENTIFIE, surNonAuthentifie);
  }, [navigate, queryClient, location.pathname, location.search]);

  const deconnexion = useMutation({
    mutationFn: postLogout,
    // Même si le backend échoue, on purge l'état local : laisser l'interface
    // afficher une session que l'utilisateur croit fermée serait pire.
    onSettled: () => {
      queryClient.setQueryData(CLE_ME, null);
      queryClient.clear();
      navigate("/login", { replace: true });
    },
  });

  const logout = useCallback(async () => {
    await deconnexion.mutateAsync().catch(() => undefined);
  }, [deconnexion]);

  const rafraichir = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: CLE_ME });
  }, [queryClient]);

  const valeur = useMemo<AuthContextValeur>(
    () => ({
      me,
      chargement: requete.isPending,
      erreur: requete.error ?? null,
      estAuthentifie: me !== null,
      isSuperadmin: me?.is_superadmin ?? false,
      hasPermission: (code: string) => calculerPermission(me, code),
      logout,
      rafraichir,
    }),
    [me, requete.isPending, requete.error, logout, rafraichir],
  );

  return <AuthContext value={valeur}>{children}</AuthContext>;
}
