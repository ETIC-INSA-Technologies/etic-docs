/**
 * L'état des contrôles d'@etic-insa/ui, lu comme un utilisateur le perçoit.
 *
 * Un bouton retenu par son `verrou` reste focalisable : il est `aria-disabled`, pas
 * `disabled`. Une case, un bouton radio ou un interrupteur de la bibliothèque porte son état en
 * `aria-checked`, un contrôle natif en `checked`. Les tests disent « inactif » et « coché »,
 * quelle que soit la forme. Et les gestes qui les manipulent.
 */
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { expect } from "vitest";

export function inactif(bouton: HTMLElement): boolean {
  return (bouton as HTMLButtonElement).disabled || bouton.getAttribute("aria-disabled") === "true";
}

/** Un appui complet, comme une souris : les options de Base UI réagissent au relâché. */
export function appuyer(element: HTMLElement) {
  fireEvent.pointerDown(element);
  fireEvent.mouseDown(element);
  fireEvent.pointerUp(element);
  fireEvent.mouseUp(element);
  fireEvent.click(element);
}

/** Choisit une option d'une liste (`Select`) : ouvrir, puis appuyer sur l'option. */
export async function choisir(liste: HTMLElement, option: string | RegExp) {
  fireEvent.click(liste);
  appuyer(await screen.findByRole("option", { name: option }));
  await waitFor(() => expect(screen.queryByRole("listbox")).toBeNull());
}

/** Ce qu'une liste (`Select`) affiche : le libellé de la valeur choisie, ou son texte d'invite. */
export function valeurAffichee(liste: HTMLElement): string {
  const valeur = liste.querySelector('[data-slot="select-value"]') ?? liste;
  return (valeur.textContent ?? "").trim();
}

/** Les libellés des options d'une liste (`Select`), ouverte le temps de les lire. */
export async function optionsDe(liste: HTMLElement): Promise<string[]> {
  fireEvent.click(liste);
  const libelles = (await screen.findAllByRole("option")).map((option) =>
    (option.textContent ?? "").trim(),
  );
  fireEvent.keyDown(screen.getByRole("listbox"), { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("listbox")).toBeNull());
  return libelles;
}

/** Tape dans un champ de recherche (`SearchSelect`) et choisit une suggestion. */
export async function chercher(champ: HTMLElement, texte: string, option: string | RegExp) {
  champ.focus();
  fireEvent.keyDown(champ, { key: "ArrowDown" });
  fireEvent.input(champ, { target: { value: texte } });
  // La liste attend la recherche retardée puis la réponse (délai des attentes : `setup.ts`).
  appuyer(await screen.findByRole("option", { name: option }));
}

export function coche(controle: HTMLElement): boolean {
  return (
    (controle as HTMLInputElement).checked === true ||
    controle.getAttribute("aria-checked") === "true"
  );
}
