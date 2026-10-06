import { useEffect, type RefObject } from "react";

/** Un `<details>` natif ne se referme pas seul : un clic ailleurs sur la page le ferme, comme
 *  n'importe quel menu déroulant. */
export function useFermetureDehors(details: RefObject<HTMLDetailsElement | null>) {
  useEffect(() => {
    function fermerSiDehors(evenement: PointerEvent) {
      const element = details.current;
      if (element?.open && !element.contains(evenement.target as Node)) element.open = false;
    }
    document.addEventListener("pointerdown", fermerSiDehors);
    return () => document.removeEventListener("pointerdown", fermerSiDehors);
  }, [details]);
}
