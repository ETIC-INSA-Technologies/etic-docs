/**
 * État de la carte : chargement du contexte d'étude (documents compris), écritures — création
 * d'étude, resynchronisation (HUB-04), correction d'incohérence — et liage de compte (AUTH-05).
 *
 * Toute la logique d'état est isolée ici pour que les composants restent purement déclaratifs.
 * Le **contexte** est le seul état métier : chaque écriture rend le contexte complet, appliqué tel
 * quel, et tout ce que les sections affichent en est dérivé.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import {
  ErreurApi,
  chargerContexte,
  corriger,
  creerEtude,
  exporterPdf,
  normaliserErreur,
  resynchroniser,
} from '../api/client.ts';
import {
  ACTION_APERCU,
  ACTION_PHASAGE,
  CODE_ACCOUNT_LINK_REQUIRED,
  type ContexteCarte,
  type CorrectionCarte,
  type DocumentCarte,
  type Incoherence,
  type IntervenantCarte,
  type TypeGenerable,
} from '../api/types.ts';
import { PERMISSION_WRITE } from '../config.ts';

type StatutCarte = 'chargement' | 'pret' | 'erreur';

export interface EtatCarte {
  statut: StatutCarte;
  contexte: ContexteCarte | null;
  /** HUB-01 — documents commerciaux, contractuels et autres, deja classes par le serveur. */
  documentsEtude: DocumentCarte[];
  /** HUB-02 — documents de tresorerie, meme source de classement (referentiel des types). */
  documentsTresorerie: DocumentCarte[];
  /**
   * Le serveur n'a rendu qu'une partie des documents (les plus recents) : combien sont affiches,
   * sur combien. `null` quand la liste est complete.
   */
  documentsTronques: { affiches: number; total: number } | null;
  /** HUB-03 — intervenants de l'etude, avec leurs JEH et leurs documents (MET-16). */
  intervenants: IntervenantCarte[];
  /**
   * HUB-03 — nom de chaque intervenant que HubSpot a su nommer, par identifiant de contact. Sert
   * aux vues qui ne recoivent que l'identifiant : retribution, apercu du phasage.
   */
  nomsIntervenants: ReadonlyMap<string, string>;
  /**
   * HUB-08, HUB-09 — types de documents generables (non archives, dotes d'un template), servis avec le
   * contexte. Leur `cible` decide de la section qui les propose. Vide sans etude.
   */
  typesGenerables: TypeGenerable[];
  erreur: ErreurApi | null;
  /** Vrai pendant l'exécution de « Rafraîchir la synchro » (HUB-04). */
  resynchronisationEnCours: boolean;
  /** Échec de la dernière resynchronisation, signalé sans masquer le reste de la carte. */
  erreurResynchronisation: ErreurApi | null;
  /** Échec de la dernière relecture du contexte (`rafraichirContexte`), même règle. */
  erreurRafraichissement: ErreurApi | null;
  /** §5.1.1 — incohérences ouvertes entre l'étude et sa transaction. */
  incoherences: Incoherence[];
  /** Vrai pendant la création de l'étude depuis l'état vide (§5.1.1). */
  creationEnCours: boolean;
  /** Échec de la dernière création, affiché dans l'état vide avec la conduite à tenir. */
  erreurCreation: ErreurApi | null;
  /**
   * §5.1.1 — correction proposée par le serveur (aligner l'étude sur HubSpot, ou la rattacher à
   * cette transaction). Servie aux seuls comptes `eticdocs.write` : `null` sinon, ou si aucune.
   */
  correction: CorrectionCarte | null;
  /** Vrai pendant l'application de la correction. */
  correctionEnCours: boolean;
  /** Échec de la dernière correction, affiché sous le bandeau d'incohérence. */
  erreurCorrection: ErreurApi | null;
  /**
   * HUB-10 — identifiant du document dont l'export PDF est en cours, pour n'animer que **son**
   * bouton : plusieurs documents sont affichés côte à côte. `null` quand aucun export ne tourne.
   */
  exportPdfEnCours: number | null;
  /** Échec du dernier export PDF, signalé sans effacer les listes déjà affichées (NFR-06). */
  erreurExportPdf: ErreurApi | null;
  /**
   * AUTH-06 — le compte lié détient `eticdocs.write`. Purement cosmétique : le serveur fait
   * autorité et répond 403 de toute façon. **Défaut fermé** : permissions inconnues ⇒ faux.
   */
  peutEcrire: boolean;
  /**
   * `peutEcrire` et aucune incohérence ouverte qui ferme une action (`actions_fermees`) : la
   * carte reste consultable pendant une
   * incohérence mais n'offre plus d'écriture. Le serveur refuse de toute façon (409) ; ce
   * drapeau évite de proposer un bouton voué à l'échec. La correction, elle, reste offerte :
   * c'est précisément l'action qui débloque les écritures.
   */
  ecritureOuverte: boolean;
  /**
   * `peutEcrire` et aucune incohérence ouverte qui ferme l'aperçu (`ACTION_APERCU`) :
   * les fenêtres de génération s'ouvrent. Un phasage incohérent ne les ferme pas — leur
   * correction peut le réparer, et leur aperçu dit la génération refusée (MET-10, GEN-17) —,
   * tandis qu'il ferme la rétribution, les frais et le reste (`ecritureOuverte`).
   */
  generationOuverte: boolean;
  /**
   * `peutEcrire` et aucune incohérence ouverte qui ferme le phasage (`ACTION_PHASAGE`) : dépôt,
   * revérification, complément et application restent proposés. Un phasage incohérent ne les
   * ferme pas : c'est en reprenant le phasage qu'on le corrige (MET-10).
   */
  phasageOuvert: boolean;
  /** AUTH-05 — le backend a répondu `account_link_required` : proposer le liage. */
  liageRequis: boolean;
  /**
   * AUTH-05 — lien de connexion joint par le backend à son refus (`details.url_liage`). Il porte
   * un jeton à usage unique, émis à chaque refus : il n'est jamais mémorisé au-delà de l'écran
   * de liage. `null` s'il manque.
   */
  urlLiage: string | null;
  recharger: () => void;
  /**
   * Relit le contexte **sans masquer la carte**, contrairement à `recharger` : une écriture
   * faite ailleurs dans la carte (l'application d'un phasage, qui réécrit le JSON d'étude et
   * donc les JEH de HUB-03), ou un refus pour incohérence, doit rafraîchir ce qui est affiché,
   * pas le faire disparaître. Un échec garde le contexte affiché et se signale à part.
   */
  rafraichirContexte: () => void;
  /**
   * Applique le contexte rendu par une écriture menée ailleurs dans la carte — la génération d'un
   * document (HUB-08, HUB-09) rend le contexte complet, comme les écritures d'ici. Aucune relecture
   * : l'état rendu est celui d'après l'écriture.
   */
  appliquerContexte: (contexte: ContexteCarte) => void;
  lancerResynchronisation: () => void;
  /** HUB-10 — exporte un document généré en PDF (GEN-05) ; le contexte rendu porte le lien. */
  lancerExportPdf: (documentId: number) => void;
  lancerCreation: () => void;
  lancerCorrection: () => void;
  finaliserLiaison: () => void;
}

export function useCarte(hubspotDealId: string): EtatCarte {
  const [statut, setStatut] = useState<StatutCarte>('chargement');
  const [contexte, setContexte] = useState<ContexteCarte | null>(null);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  const [resynchronisationEnCours, setResynchronisationEnCours] =
    useState(false);
  const [erreurResynchronisation, setErreurResynchronisation] =
    useState<ErreurApi | null>(null);
  const [creationEnCours, setCreationEnCours] = useState(false);
  const [erreurCreation, setErreurCreation] = useState<ErreurApi | null>(null);
  const [correctionEnCours, setCorrectionEnCours] = useState(false);
  const [erreurCorrection, setErreurCorrection] = useState<ErreurApi | null>(
    null,
  );
  const [exportPdfEnCours, setExportPdfEnCours] = useState<number | null>(null);
  const [erreurExportPdf, setErreurExportPdf] = useState<ErreurApi | null>(
    null,
  );
  const [erreurRafraichissement, setErreurRafraichissement] =
    useState<ErreurApi | null>(null);
  /** Numéro de la dernière relecture demandée : seule sa réponse est appliquée. */
  const derniereRelecture = useRef(0);

  /**
   * Jeton de rechargement : l'incrémenter relance l'effet de chargement. C'est l'unique
   * déclencheur de chargement, ce qui garantit qu'il n'existe qu'un seul chemin de lecture
   * du contexte.
   */
  const [jetonChargement, setJetonChargement] = useState(0);

  useEffect(() => {
    // Ce drapeau évite d'appliquer une réponse périmée : changer de transaction (ou relancer
    // un chargement) pendant qu'une requête est en vol ne doit pas écraser l'état courant
    // avec les données de la requête précédente.
    let actif = true;

    void (async () => {
      try {
        // Un seul appel : le contexte embarque les documents. Une transaction sans étude
        // renvoie `etude: null` et des listes vides — un état vide (HUB-06), pas une erreur.
        const contexteCharge = await chargerContexte(hubspotDealId);
        if (!actif) {
          return;
        }
        setContexte(contexteCharge);
        setErreur(null);
        setStatut('pret');
      } catch (cause) {
        if (!actif) {
          return;
        }
        setContexte(null);
        setErreur(normaliserErreur(cause));
        setStatut('erreur');
      }
    })();

    return () => {
      actif = false;
    };
  }, [hubspotDealId, jetonChargement]);

  /** Relance le chargement sans masquer la carte (le bouton porte déjà son indicateur). */
  const relancerChargement = useCallback(() => {
    setJetonChargement((jeton) => jeton + 1);
  }, []);

  /**
   * AUTH-05 — aucun compte ETIC Members associé. Ce n'est pas une panne mais une action à
   * faire : la carte le traite avant tout autre affichage d'erreur.
   */
  const liageRequis = erreur?.code === CODE_ACCOUNT_LINK_REQUIRED;

  /** Relance le chargement en repassant la carte à l'état « chargement ». */
  const recharger = useCallback(() => {
    setStatut('chargement');
    setErreur(null);
    setErreurResynchronisation(null);
    setErreurCorrection(null);
    setErreurRafraichissement(null);
    relancerChargement();
  }, [relancerChargement]);

  /**
   * Relecture du contexte **hors** de l'effet de chargement : celui-ci remplace la carte par un
   * écran d'erreur s'il échoue, ce qu'une relecture faite après un succès ne doit jamais
   * provoquer — le plafond de débit, partagé par tout le trafic de la carte, peut la refuser.
   */
  const rafraichirContexte = useCallback(() => {
    derniereRelecture.current += 1;
    const relecture = derniereRelecture.current;
    void (async () => {
      try {
        const relu = await chargerContexte(hubspotDealId);
        if (relecture === derniereRelecture.current) {
          setContexte(relu);
          setErreurRafraichissement(null);
        }
      } catch (cause) {
        if (relecture === derniereRelecture.current) {
          setErreurRafraichissement(normaliserErreur(cause));
        }
      }
    })();
  }, [hubspotDealId]);

  const lancerResynchronisation = useCallback(() => {
    void (async () => {
      setResynchronisationEnCours(true);
      setErreurResynchronisation(null);
      try {
        // La réponse est le contexte relu après écriture, fraîcheur réelle comprise — date ET
        // provenance (HUB-04, MET-08) : rien d'optimiste à l'appliquer tel quel.
        setContexte(await resynchroniser(hubspotDealId));
      } catch (cause) {
        // L'échec d'une resynchronisation n'efface pas ce qui est déjà affiché : la carte reste
        // lisible et signale l'incident au-dessus des sections (NFR-06, MET-14, MET-15).
        setErreurResynchronisation(normaliserErreur(cause));
      } finally {
        setResynchronisationEnCours(false);
      }
    })();
  }, [hubspotDealId]);

  /**
   * §5.1.1 — crée l'étude de la transaction depuis l'état vide ; la réponse est le contexte de
   * l'étude créée.
   *
   * Un refus (nom ou type de contrat à corriger, identifiant déjà attribué) est affiché dans
   * l'état vide avec la conduite à tenir ; il n'efface rien. Un identifiant en double consigne
   * une incohérence côté serveur : seul un refus fait donc relire le contexte, pour qu'elle
   * apparaisse dans le bandeau.
   */
  const lancerCreation = useCallback(() => {
    void (async () => {
      setCreationEnCours(true);
      setErreurCreation(null);
      try {
        setContexte(await creerEtude(hubspotDealId));
      } catch (cause) {
        setErreurCreation(normaliserErreur(cause));
        rafraichirContexte();
      } finally {
        setCreationEnCours(false);
      }
    })();
  }, [hubspotDealId, rafraichirContexte]);

  const correction = contexte?.correction ?? null;

  /**
   * §5.1.1 — applique la correction proposée (l'étude suit HubSpot) ; la réponse est le contexte
   * corrigé : l'incohérence levée, le bandeau disparaît et les écritures se débloquent.
   *
   * Un refus (identifiant pris entre-temps, convention cadre introuvable…) est affiché sous le
   * bandeau avec la conduite à tenir, sans rien effacer.
   */
  const lancerCorrection = useCallback(() => {
    void (async () => {
      setCorrectionEnCours(true);
      setErreurCorrection(null);
      try {
        setContexte(await corriger(hubspotDealId));
      } catch (cause) {
        setErreurCorrection(normaliserErreur(cause));
      } finally {
        setCorrectionEnCours(false);
      }
    })();
  }, [hubspotDealId]);

  /**
   * HUB-10 — export PDF d'un document généré (GEN-05). La réponse est le contexte relu après
   * écriture : le lien du PDF y est, à côté du document.
   *
   * Un refus n'efface rien (NFR-06) : il est signalé au-dessus des sections, comme celui d'une
   * resynchronisation. Le serveur refuse l'export d'un document qu'ETIC Docs n'a pas produit —
   * la carte ne propose l'action que sur un document `genere`, mais c'est lui qui fait autorité.
   */
  const lancerExportPdf = useCallback(
    (documentId: number) => {
      void (async () => {
        setExportPdfEnCours(documentId);
        setErreurExportPdf(null);
        try {
          setContexte(await exporterPdf(hubspotDealId, documentId));
        } catch (cause) {
          setErreurExportPdf(normaliserErreur(cause));
        } finally {
          setExportPdfEnCours(null);
        }
      })();
    },
    [hubspotDealId],
  );

  /**
   * Appelée quand l'utilisateur déclare revenir du SSO (AUTH-05).
   *
   * Rien ici ne suppose que le liage a abouti : l'onglet SSO ne rend pas la main à l'extension,
   * et c'est le backend — réinterrogé par ce rechargement — qui fait foi. La liaison, elle, a
   * été écrite au retour du SSO, là où le membre et l'identité HubSpot sont enfin connus
   * ensemble (`backend/app/auth/liage_carte.py`). Tant que le liage n'a pas pris, la carte reste
   * bloquée sur `EtatLiageRequis` (décision §15.4, §4.3).
   */
  const finaliserLiaison = recharger;

  const peutEcrire = useMemo(
    () => (contexte?.permissions ?? []).includes(PERMISSION_WRITE),
    [contexte],
  );

  const incoherences = useMemo(() => contexte?.incoherences ?? [], [contexte]);

  /**
   * HUB-03 — intervenants de l'étude, servis assemblés : la personne, ses JEH et ses documents
   * (MET-16). Aucun ⇒ section vide explicite, pas d'erreur.
   */
  const intervenants = useMemo(() => contexte?.intervenants ?? [], [contexte]);

  const nomsIntervenants = useMemo(() => {
    const noms = new Map<string, string>();
    for (const intervenant of intervenants) {
      if (intervenant.nom !== null) {
        noms.set(intervenant.hubspot_contact_id, intervenant.nom);
      }
    }
    return noms;
  }, [intervenants]);

  /**
   * HUB-08, HUB-09 — types générables servis avec le contexte : la carte n'a pas accès au
   * référentiel des types (ADM-03). Vide sans étude, ou tant qu'aucun type non archivé ne porte de
   * template — les sections ne proposent alors aucune création.
   */
  const typesGenerables = useMemo(
    () => contexte?.types_generables ?? [],
    [contexte],
  );

  /**
   * HUB-01 = commerciaux + contractuels + autres, HUB-02 = trésorerie, HUB-03 = les documents
   * portés par chaque intervenant. Le classement vient du référentiel des types, côté serveur :
   * la carte ne le refait pas. Une liste bornée par le serveur se dit incomplète plutôt que de
   * passer pour complète — le compte affiché inclut donc les documents des intervenants.
   */
  const documents = useMemo(() => {
    const servis = contexte?.documents;
    if (!servis) {
      return { etude: [], tresorerie: [], tronques: null };
    }
    const etude = [
      ...servis.commerciaux,
      ...servis.contractuels,
      ...servis.autres,
    ];
    const affiches =
      etude.length +
      servis.tresorerie.length +
      intervenants.reduce(
        (total, intervenant) => total + intervenant.documents.length,
        0,
      );
    return {
      etude,
      tresorerie: servis.tresorerie,
      tronques: servis.tronque ? { affiches, total: servis.total } : null,
    };
  }, [contexte, intervenants]);

  const urlLiage = erreur?.details?.url_liage;

  return {
    statut,
    contexte,
    documentsEtude: documents.etude,
    documentsTresorerie: documents.tresorerie,
    documentsTronques: documents.tronques,
    intervenants,
    nomsIntervenants,
    typesGenerables,
    erreur,
    resynchronisationEnCours,
    erreurResynchronisation,
    erreurRafraichissement,
    incoherences,
    creationEnCours,
    erreurCreation,
    correction,
    correctionEnCours,
    erreurCorrection,
    exportPdfEnCours,
    erreurExportPdf,
    peutEcrire,
    // Une incohérence qui ne ferme aucune action (livrable à rattacher) se signale sans fermer
    // l'écriture.
    ecritureOuverte:
      peutEcrire &&
      !incoherences.some(
        (incoherence) => incoherence.actions_fermees.length > 0,
      ),
    generationOuverte:
      peutEcrire &&
      !incoherences.some((incoherence) =>
        incoherence.actions_fermees.includes(ACTION_APERCU),
      ),
    phasageOuvert:
      peutEcrire &&
      !incoherences.some((incoherence) =>
        incoherence.actions_fermees.includes(ACTION_PHASAGE),
      ),
    liageRequis,
    // Hors état de liage, aucun lien n'est exposé : un jeton périmé ne doit pas survivre à
    // l'écran qui l'a reçu.
    urlLiage: liageRequis && typeof urlLiage === 'string' ? urlLiage : null,
    recharger,
    rafraichirContexte,
    appliquerContexte: setContexte,
    lancerResynchronisation,
    lancerExportPdf,
    lancerCreation,
    lancerCorrection,
    finaliserLiaison,
  };
}
