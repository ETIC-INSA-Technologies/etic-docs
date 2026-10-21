import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useRattacherLivrable } from "./useDocuments";

afterEach(() => vi.unstubAllGlobals());

describe("rattachement d'un livrable", () => {
  it("relit les documents et les incohérences, pas le JSON d'étude ni les intervenants", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(JSON.stringify({ id: 7, etude_id: 42 }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
      ),
    );
    const queryClient = new QueryClient();
    const invalider = vi.spyOn(queryClient, "invalidateQueries");
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => useRattacherLivrable(), { wrapper });

    result.current.mutate({ id: 7, livrableId: "L1" });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    const cles = invalider.mock.calls.map(([filtre]) => filtre?.queryKey);
    expect(cles).toContainEqual(["documents"]);
    expect(cles).toContainEqual(["incoherences"]);
    expect(cles).not.toContainEqual(["etudes", "json", "42"]);
    expect(cles).not.toContainEqual(["etudes", "intervenants"]);
  });
});
