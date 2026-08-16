/** Squelette de chargement borné : il occupe la place de la donnée attendue,
 *  ce qui évite le saut de mise en page ET le spinner sans fin (NFR-06). */
export function Skeleton({ lignes = 4 }: { lignes?: number }) {
  return (
    <div className="space-y-2 p-4" role="status" aria-label="Chargement en cours">
      {Array.from({ length: lignes }, (_, index) => (
        <div
          key={index}
          className="h-9 animate-pulse rounded-md bg-canvas"
          style={{ opacity: 1 - index * 0.12 }}
        />
      ))}
      <span className="sr-only">Chargement…</span>
    </div>
  );
}
