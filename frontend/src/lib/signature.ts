/** Signature électronique d'un document (SIG-04, SIG-08) : textes des actions, et leur ordre. */
import type { ActionSignature } from "../types/api";

/** Ordre des actions de signature à l'écran, quel que soit celui du serveur. */
export const ORDRE_SIGNATURE: readonly ActionSignature[] = ["envoyer", "relancer", "annuler"];

/** Libellé du bouton de la ligne, titre de la boîte, bouton de confirmation et explication. */
export const LIBELLES_SIGNATURE: Record<
  ActionSignature,
  { bouton: string; titre: string; confirmer: string; explication: string }
> = {
  envoyer: {
    bouton: "Envoyer en signature",
    titre: "Envoyer en signature ?",
    confirmer: "Envoyer",
    explication:
      "Le PDF à jour est exporté puis envoyé aux signataires, qui signent chacun à son tour, dans cet ordre.",
  },
  relancer: {
    bouton: "Relancer les signataires",
    titre: "Relancer les signataires ?",
    confirmer: "Relancer",
    explication:
      "Une nouvelle notification est envoyée aux signataires qui n'ont pas encore signé, et la demande reste valable plus longtemps.",
  },
  annuler: {
    bouton: "Annuler l'envoi",
    titre: "Annuler l'envoi en signature ?",
    confirmer: "Annuler l'envoi",
    explication:
      "La demande est abandonnée chez le prestataire et le document revient en brouillon. Les signatures déjà apposées sont perdues.",
  },
};
