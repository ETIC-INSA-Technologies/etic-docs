"""Résolution balise → valeur — GEN-02, GEN-04, ADM-03 (cahier §5.5, §8.3).

Critère d'acceptation de GEN-02 : « tests de résolution couvrant **chaque format**, les
**listes** (phases, livrables), un **chemin absent** et une **balise inconnue** ». Le service
est pur : ces tests construisent le contexte à la main, sans base ni réseau, et c'est
justement ce qui rend la résolution vérifiable valeur par valeur.

Deux axes s'y ajoutent :

- **GEN-04** — une balise non résoluble produit de quoi dire *quelle* donnée manque et *où*
  la corriger, jamais un booléen ni une valeur de repli ;
- **ADM-03** — une source qui ne désigne aucun chemin du contexte, ou un format que la source
  n'admet pas, est refusée à l'enregistrement (`tests/test_balises.py` en couvre la route ;
  ici, le catalogue qui la tranche).

Depuis §15.15, une source peut aussi désigner une propriété du portail HubSpot
(`hubspot.<provenance>.<nom interne>`) : sa grammaire, sa lecture dans `ProprietesPortail` et ses
absences ont leur section, en fin de fichier.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime

import pytest

from app.core import libelles
from app.core.constants import (
    FORMAT_BALISE_DATE,
    FORMAT_BALISE_LISTE,
    FORMAT_BALISE_MONTANT,
    FORMAT_BALISE_MONTANT_COURT,
    FORMAT_BALISE_MONTANT_LETTRES,
    FORMAT_BALISE_SIRET,
    FORMAT_BALISE_TEXTE,
    ORIGINE_DONNEE_ANNUAIRE,
    ORIGINE_DONNEE_CONFIGURATION,
    ORIGINE_DONNEE_HUBSPOT,
    ORIGINE_DONNEE_PHASAGE,
    ORIGINE_DONNEE_RETRIBUTION,
    PROVENANCES_BALISE,
)
from app.core.typographie import montant_document
from app.integrations.base import SERVICE_ANNUAIRE, SERVICE_HUBSPOT
from app.schemas.contexte import (
    ContactHubSpot,
    ContexteEtude,
    ContexteIntervenant,
    EntrepriseHubSpot,
    Officier,
    OfficiersAnnuaire,
    PosteAnnuaire,
    TransactionHubSpot,
)
from app.schemas.etude import EtudeJsonOut, EtudeOut, FraicheurOut
from app.schemas.etude_json import SCHEMA_VERSION_COURANTE, valider_payload
from app.services import resolution_balises
from tests.reglages_generation import contexte_generation
from tests.test_messages_utilisateur import MOTIF_INTERDIT

#: Intervenant du JSON et du contexte intervenant : un seul identifiant, partout (MET-11).
INTERVENANT = "C-INT"


@dataclass(frozen=True, slots=True)
class Balise:
    """Une définition de balise, telle que la lit la résolution (`DefinitionBalise`)."""

    cle: str
    source: str | None
    format: str = FORMAT_BALISE_TEXTE


def _payload(**remplacements: object) -> dict[str, object]:
    """JSON d'étude complet et cohérent — les champs calculés sont recalculés à la validation."""
    base: dict[str, object] = {
        "schema_version": SCHEMA_VERSION_COURANTE,
        "etude": {
            "numero": "0421",
            "hubspot_deal_id": "D-1",
            "type_contrat": "CE",
            "titre": "Site",
        },
        "synthese": {"description": "Refonte", "objectifs": "Livrer", "limites": "Hors mobile"},
        "dates": {"signature": "2026-09-01", "fin_etude": "2026-12-15"},
        "transaction": {
            "montant": 1805.0,
            "montant_total_sans_frais": 1800.0,
            "montant_frais_gestion": 200.0,
            "montant_eco_participation": 5.0,
        },
        "phases": [
            {
                "numero": 1,
                "titre": "Étude de l'existant",
                "description": "Audit",
                "nb_jeh": 4,
                "prix_jeh": 400.0,
                "date_debut": "2026-09-02",
                "date_fin": "2026-09-30",
                "intervenants": [{"hubspot_contact_id": INTERVENANT, "nb_jeh": 4}],
            },
            {
                "numero": 2,
                "titre": "Développement",
                "nb_jeh": 6,
                "prix_jeh": 400.0,
                "intervenants": [{"hubspot_contact_id": INTERVENANT, "nb_jeh": 6}],
            },
        ],
        "livrables": [
            {"nom": "Maquettes", "format": "Figma"},
            {"nom": "Code source"},
        ],
        "elements_client": [{"nom": "Charte graphique", "format": "PDF"}],
        "personnes": {
            "intervenants": [{"hubspot_contact_id": INTERVENANT, "taux_retribution": 0.55}],
            "clients": [{"hubspot_contact_id": "C-1"}],
        },
        "sync": {"synchronise_le": "2026-08-14T10:00:00Z"},
    }
    base.update(remplacements)
    return base


def _officier(prenom: str, nom: str, code: str, libelle: str, categorie: str) -> Officier:
    return Officier(
        membre_id="m-1",
        prenom=prenom,
        nom=nom,
        nom_affiche=f"{prenom} {nom}",
        genre="female",
        poste=PosteAnnuaire(code=code, libelle=libelle, categorie=categorie, membre_du_ca=True),
    )


def contexte(
    *,
    payload: dict[str, object] | None = None,
    contacts: list[ContactHubSpot] | None = None,
    entreprise: EntrepriseHubSpot | None = None,
    officiers: OfficiersAnnuaire | None = None,
    sources_indisponibles: list[str] | None = None,
) -> ContexteEtude:
    """Contexte d'étude construit de bout en bout, sans base ni réseau."""
    maintenant = datetime(2026, 9, 26, 8, 0, tzinfo=UTC)
    json_etude = EtudeJsonOut(
        etude_id=1,
        schema_version=SCHEMA_VERSION_COURANTE,
        payload=valider_payload(payload or _payload()),
        fraicheur=FraicheurOut(sync_at=maintenant),
        updated_at=maintenant,
    )
    defaut_contacts = [
        ContactHubSpot(
            hubspot_contact_id="C-1",
            role_metier="client",
            proprietes={
                "firstname": "Alice",
                "lastname": "Martin",
                "email": "alice@exemple.fr",
                "phone": "",
                "jobtitle": "DSI",
            },
        ),
        ContactHubSpot(
            hubspot_contact_id="C-3",
            role_metier="signataire",
            proprietes={"firstname": "Bruno", "lastname": "Client", "email": "b@exemple.fr"},
        ),
    ]
    return ContexteEtude(
        etude=EtudeOut(
            id=1,
            numero="0421",
            hubspot_deal_id="D-1",
            type_contrat="CE",
            titre="Site",
            created_at=maintenant,
            updated_at=maintenant,
        ),
        json_etude=json_etude,
        transaction=TransactionHubSpot(hubspot_deal_id="D-1", dealname="0421 - CE - Site"),
        contacts=defaut_contacts if contacts is None else contacts,
        entreprise=(
            EntrepriseHubSpot(
                hubspot_company_id="E-1",
                nom="Acme",
                proprietes={
                    "name": "Acme",
                    "address": "12 rue des Lilas",
                    "zip": "69100",
                    "city": "Villeurbanne",
                    "country": "",
                },
            )
            if entreprise is None
            else entreprise
        ),
        officiers=(
            OfficiersAnnuaire(
                president=_officier("Noa", "Petit", "president", "Présidente", "president"),
                secretaire_general=None,
                tresorier=None,
            )
            if officiers is None
            else officiers
        ),
        genere_le=maintenant,
        sources_indisponibles=sources_indisponibles or [],
    )


def intervenant(**remplacements: object) -> ContexteIntervenant:
    """Contexte intervenant complet — les tests en retirent ce qu'ils veulent voir manquer."""
    champs: dict[str, object] = {
        "hubspot_contact_id": INTERVENANT,
        "civilite": "Mme.",
        "prenom": "Camille",
        "nom": "Durand",
        "email": "camille@exemple.fr",
        "adresse": "3 allée du Parc",
        "code_postal": "01190",
        "date_naissance": "2004-03-07",
        "nationalite": "Française",
        "numero_securite_sociale": "0123456789012",
        "nb_jeh": 10,
        "taux_retribution": 0.55,
    }
    champs.update(remplacements)
    return ContexteIntervenant(**champs)  # type: ignore[arg-type]


def resoudre(*balises: Balise, **kw: object) -> resolution_balises.Resolution:
    kw.setdefault("generation", contexte_generation())
    return resolution_balises.resoudre(kw.pop("contexte", None) or contexte(), balises, **kw)  # type: ignore[arg-type]


def valeur(source: str, format_: str, **kw: object) -> str:
    """Texte produit pour une source unique — échoue si la donnée est déclarée manquante."""
    resolution = resoudre(Balise("b", source, format_), **kw)
    assert not resolution.manquantes, resolution.manquantes
    return resolution.valeurs["b"]


def manque(source: str, format_: str, **kw: object) -> resolution_balises.DonneeManquante:
    """Donnée manquante produite pour une source unique — échoue si elle se résout."""
    resolution = resoudre(Balise("b", source, format_), **kw)
    assert resolution.valeurs == {}, resolution.valeurs
    assert len(resolution.manquantes) == 1
    return resolution.manquantes[0]


# --------------------------------------------------------------------------------------
# Les quatre formats (GEN-02)
# --------------------------------------------------------------------------------------


def test_gen02_le_format_texte_rend_la_chaine_telle_quelle() -> None:
    assert valeur("synthese.objectifs", FORMAT_BALISE_TEXTE) == "Livrer"
    assert valeur("etude.numero", FORMAT_BALISE_TEXTE) == "0421"
    assert valeur("totaux.nb_jeh_total", FORMAT_BALISE_TEXTE) == "10"


def test_les_jeh_factures_excluent_les_phases_offertes() -> None:
    """Le solde d'une CE rémunère les JEH facturés : une phase offerte est à 0 JEH, et une
    optionnelle n'entre dans aucun total."""
    phases = [
        {"numero": 1, "titre": "Étude", "nb_jeh": 4, "prix_jeh": 400.0, "offerte": True},
        {"numero": 2, "titre": "Développement", "nb_jeh": 6, "prix_jeh": 400.0},
        {"numero": 3, "titre": "Option", "nb_jeh": 2, "prix_jeh": 400.0, "optionnelle": True},
    ]
    vue = contexte(payload=_payload(phases=phases))

    assert valeur("totaux.nb_jeh_total", FORMAT_BALISE_TEXTE, contexte=vue) == "6"
    assert valeur("totaux.nb_jeh_factures", FORMAT_BALISE_TEXTE, contexte=vue) == "6"


def test_gen02_le_format_texte_rend_un_libelle_jamais_un_code_stocke() -> None:
    """Un membre lit « Convention d'étude » dans un document, pas `CE`."""
    assert valeur("etude.type_contrat", FORMAT_BALISE_TEXTE) == "Convention d'étude"


def test_gen02_le_format_montant_rend_des_euros_lisibles() -> None:
    """`1800.0` n'a rien à faire dans une convention : le montant est en euros, en français."""
    assert valeur("transaction.montant_total_sans_frais", FORMAT_BALISE_MONTANT) == "1 800,00 €"
    assert valeur("transaction.montant_eco_participation", FORMAT_BALISE_MONTANT) == "5,00 €"
    assert valeur("totaux.prix_total", FORMAT_BALISE_MONTANT) == "4 000,00 €"


def test_gen02_le_format_date_rend_une_date_en_francais() -> None:
    """Jamais d'horodatage ISO dans un document : « 1er septembre 2026 »."""
    assert valeur("dates.signature", FORMAT_BALISE_DATE) == "1er septembre 2026"
    assert valeur("dates.fin_etude", FORMAT_BALISE_DATE) == "15 décembre 2026"


def test_gen02_le_format_date_lit_aussi_une_propriete_hubspot_saisie_a_la_main() -> None:
    """`date_of_birth` est une propriété **texte** du portail : les deux formes se lisent."""
    for saisie in ("2004-03-07", "07/03/2004"):
        assert (
            valeur(
                "intervenant.date_naissance",
                FORMAT_BALISE_DATE,
                intervenant=intervenant(date_naissance=saisie),
            )
            == "7 mars 2004"
        )


def test_gen02_une_date_illisible_est_manquante_jamais_recopiee() -> None:
    """Une saisie libre imprimée telle quelle serait un défaut contractuel."""
    manquante = manque(
        "intervenant.date_naissance",
        FORMAT_BALISE_DATE,
        intervenant=intervenant(date_naissance="mars 2004"),
    )
    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT


# --------------------------------------------------------------------------------------
# Les listes, sans boucle dans le template (GEN-02)
# --------------------------------------------------------------------------------------


def test_gen02_une_liste_entiere_rend_une_ligne_par_element() -> None:
    """Un template n'a pas de boucle : `{{phases}}` occupe autant de lignes qu'il y a de phases."""
    rendu = valeur("phases", FORMAT_BALISE_LISTE)
    assert rendu.split("\n") == [
        "Phase 1 - Étude de l'existant : 4 JEH, 1 600,00 €",
        "Phase 2 - Développement : 6 JEH, 2 400,00 €",
    ]


def test_gen02_une_liste_ne_prefixe_aucune_puce() -> None:
    """Le paragraphe du template porte le style : une puce ajoutée en ferait deux."""
    for source in ("phases", "livrables", "elements_client"):
        for ligne in valeur(source, FORMAT_BALISE_LISTE).split("\n"):
            assert not ligne.startswith(("-", "—", "•", "*"))


def test_gen02_la_liste_des_livrables_nomme_chacun_avec_son_format() -> None:
    assert valeur("livrables", FORMAT_BALISE_LISTE).split("\n") == [
        "Maquettes (Figma)",
        "Code source",
    ]
    assert valeur("elements_client", FORMAT_BALISE_LISTE) == "Charte graphique (PDF)"


def test_gen02_une_projection_rend_un_champ_de_tous_les_elements() -> None:
    assert valeur("phases[].titre", FORMAT_BALISE_LISTE).split("\n") == [
        "Étude de l'existant",
        "Développement",
    ]
    assert valeur("phases[].prix_phase", FORMAT_BALISE_LISTE).split("\n") == [
        "1 600,00 €",
        "2 400,00 €",
    ]


def test_gen02_un_element_se_designe_par_son_rang_a_partir_de_un() -> None:
    """`phases[1]` est la **première** phase du document : un membre ne compte pas depuis zéro."""
    assert valeur("phases[1].titre", FORMAT_BALISE_TEXTE) == "Étude de l'existant"
    assert valeur("phases[2].titre", FORMAT_BALISE_TEXTE) == "Développement"
    assert valeur("phases[1].prix_phase", FORMAT_BALISE_MONTANT) == "1 600,00 €"
    assert valeur("phases[1].date_debut", FORMAT_BALISE_DATE) == "2 septembre 2026"


def test_gen02_un_element_sans_champ_rend_sa_ligne() -> None:
    assert valeur("phases[2]", FORMAT_BALISE_TEXTE).startswith("Phase 2 - Développement")


def test_gen04_une_liste_vide_est_une_donnee_manquante_pas_un_blanc() -> None:
    """Un `{{phases}}` sur une étude sans phase doit refuser le document, pas laisser un trou."""
    manquante = manque(
        "phases", FORMAT_BALISE_LISTE, contexte=contexte(payload=_payload(phases=[]))
    )
    assert manquante.origine == ORIGINE_DONNEE_PHASAGE
    assert "analyse" in manquante.message


def test_gen04_une_liste_corrigeable_dit_qu_elle_se_corrige_sans_analyse() -> None:
    """Phases, livrables et éléments client se corrigent aussi dans la fenêtre de génération et
    l'onglet « Contenu » ; la synthèse, dans l'onglet « Contenu » seul ; une étude sans phase
    et le prix d'une phase, non."""
    phasage = libelles.ACTIONS_ORIGINE_DONNEE["phasage"]
    sans_listes = contexte(payload=_payload(phases=[], livrables=[]))

    assert manque("phases[7].titre", FORMAT_BALISE_TEXTE).message == (
        libelles.ACTION_LISTE_CORRIGEABLE
    )
    assert manque("livrables", FORMAT_BALISE_LISTE, contexte=sans_listes).message == (
        libelles.ACTION_LISTE_CORRIGEABLE
    )
    assert manque("phases", FORMAT_BALISE_LISTE, contexte=sans_listes).message == phasage
    assert manque("phases[7].prix_jeh", FORMAT_BALISE_MONTANT).message == phasage
    synthese = manque(
        "synthese.limites", FORMAT_BALISE_TEXTE, contexte=contexte(payload=_payload(synthese={}))
    )
    assert synthese.message == libelles.ACTION_SYNTHESE_CORRIGEABLE
    assert "onglet « Contenu »" in synthese.message
    assert "fenêtre de génération" not in synthese.message
    # Sans phase, l'onglet « Contenu » ne corrige rien : seule une analyse remplit la synthèse.
    sans_phase = manque(
        "synthese.limites",
        FORMAT_BALISE_TEXTE,
        contexte=contexte(payload=_payload(synthese={}, phases=[])),
    )
    assert sans_phase.message == phasage


def test_gen04_le_bouton_d_une_donnee_manquante_suit_sa_phrase_d_action() -> None:
    """Le bouton mène où la phrase dit de corriger : une liste se corrige dans la fenêtre même
    (pas de bouton), la synthèse dans l'onglet « Contenu », le reste de l'analyse dans
    l'onglet Analyse — la synthèse d'une étude sans phase aussi, que « Contenu » ne corrige pas."""

    def bouton(manquante: resolution_balises.DonneeManquante) -> tuple[str, str] | None:
        lieu = manquante.destination
        return None if lieu is None else (lieu.libelle, lieu.onglet)

    assert bouton(manque("phases[7].titre", FORMAT_BALISE_TEXTE)) is None
    assert bouton(manque("phases[7].prix_jeh", FORMAT_BALISE_MONTANT)) == (
        "Ouvrir l'analyse",
        "phasage",
    )
    assert bouton(
        manque(
            "synthese.limites",
            FORMAT_BALISE_TEXTE,
            contexte=contexte(payload=_payload(synthese={})),
        )
    ) == ("Corriger la synthèse", "contenu")
    sans_phase = contexte(payload=_payload(synthese={}, phases=[]))
    assert bouton(manque("synthese.limites", FORMAT_BALISE_TEXTE, contexte=sans_phase)) == (
        "Ouvrir l'analyse",
        "phasage",
    )
    taux = manque(
        "intervenant.taux_retribution",
        FORMAT_BALISE_TEXTE,
        intervenant=intervenant(taux_retribution=None),
    )
    assert bouton(taux) == ("Régler les taux", "intervenants")
    assert bouton(manque("intervenant.nom", FORMAT_BALISE_TEXTE)) is None
    # Une absence qui rédige son propre message porte son bouton.
    sans_frais = contexte(
        payload=_payload(transaction={"montant": 1805.0, "montant_total_sans_frais": 1800.0})
    )
    frais = manque("transaction.montant_frais_gestion", FORMAT_BALISE_MONTANT, contexte=sans_frais)
    assert "onglet « Trésorerie »" in frais.message
    assert bouton(frais) == ("Fixer les frais", "tresorerie")


# --------------------------------------------------------------------------------------
# Chemin absent, balise inconnue (GEN-02) et provenance du refus (GEN-04)
# --------------------------------------------------------------------------------------


def test_gen02_un_chemin_absent_du_contexte_est_manquant_et_nomme_sa_provenance() -> None:
    """`phases[7]` sur une étude à deux phases : le rang n'existe pas, rien n'est inventé."""
    manquante = manque("phases[7].titre", FORMAT_BALISE_TEXTE)
    assert manquante.source == "phases[7].titre"
    assert manquante.origine == ORIGINE_DONNEE_PHASAGE
    assert "Phase - titre" in manquante.libelle


def test_gen02_une_balise_dont_la_source_est_inconnue_designe_la_configuration() -> None:
    """Une source qui ne désigne rien (catalogue retouché depuis) n'invente aucune valeur."""
    manquante = manque("phases.titre", FORMAT_BALISE_TEXTE)
    assert manquante.origine == ORIGINE_DONNEE_CONFIGURATION
    assert "phases.titre" in manquante.message
    assert manquante.origine_libelle == "Configuration du type de document"


def test_gen02_une_balise_sans_source_est_a_configurer() -> None:
    manquante = manque_sans_source()
    assert manquante.source is None
    assert manquante.origine == ORIGINE_DONNEE_CONFIGURATION


def manque_sans_source() -> resolution_balises.DonneeManquante:
    resolution = resoudre(Balise("signataire", None))
    assert len(resolution.manquantes) == 1
    return resolution.manquantes[0]


def test_gen04_une_balise_du_template_que_le_type_ne_definit_pas_est_signalee() -> None:
    """La lecture plane de « balise inconnue » : un `{{…}}` du template sans définition."""
    resolution = resoudre(
        Balise("numero", "etude.numero"), cles_template=["numero", "montant_total"]
    )
    assert resolution.valeurs == {"numero": "0421"}
    assert [manquante.cle for manquante in resolution.manquantes] == ["montant_total"]
    assert resolution.manquantes[0].origine == ORIGINE_DONNEE_CONFIGURATION
    assert not resolution.complete


def test_gen04_seules_les_balises_du_template_retenu_sont_exigees() -> None:
    """Un type a un template par type de contrat (§15.19), et ses balises valent pour tous : une
    balise déclarée que le template retenu ne porte pas n'est pas exigée — `etude.reference_cc`
    d'un PVF sous CE. Résolue, elle reste servie, pour une note de présentateur."""
    resolution = resoudre(
        Balise("numero", "etude.numero"),
        Balise("reference_cc", "etude.reference_cc"),
        Balise("signataire", None),
        Balise("titre", "etude.titre"),
        cles_template=["numero"],
    )

    assert resolution.complete
    assert resolution.valeurs == {"numero": "0421", "titre": "Site"}
    portee = resoudre(Balise("reference_cc", "etude.reference_cc"), cles_template=["reference_cc"])
    assert [manquante.cle for manquante in portee.manquantes] == ["reference_cc"]
    # Sans relevé, tout le référentiel est exigé.
    assert not resoudre(Balise("reference_cc", "etude.reference_cc")).complete


def test_s2_une_valeur_ne_porte_jamais_de_balise() -> None:
    """Une valeur venue de HubSpot ou du JSON qui contient `{{…}}` est neutralisée : le
    remplacement des balises ne la réécrit pas, et elle n'est plus une balise (S2)."""
    neutre = resolution_balises.neutraliser_balises("Rapport {{numero}} et {{{x}}}")

    assert resolution_balises.MOTIF_BALISE.search(neutre) is None
    assert "{{" not in neutre
    assert "}}" not in neutre
    # Même texte à l'œil : seuls des séparateurs invisibles s'intercalent.
    assert neutre.replace(resolution_balises.SEPARATEUR_ACCOLADES, "") == (
        "Rapport {{numero}} et {{{x}}}"
    )
    assert resolution_balises.neutraliser_balises("Sans accolade") == "Sans accolade"


def test_s2_la_resolution_neutralise_les_valeurs_et_les_elements() -> None:
    ctx = contexte()
    ctx = ctx.model_copy(
        update={"etude": ctx.etude.model_copy(update={"titre": "Étude {{numero}}"})}
    )
    resolution = resoudre(Balise("titre", "etude.titre"), contexte=ctx)

    assert resolution_balises.MOTIF_BALISE.search(resolution.valeurs["titre"]) is None


def test_gen02_un_format_que_la_source_n_admet_pas_est_refuse_a_la_resolution() -> None:
    """Dernier filet : ADM-03 l'a déjà refusé à l'enregistrement."""
    manquante = manque("phases", FORMAT_BALISE_DATE)
    assert manquante.origine == ORIGINE_DONNEE_CONFIGURATION


def test_gen04_une_propriete_hubspot_vide_est_manquante_pas_remplie_a_blanc() -> None:
    """HubSpot rend une propriété non renseignée en **chaîne vide**, jamais en `null`."""
    manquante = manque("client.telephone", FORMAT_BALISE_TEXTE)
    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT
    assert manquante.libelle == "Client.e - téléphone"
    assert "HubSpot" in manquante.message


def test_gen04_un_role_que_personne_ne_tient_nomme_le_libelle_a_associer() -> None:
    manquante = manque("payeur.email", FORMAT_BALISE_TEXTE)
    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT
    # Le libellé tel que HubSpot l'affiche, que l'utilisateur retrouve dans ses associations.
    assert "« payeur »" in manquante.message


def test_gen04_un_role_tenu_par_plusieurs_contacts_est_refuse_jamais_arbitre() -> None:
    """Retenir le premier enverrait une convention d'étude au mauvais signataire (§5.2)."""
    deux = [
        ContactHubSpot(
            hubspot_contact_id="C-3", role_metier="signataire", proprietes={"lastname": "Un"}
        ),
        ContactHubSpot(
            hubspot_contact_id="C-9", role_metier="signataire", proprietes={"lastname": "Deux"}
        ),
    ]
    manquante = manque("signataire.nom", FORMAT_BALISE_TEXTE, contexte=contexte(contacts=deux))
    assert "Plusieurs contacts" in manquante.message


def test_gen04_un_siege_vacant_de_l_annuaire_ne_remplit_rien() -> None:
    manquante = manque("tresorier.nom_complet", FORMAT_BALISE_TEXTE)
    assert manquante.origine == ORIGINE_DONNEE_ANNUAIRE
    assert valeur("president.nom_complet", FORMAT_BALISE_TEXTE) == "Noa PETIT"
    assert valeur("president.poste", FORMAT_BALISE_TEXTE) == "Présidente"


def test_un_nom_de_famille_s_imprime_en_majuscules_accents_compris() -> None:
    vue = contexte(contacts=_signataire(firstname="Élodie", lastname=" Bérard-de la Tour "))
    assert valeur("signataire.nom", FORMAT_BALISE_TEXTE, contexte=vue) == "BÉRARD-DE LA TOUR"
    assert valeur("signataire.prenom", FORMAT_BALISE_TEXTE, contexte=vue) == "Élodie"
    assert valeur("signataire.nom_complet", FORMAT_BALISE_TEXTE, contexte=vue) == (
        "Élodie BÉRARD-DE LA TOUR"
    )
    assert valeur("president.nom", FORMAT_BALISE_TEXTE) == "PETIT"
    weiss = contexte(contacts=_signataire(lastname="Weiß"))
    assert valeur("signataire.nom", FORMAT_BALISE_TEXTE, contexte=weiss) == "WEIß"
    sien = intervenant()
    assert valeur("intervenant.nom", FORMAT_BALISE_TEXTE, intervenant=sien) == "DURAND"
    camille = ContactHubSpot(
        hubspot_contact_id=INTERVENANT,
        role_metier="intervenant",
        proprietes={"firstname": "Camille", "lastname": "Durand"},
    )
    equipe = contexte(contacts=[camille])
    assert valeur("intervenants[].nom", FORMAT_BALISE_LISTE, contexte=equipe) == "DURAND"


def test_un_membre_sans_prenom_ni_nom_garde_son_nom_affiche() -> None:
    membre = resolution_balises.MembreEtic(nom_affiche="Bérénice Temoinvald")
    contacts = resolution_balises.ContactsEtic(
        membres={resolution_balises.CONTACT_ETIC_CHEF_PROJET: membre}
    )
    source = "contacts.chef_projet.nom_complet"
    assert valeur(source, FORMAT_BALISE_TEXTE, contacts_etic=contacts) == "Bérénice Temoinvald"


def test_gen04_une_source_indisponible_dit_qu_elle_n_a_pas_repondu() -> None:
    """Le service est pur, il ne ment pas : HubSpot muet n'est pas « à renseigner » (NFR-06)."""
    partiel = contexte(sources_indisponibles=[SERVICE_HUBSPOT, SERVICE_ANNUAIRE])
    assert "n'a pas répondu" in manque("client.nom", FORMAT_BALISE_TEXTE, contexte=partiel).message
    assert (
        "n'a pas répondu" in manque("president.nom", FORMAT_BALISE_TEXTE, contexte=partiel).message
    )
    assert (
        "n'a pas répondu" in manque("entreprise.nom", FORMAT_BALISE_TEXTE, contexte=partiel).message
    )


#: Sources qu'une étude sans avenant ni BC Rectificatif signé imprime vides : sans objet, pas
#: manquantes.
_SANS_OBJET_SANS_AVENANT = frozenset(
    {
        "etude.dernier_avenant.numero",
        "etude.dernier_avenant.reference",
        "etude.dernier_rectificatif.numero",
        "etude.dernier_rectificatif.reference",
    }
)


@pytest.mark.parametrize("cas", ["complet", "depouille", "sans_phase"])
def test_gen04_aucune_source_du_catalogue_ne_rend_une_representation_technique(
    cas: str,
) -> None:
    """**Tout** le catalogue, sur un contexte complet, dépouillé, puis sur un JSON sans phase.

    C'est le filet de GEN-04 : chaque source rend soit un texte présentable dans une
    convention, soit une donnée manquante nommée et située. Jamais `None`, `[]`, un
    horodatage ISO, un `{{…}}` résiduel — ni un montant ou un total à zéro, qu'une étude
    fraîchement créée porte par défaut tant qu'aucun phasage n'est appliqué.
    """
    vue = {
        "complet": lambda: contexte(),
        "depouille": lambda: contexte(contacts=[], officiers=OfficiersAnnuaire()),
        "sans_phase": lambda: contexte(payload=_payload(phases=[])),
    }[cas]()
    catalogue = resolution_balises.catalogue()
    balises = [
        Balise(f"b{rang}", source.chemin, source.format_defaut)
        for rang, source in enumerate(catalogue)
    ]
    resolution = resolution_balises.resoudre(
        vue,
        balises,
        intervenant=intervenant() if cas == "complet" else None,
        generation=contexte_generation(),
    )
    assert len(resolution.valeurs) + len(resolution.manquantes) == len(catalogue)
    sources = {balise.cle: balise.source for balise in balises}
    for cle, texte in resolution.valeurs.items():
        if sources[cle] in _SANS_OBJET_SANS_AVENANT:
            # Sans objet, pas manquant : une étude sans avenant ni rectificatif signé (§15.27).
            assert texte == ""
            continue
        assert texte.strip()
        assert "None" not in texte
        assert "[]" not in texte
        assert "{{" not in texte
        assert "T00:00" not in texte
        # Guillemets droits dans un document (2026-10-20) : `test_sources_templates.py`.
        assert not set("«»") & set(texte)
        assert texte not in ("0", "0,00\u00a0€")
    for manquante in resolution.manquantes:
        assert manquante.message
        assert manquante.libelle
        assert manquante.origine in resolution_balises.libelles.ORIGINES_DONNEE
        # Ces deux textes s'affichent tels quels : ni code d'exigence, ni renvoi de section.
        assert not MOTIF_INTERDIT.search(manquante.message)
        assert not MOTIF_INTERDIT.search(manquante.libelle)


def test_gen04_une_etude_sans_phase_n_imprime_pas_un_prix_total_a_zero() -> None:
    """Sans phase, `totaux` vaut `0` par défaut : c'est une donnée absente, pas « 0,00 € »."""
    sans_phase = contexte(payload=_payload(phases=[]))
    for source, format_ in (
        ("totaux.prix_total", FORMAT_BALISE_MONTANT),
        ("totaux.nb_jeh_total", FORMAT_BALISE_TEXTE),
        ("totaux.nb_jeh_factures", FORMAT_BALISE_TEXTE),
    ):
        manquante = manque(source, format_, contexte=sans_phase)
        assert manquante.origine == ORIGINE_DONNEE_PHASAGE
        assert "analyse" in manquante.message


def test_gen04_un_prix_de_jeh_vide_est_une_donnee_manquante() -> None:
    """`prix_jeh` vide : le prix du JEH n'est pas connu (une ligne de transaction sans prix).

    Le montant de la phase, la ligne de la phase et la liste entière deviennent manquants :
    une liste dont une ligne n'aurait pas de prix serait plus courte que la réalité.
    """
    phases = [
        {"numero": 1, "titre": "Étude", "nb_jeh": 4, "prix_jeh": 400.0},
        {"numero": 2, "titre": "Développement", "nb_jeh": 6, "prix_jeh": None},
    ]
    vue = contexte(payload=_payload(phases=phases))
    for source, format_ in (
        ("phases[2].prix_jeh", FORMAT_BALISE_MONTANT),
        ("phases[2].prix_phase", FORMAT_BALISE_MONTANT),
        ("phases[2]", FORMAT_BALISE_TEXTE),
        ("phases", FORMAT_BALISE_LISTE),
        ("phases[].prix_phase", FORMAT_BALISE_LISTE),
    ):
        assert manque(source, format_, contexte=vue).origine == ORIGINE_DONNEE_PHASAGE, source
    # La phase dont le prix est connu, elle, se rend.
    assert valeur("phases[1].prix_phase", FORMAT_BALISE_MONTANT, contexte=vue).startswith("1")


# --------------------------------------------------------------------------------------
# Contexte intervenant (GEN-07)
# --------------------------------------------------------------------------------------


def test_gen07_le_contexte_intervenant_remplit_identite_phases_jeh_et_retribution() -> None:
    sien = intervenant()
    assert valeur("intervenant.civilite", FORMAT_BALISE_TEXTE, intervenant=sien) == "Mme"
    assert valeur("intervenant.nom_complet", FORMAT_BALISE_TEXTE, intervenant=sien) == (
        "Camille DURAND"
    )
    assert valeur("intervenant.nb_jeh", FORMAT_BALISE_TEXTE, intervenant=sien) == "10"
    assert valeur("intervenant.taux_retribution", FORMAT_BALISE_TEXTE, intervenant=sien) == ("55 %")
    assert valeur("intervenant.phases", FORMAT_BALISE_LISTE, intervenant=sien).split("\n") == [
        "Phase 1 - Étude de l'existant : 4 JEH",
        "Phase 2 - Développement : 6 JEH",
    ]
    assert valeur(
        "intervenant.phases[].jeh_intervenant", FORMAT_BALISE_LISTE, intervenant=sien
    ) == ("4\n6")


def test_gen07_le_code_postal_et_le_numero_de_securite_sociale_gardent_leurs_zeros() -> None:
    """Propriétés numériques **non formatées** du portail : `01190` n'est pas `1190`."""
    sien = intervenant(code_postal="01190", numero_securite_sociale="0123456789012")
    assert valeur("intervenant.code_postal", FORMAT_BALISE_TEXTE, intervenant=sien) == "01190"
    assert (
        valeur("intervenant.numero_securite_sociale", FORMAT_BALISE_TEXTE, intervenant=sien)
        == "0123456789012"
    )


def test_un_avenant_lit_son_rang_et_son_document_d_origine() -> None:
    """§15.14 : `avenant.*` se remplit sur un avenant, et sur lui seul."""
    av = resolution_balises.ContexteAvenant(
        numero=2,
        code_origine="CE",
        type_origine="Convention d'étude",
        fichier_origine="0421 - CE - Convention d'étude",
        date_origine=date(2026, 9, 1),
    )
    assert valeur("avenant.numero", FORMAT_BALISE_TEXTE, avenant=av) == "2"
    assert valeur("avenant.date_origine", FORMAT_BALISE_DATE, avenant=av) == "1er septembre 2026"
    assert valeur("avenant.type_origine", FORMAT_BALISE_TEXTE, avenant=av) == "Convention d'étude"
    assert valeur("avenant.code_origine", FORMAT_BALISE_TEXTE, avenant=av) == "CE"
    assert valeur("avenant.fichier_origine", FORMAT_BALISE_TEXTE, avenant=av).startswith("0421")

    manquante = manque("avenant.numero", FORMAT_BALISE_TEXTE)
    assert manquante.origine == ORIGINE_DONNEE_CONFIGURATION
    assert "avenant" in manquante.message


def test_gen04_un_taux_de_retribution_non_fixe_renvoie_a_la_fenetre_de_retribution() -> None:
    manquante = manque(
        "intervenant.taux_retribution",
        FORMAT_BALISE_TEXTE,
        intervenant=intervenant(taux_retribution=None),
    )
    assert manquante.origine == ORIGINE_DONNEE_RETRIBUTION
    assert "« Intervenants »" in manquante.message


def test_gen04_une_source_intervenant_sur_un_document_d_etude_est_une_erreur_de_configuration() -> (
    None
):
    """Sans intervenant, `intervenant.nom` ne désigne personne : c'est la source qui est fautive."""
    manquante = manque("intervenant.nom", FORMAT_BALISE_TEXTE)
    assert manquante.origine == ORIGINE_DONNEE_CONFIGURATION


# --------------------------------------------------------------------------------------
# Catalogue des sources (ADM-03)
# --------------------------------------------------------------------------------------


def test_adm03_le_catalogue_decrit_chaque_source_pour_l_ecran_de_configuration() -> None:
    catalogue = {source.chemin: source for source in resolution_balises.catalogue()}
    assert catalogue["dates.signature"].format_defaut == FORMAT_BALISE_DATE
    assert catalogue["transaction.montant"].formats_admis == (
        FORMAT_BALISE_MONTANT,
        FORMAT_BALISE_MONTANT_COURT,
        FORMAT_BALISE_MONTANT_LETTRES,
    )
    assert catalogue["phases"].liste
    assert catalogue["phases"].indexable
    assert catalogue["intervenant.nom"].intervenant
    assert not catalogue["client.nom"].intervenant
    assert all(source.libelle and source.origine_libelle for source in catalogue.values())


def test_adm03_le_catalogue_dit_quels_formats_admet_un_element_d_une_source_indexee() -> None:
    """Un rang saisi change les formats admis : `phases[2].prix_phase` est un montant.

    Sans cette information, l'écran gardait `liste` après la saisie d'un rang, et
    l'enregistrement refusait la balise.
    """
    catalogue = {source.chemin: source for source in resolution_balises.catalogue()}
    prix = catalogue["phases[].prix_phase"]
    assert prix.formats_admis == (FORMAT_BALISE_LISTE,)
    assert prix.formats_admis_element == (
        FORMAT_BALISE_MONTANT,
        FORMAT_BALISE_MONTANT_COURT,
        FORMAT_BALISE_MONTANT_LETTRES,
    )
    assert prix.format_defaut_element == FORMAT_BALISE_MONTANT
    assert catalogue["phases"].formats_admis_element == (FORMAT_BALISE_TEXTE,)
    assert catalogue["dates.signature"].formats_admis_element == ()
    assert catalogue["dates.signature"].format_defaut_element is None
    # Ce que le catalogue annonce est exactement ce que l'enregistrement acceptera.
    for source in catalogue.values():
        if source.indexable:
            chemin = source.chemin
            indexe = chemin.replace("[]", "[2]") if "[]" in chemin else f"{chemin}[2]"
            assert resolution_balises.formats_admis(indexe) == source.formats_admis_element


def test_adm03_chaque_chemin_du_catalogue_est_reconnu_et_admet_son_format_par_defaut() -> None:
    for source in resolution_balises.catalogue():
        assert resolution_balises.source_connue(source.chemin), source.chemin
        assert source.format_defaut in resolution_balises.formats_admis(source.chemin)


@pytest.mark.parametrize(
    "source",
    [
        "",
        "phases[0].titre",
        "phases[1].inconnu",
        "inconnu.champ",
        "etude",
        "etude.numero.trop",
        "PHASES",
        "phases[].",
        "../etc/passwd",
    ],
)
def test_adm03_une_source_qui_ne_designe_aucun_chemin_du_contexte_est_refusee(source: str) -> None:
    assert not resolution_balises.source_connue(source)
    assert resolution_balises.formats_admis(source) == ()


def test_adm03_un_chemin_indexe_hors_catalogue_reste_reconnu_par_sa_collection() -> None:
    """`phases[42].titre` est une source **valide** : c'est le contexte qui dira qu'elle manque."""
    assert resolution_balises.source_connue("phases[42].titre")
    assert manque("phases[42].titre", FORMAT_BALISE_TEXTE).origine == ORIGINE_DONNEE_PHASAGE


# --------------------------------------------------------------------------------------
# Écriture des balises dans un template
# --------------------------------------------------------------------------------------


def test_gen02_les_cles_d_un_template_se_relevent_dans_l_ordre_sans_doublon() -> None:
    texte = "Le {{numero}} du {{ date }}, {{numero}} encore."
    assert resolution_balises.cles_du_texte(texte) == ["numero", "date"]
    assert resolution_balises.marqueur("numero") == "{{numero}}"


def test_gen03_les_remplacements_sont_prets_pour_l_api_google() -> None:
    resolution = resoudre(Balise("numero", "etude.numero"))
    assert resolution.remplacements() == {"{{numero}}": "0421"}
    assert resolution.complete


# --- Formes littérales d'une balise : ce que la recherche de Google manquerait --------------


def test_gen03_les_balises_sont_relevees_sous_toutes_leurs_formes_ecrites():
    """`MOTIF_BALISE` tolère les espaces, `replaceAllText` cherche une chaîne **littérale**.

    Une balise écrite `{{ numero }}` était reconnue au relevé — sa clé est celle du
    référentiel, GEN-04 laissait passer — et jamais remplacée : le document partait avec son
    `{{…}}` en clair. Toutes les formes réellement écrites sont relevées, **canonique
    comprise** : c'est sur elles que la génération contrôle ce que Google a remplacé.
    """
    formes = resolution_balises.formes_du_texte(
        "Étude {{ numero }} du {{date}}, revue {{  numero  }} et {{numero}}, {{date}}."
    )

    assert list(formes) == ["numero", "date"]
    assert formes["numero"] == ("{{ numero }}", "{{  numero  }}", "{{numero}}")
    assert formes["date"] == ("{{date}}",)


def test_une_accolade_restee_en_fin_de_paragraphe_n_est_pas_une_balise():
    """Les paragraphes sont joints par des `\n` (`integrations/docs_slides.texte`).

    Un `{{` oublié en fin de paragraphe et un `}}` plus bas formaient un faux positif qui
    enjambait le retour à la ligne : `replaceAllText` ne l'aurait jamais trouvé, et le relevé
    des **clés** le présentait comme une balise inconnue, donc refusait la génération pour une
    accolade oubliée. Ni les clés ni les formes ne franchissent une fin de paragraphe.
    """
    texte = "Reste {{\nvoir annexe}} ici."
    assert resolution_balises.formes_du_texte(texte) == {}
    assert resolution_balises.cles_du_texte(texte) == []
    assert resolution_balises.cles_du_texte("{{ numero\n}}") == []


# --------------------------------------------------------------------------------------
# Propriétés du portail HubSpot (§15.15)
# --------------------------------------------------------------------------------------

Portail = resolution_balises.ProprietesPortail


def _du_portail(source: str, format_: str, portail: Portail, **kw: object) -> str:
    return valeur(source, format_, portail=portail, **kw)


@pytest.mark.parametrize(
    ("source", "provenance", "nom", "objet"),
    [
        ("hubspot.transaction.date_de_signature", "transaction", "date_de_signature", "deals"),
        ("hubspot.entreprise.name", "entreprise", "name", "companies"),
        ("hubspot.client.email", "client", "email", "contacts"),
        ("hubspot.signataire.jobtitle", "signataire", "jobtitle", "contacts"),
        ("hubspot.payeur.n__de_tva", "payeur", "n__de_tva", "contacts"),
        ("hubspot.intervenant.firstname", "intervenant", "firstname", "contacts"),
    ],
)
def test_adm03_une_propriete_du_portail_se_designe_par_sa_provenance_et_son_nom(
    source: str, provenance: str, nom: str, objet: str
) -> None:
    designee = resolution_balises.propriete_designee(source)

    assert designee == resolution_balises.ProprieteDesignee(provenance=provenance, nom=nom)
    assert designee.objet == objet
    assert resolution_balises.source_connue(source)
    assert resolution_balises.provenance(source) == provenance
    assert resolution_balises.formats_admis(source) == resolution_balises.FORMATS_PROPRIETE
    assert resolution_balises.source_intervenant(source) is (provenance == "intervenant")


@pytest.mark.parametrize(
    "source",
    [
        "hubspot.etude.numero",
        "hubspot.annuaire.president",
        "hubspot.entreprise.Name",
        "hubspot.entreprise.1nom",
        "hubspot.entreprise.",
        "hubspot.entreprise",
        "hubspot.client.adresse.ville",
        "hubspot.",
    ],
)
def test_adm03_une_source_hubspot_mal_formee_ne_designe_rien(source: str) -> None:
    """Une provenance sans objet HubSpot ou un nom que le portail n'admet pas : refusé à
    l'enregistrement, manquant à la génération — jamais lu au hasard."""
    assert resolution_balises.propriete_designee(source) is None
    assert not resolution_balises.source_connue(source)
    assert resolution_balises.formats_admis(source) == ()
    assert manque(source, FORMAT_BALISE_TEXTE).origine == ORIGINE_DONNEE_CONFIGURATION


@pytest.mark.parametrize(
    ("source", "attendue"),
    [
        ("etude.numero", "etude"),
        ("dates.signature", "transaction"),
        ("transaction.montant", "transaction"),
        ("entreprise.nom", "entreprise"),
        ("client.nom", "client"),
        ("signataire.nom_complet", "signataire"),
        ("payeur.email", "payeur"),
        ("intervenant.nom", "intervenant"),
        ("phases[1].titre", "phasage"),
        ("phases[].prix_phase", "phasage"),
        ("totaux.prix_total", "phasage"),
        ("president.nom_complet", "annuaire"),
        ("avenant.numero", "avenant"),
        (" hubspot.payeur.email ", None),
        ("inconnu.champ", None),
        ("", None),
    ],
)
def test_adm03_chaque_source_dit_d_ou_vient_son_information(
    source: str, attendue: str | None
) -> None:
    assert resolution_balises.provenance(source) == attendue


def test_adm03_chaque_source_du_catalogue_a_une_provenance_connue() -> None:
    provenances = {source.provenance for source in resolution_balises.catalogue()}
    assert provenances <= set(PROVENANCES_BALISE)
    assert all(
        source.intervenant is (source.provenance == "intervenant")
        for source in resolution_balises.catalogue()
    )


def test_nfr05_seules_les_proprietes_designees_par_les_balises_sont_demandees() -> None:
    """Ce que la génération demande à HubSpot, par provenance, et rien de plus."""
    requises = resolution_balises.proprietes_requises(
        [
            Balise("a", "hubspot.entreprise.name"),
            Balise("b", " hubspot.entreprise.secteur "),
            Balise("c", "hubspot.entreprise.name", FORMAT_BALISE_TEXTE),
            Balise("d", "hubspot.signataire.jobtitle"),
            Balise("e", "entreprise.nom"),
            Balise("f", None),
            Balise("g", "hubspot.etude.numero"),
        ]
    )

    assert requises == {"entreprise": {"name", "secteur"}, "signataire": {"jobtitle"}}
    assert resolution_balises.proprietes_requises([Balise("n", "etude.numero")]) == {}


def test_gen02_une_propriete_du_portail_se_lit_sur_l_objet_de_sa_provenance() -> None:
    """Le client, le signataire et le payeur sont désignés par leur rôle sur la transaction,
    puis lus parmi les contacts ; l'intervenant est le contact du document."""
    portail = Portail(
        transaction={"code_projet": "P-12"},
        entreprise={"siret": "12345678900011"},
        contacts={
            "C-1": {"jobtitle": "DSI"},
            "C-3": {"jobtitle": "Directeur"},
            INTERVENANT: {"ecole": "INSA Lyon"},
        },
    )

    assert _du_portail("hubspot.transaction.code_projet", FORMAT_BALISE_TEXTE, portail) == "P-12"
    assert _du_portail("hubspot.entreprise.siret", FORMAT_BALISE_TEXTE, portail) == (
        "12345678900011"
    )
    assert _du_portail("hubspot.client.jobtitle", FORMAT_BALISE_TEXTE, portail) == "DSI"
    assert _du_portail("hubspot.signataire.jobtitle", FORMAT_BALISE_TEXTE, portail) == "Directeur"
    assert (
        _du_portail(
            "hubspot.intervenant.ecole", FORMAT_BALISE_TEXTE, portail, intervenant=intervenant()
        )
        == "INSA Lyon"
    )


def test_gen02_une_option_de_liste_de_choix_s_imprime_par_son_libelle() -> None:
    """Le document imprime « Bâtiment », jamais `btp` ; un choix multiple (`a;b`) en une ligne.
    Une option supprimée depuis s'imprime telle quelle, comme HubSpot l'affiche."""
    options = {"companies": {"secteur": {"btp": "Bâtiment", "it": "Numérique"}}}

    def secteur(brut: str) -> str:
        portail = Portail(entreprise={"secteur": brut}, options=options)
        return _du_portail("hubspot.entreprise.secteur", FORMAT_BALISE_TEXTE, portail)

    assert secteur("btp") == "Bâtiment"
    assert secteur("btp;it") == "Bâtiment, Numérique"
    assert secteur("it;ancienne") == "Numérique, ancienne"
    # Sans options lues (définitions refusées), la valeur interne plutôt qu'un refus.
    assert (
        _du_portail(
            "hubspot.entreprise.secteur",
            FORMAT_BALISE_TEXTE,
            Portail(entreprise={"secteur": "btp"}),
        )
        == "btp"
    )


def test_gen02_un_montant_du_portail_arrive_en_chaine_et_s_imprime_en_euros() -> None:
    def montant(brut: str) -> str:
        portail = Portail(transaction={"budget": brut})
        return _du_portail("hubspot.transaction.budget", FORMAT_BALISE_MONTANT, portail)

    # Même typographie que tout montant du document (espaces insécables).
    assert montant("1800.5") == montant_document(1800.5)
    assert montant("1800.5").replace(" ", " ").replace("\xa0", " ") == "1 800,50 €"
    assert montant(" 42 ") == montant_document(42)


@pytest.mark.parametrize(
    ("brut", "attendu"),
    [
        ("370", "370 €"),
        ("3000", "3 000 €"),
        ("1110.0", "1 110 €"),
        ("1234.5", "1 234,50 €"),
        ("1080.25", "1 080,25 €"),
    ],
    ids=["entier", "milliers", "zero_centime", "non_entier", "centimes"],
)
def test_gen02_le_montant_court_n_ecrit_les_centimes_que_s_il_y_en_a(
    brut: str, attendu: str
) -> None:
    portail = Portail(transaction={"budget": brut})
    rendu = _du_portail("hubspot.transaction.budget", FORMAT_BALISE_MONTANT_COURT, portail)
    assert rendu.replace(" ", " ").replace("\xa0", " ") == attendu


def test_gen02_le_montant_court_et_le_montant_lisent_la_meme_source() -> None:
    """Deux balises sur `etude.montant_ht` : le budget sans centimes nuls, le récapitulatif au
    centime — aucun changement global."""
    court = valeur("etude.montant_ht", FORMAT_BALISE_MONTANT_COURT)
    assert court.replace(" ", " ").replace("\xa0", " ") == "4 205 €"
    assert valeur("etude.montant_ht", FORMAT_BALISE_MONTANT) == montant_document(4205)
    frais = valeur("transaction.montant_frais_gestion", FORMAT_BALISE_MONTANT_COURT)
    assert frais.replace("\xa0", " ") == "200 €"
    assert FORMAT_BALISE_MONTANT_COURT not in resolution_balises.formats_admis("etude.numero")


@pytest.mark.parametrize(
    ("brut", "attendu"),
    [
        ("49510408500016", "495 104 085 00016"),
        ("495 104 085 00016", "495 104 085 00016"),
        (" 4951 0408 5000 16 ", "495 104 085 00016"),
        ("495104085", "495104085"),
        ("4951040850001A", "4951040850001A"),
        ("En cours d'immatriculation", "En cours d'immatriculation"),
    ],
    ids=["colle", "deja_groupe", "mal_groupe", "siren", "lettre", "texte"],
)
def test_gen02_le_format_siret_groupe_14_chiffres_et_laisse_le_reste(
    brut: str, attendu: str
) -> None:
    portail = Portail(entreprise={"numero_siret": brut})
    rendu = _du_portail("hubspot.entreprise.numero_siret", FORMAT_BALISE_SIRET, portail)
    assert rendu.replace("\xa0", " ") == attendu


def test_gen02_un_siret_vide_est_manquant_et_le_format_ne_vaut_que_pour_le_portail() -> None:
    manque(
        "hubspot.entreprise.numero_siret",
        FORMAT_BALISE_SIRET,
        portail=Portail(entreprise={"numero_siret": "  "}),
    )
    assert FORMAT_BALISE_SIRET in resolution_balises.FORMATS_PROPRIETE
    assert FORMAT_BALISE_SIRET not in resolution_balises.formats_admis("entreprise.nom")


def test_gen18_le_format_montant_lettres_ecrit_un_montant_en_toutes_lettres() -> None:
    assert (
        valeur("transaction.montant", FORMAT_BALISE_MONTANT_LETTRES) == "mille huit cent cinq euros"
    )
    portail = Portail(transaction={"budget": "3900.5"})
    rendu = _du_portail("hubspot.transaction.budget", FORMAT_BALISE_MONTANT_LETTRES, portail)
    assert rendu == "trois mille neuf cents euros et cinquante centimes"


def test_gen18_le_format_montant_lettres_est_refuse_sur_une_source_non_monetaire() -> None:
    manquante = manque("etude.numero", FORMAT_BALISE_MONTANT_LETTRES)
    assert manquante.origine == ORIGINE_DONNEE_CONFIGURATION
    assert resolution_balises.formats_admis("etude.numero") == (FORMAT_BALISE_TEXTE,)
    assert FORMAT_BALISE_MONTANT_LETTRES not in resolution_balises.formats_admis("phases")


@pytest.mark.parametrize("brut", ["-5", "environ 2000", "inf"])
def test_gen18_un_montant_en_lettres_illisible_ou_negatif_est_manquant(brut: str) -> None:
    manque(
        "hubspot.transaction.budget",
        FORMAT_BALISE_MONTANT_LETTRES,
        portail=Portail(transaction={"budget": brut}),
    )


@pytest.mark.parametrize("brut", ["environ 2000", "inf", "nan", ""])
def test_gen04_un_montant_illisible_du_portail_est_manquant(brut: str) -> None:
    manquante = manque(
        "hubspot.transaction.budget",
        FORMAT_BALISE_MONTANT,
        portail=Portail(transaction={"budget": brut}),
    )
    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT


@pytest.mark.parametrize(
    ("brut", "attendue"),
    [
        ("2026-12-15", "15 décembre 2026"),
        ("2026-12-15T09:30:00.000Z", "15 décembre 2026"),
        # Une date et heure se lit en UTC : 23 h 30 à Rio est déjà le lendemain à Londres.
        ("2026-12-15T23:30:00-02:00", "16 décembre 2026"),
        (datetime(2026, 12, 15, 9, 30, tzinfo=UTC), "15 décembre 2026"),
        (str(int(datetime(2026, 12, 15, tzinfo=UTC).timestamp() * 1000)), "15 décembre 2026"),
    ],
    ids=["date", "iso_z", "iso_decale", "datetime", "epoch_ms"],
)
def test_gen02_une_date_du_portail_se_lit_sous_toutes_les_formes_de_hubspot(
    brut: object, attendue: str
) -> None:
    portail = Portail(transaction={"date_de_signature": brut})
    rendu = _du_portail("hubspot.transaction.date_de_signature", FORMAT_BALISE_DATE, portail)
    assert rendu == attendue


@pytest.mark.parametrize(
    "brut", ["bientôt", "15121990", "0"], ids=["texte", "sans_separateur", "zero"]
)
def test_gen04_une_date_illisible_du_portail_est_manquante(brut: str) -> None:
    """Une date saisie sans séparateur n'est pas un horodatage : imprimer le 1er janvier 1970
    dans une convention serait pire que de refuser le document."""
    manquante = manque(
        "hubspot.transaction.date_de_signature",
        FORMAT_BALISE_DATE,
        portail=Portail(transaction={"date_de_signature": brut}),
    )
    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT


def test_gen04_une_propriete_du_portail_vide_ou_non_lue_est_manquante() -> None:
    """HubSpot rend une propriété non renseignée en chaîne vide ; une propriété que le portail
    n'a pas rendue n'est pas plus remplie à blanc."""
    vide = manque(
        "hubspot.entreprise.siret", FORMAT_BALISE_TEXTE, portail=Portail(entreprise={"siret": ""})
    )
    absente = manque("hubspot.entreprise.siret", FORMAT_BALISE_TEXTE, portail=Portail())

    for manquante in (vide, absente):
        assert manquante.origine == ORIGINE_DONNEE_HUBSPOT
        assert manquante.source == "hubspot.entreprise.siret"
        assert manquante.libelle == "Entreprise - propriété HubSpot « siret »"


def test_gen04_une_propriete_d_entreprise_sans_entreprise_associee_dit_quoi_faire() -> None:
    sans_entreprise = contexte().model_copy(update={"entreprise": None})

    manquante = manque(
        "hubspot.entreprise.siret",
        FORMAT_BALISE_TEXTE,
        contexte=sans_entreprise,
        portail=Portail(entreprise={"siret": "123"}),
    )

    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT
    assert "Aucune entreprise" in manquante.message


def test_gen04_une_propriete_de_contact_suit_les_refus_du_role() -> None:
    """Rôle que personne ne tient, ou que plusieurs tiennent : jamais arbitré (§5.2)."""
    deux = [
        ContactHubSpot(hubspot_contact_id="C-3", role_metier="signataire", proprietes={}),
        ContactHubSpot(hubspot_contact_id="C-9", role_metier="signataire", proprietes={}),
    ]
    portail = Portail(contacts={"C-3": {"jobtitle": "Un"}, "C-9": {"jobtitle": "Deux"}})

    personne = manque("hubspot.payeur.jobtitle", FORMAT_BALISE_TEXTE, portail=portail)
    plusieurs = manque(
        "hubspot.signataire.jobtitle",
        FORMAT_BALISE_TEXTE,
        contexte=contexte(contacts=deux),
        portail=portail,
    )

    assert "« payeur »" in personne.message
    assert "Plusieurs contacts" in plusieurs.message


def test_gen04_une_propriete_d_intervenant_hors_document_intervenant_est_a_retirer() -> None:
    manquante = manque(
        "hubspot.intervenant.ecole",
        FORMAT_BALISE_TEXTE,
        portail=Portail(contacts={INTERVENANT: {"ecole": "INSA Lyon"}}),
    )

    assert manquante.origine == ORIGINE_DONNEE_CONFIGURATION
    assert "document intervenant" in manquante.message


@pytest.mark.parametrize(
    "source",
    ["hubspot.transaction.code_projet", "hubspot.entreprise.siret", "hubspot.client.jobtitle"],
)
def test_gen04_hubspot_muet_n_est_pas_une_propriete_a_renseigner(source: str) -> None:
    """Le service est pur et ne ment pas : une propriété non lue n'est pas « à renseigner »."""
    manquante = manque(
        source,
        FORMAT_BALISE_TEXTE,
        contexte=contexte(sources_indisponibles=[SERVICE_HUBSPOT]),
        portail=Portail(),
    )

    assert "n'a pas répondu" in manquante.message


# --------------------------------------------------------------------------------------
# Civilité des personnes (décision du 2026-10-20)
# --------------------------------------------------------------------------------------


def _signataire(**proprietes: str) -> list[ContactHubSpot]:
    return [
        ContactHubSpot(
            hubspot_contact_id="C-3",
            role_metier="signataire",
            proprietes={"firstname": "Bruno", "lastname": "Client", **proprietes},
        )
    ]


def _chef_projet(**champs: str | None) -> resolution_balises.ContactsEtic:
    membre = resolution_balises.MembreEtic(nom_affiche="Bérénice Temoinvald", **champs)
    return resolution_balises.ContactsEtic(
        membres={resolution_balises.CONTACT_ETIC_CHEF_PROJET: membre}
    )


def _president(genre: str | None) -> ContexteEtude:
    officier = _officier("Noa", "Petit", "president", "Président", "president")
    return contexte(
        officiers=OfficiersAnnuaire(president=officier.model_copy(update={"genre": genre}))
    )


@pytest.mark.parametrize(
    ("option", "courte", "longue"), [("M.", "M.", "Monsieur"), ("Mme.", "Mme", "Madame")]
)
def test_civilite_d_un_contact_suit_civilite_contact(option: str, courte: str, longue: str) -> None:
    """Les deux options de « Civilité contact » du portail d'ETIC, `M.` et `Mme.`."""
    vue = contexte(contacts=_signataire(civilite_contact=option))
    assert valeur("signataire.civilite", FORMAT_BALISE_TEXTE, contexte=vue) == courte
    assert valeur("signataire.civilite_longue", FORMAT_BALISE_TEXTE, contexte=vue) == longue
    sien = intervenant(civilite=option)
    assert valeur("intervenant.civilite", FORMAT_BALISE_TEXTE, intervenant=sien) == courte
    assert valeur("intervenant.civilite_longue", FORMAT_BALISE_TEXTE, intervenant=sien) == longue


@pytest.mark.parametrize(
    ("genre", "courte", "longue"), [("male", "M.", "Monsieur"), ("female", "Mme", "Madame")]
)
def test_civilite_d_un_membre_suit_son_genre_dans_l_annuaire(
    genre: str, courte: str, longue: str
) -> None:
    vue = _president(genre)
    assert valeur("president.civilite", FORMAT_BALISE_TEXTE, contexte=vue) == courte
    assert valeur("president.civilite_longue", FORMAT_BALISE_TEXTE, contexte=vue) == longue
    contacts = _chef_projet(genre=genre)
    for forme, attendu in (("civilite", courte), ("civilite_longue", longue)):
        source = f"contacts.chef_projet.{forme}"
        assert valeur(source, FORMAT_BALISE_TEXTE, contacts_etic=contacts) == attendu


@pytest.mark.parametrize("proprietes", [{}, {"civilite_contact": ""}, {"civilite_contact": " "}])
def test_civilite_vide_d_un_contact_refuse_et_dit_ou_la_choisir(proprietes: dict[str, str]) -> None:
    vue = contexte(contacts=_signataire(**proprietes))
    manquante = manque("signataire.civilite", FORMAT_BALISE_TEXTE, contexte=vue)
    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT
    assert manquante.message == (
        "La civilité du signataire, Bruno Client, n'est pas renseignée : choisissez-la dans "
        "« Civilité contact » sur sa fiche contact dans HubSpot, puis relancez la génération."
    )
    assert not MOTIF_INTERDIT.search(manquante.message)


def test_civilite_inconnue_d_un_contact_refuse_comme_une_vide() -> None:
    """Une option ajoutée au portail (« Dr ») ne s'imprime pas à la place de M. ou Mme."""
    manquante = manque(
        "signataire.civilite_longue",
        FORMAT_BALISE_TEXTE,
        contexte=contexte(contacts=_signataire(civilite_contact="Dr")),
    )
    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT
    assert "vaut « Dr », ni Monsieur ni Madame" in manquante.message
    assert "« Civilité contact »" in manquante.message


def test_civilite_d_un_intervenant_sans_valeur_le_nomme() -> None:
    manquante = manque(
        "intervenant.civilite", FORMAT_BALISE_TEXTE, intervenant=intervenant(civilite=None)
    )
    assert manquante.message.startswith(
        "La civilité de l'intervenant, Camille Durand, n'est pas renseignée"
    )


@pytest.mark.parametrize("genre", [None, "", "autre"])
def test_civilite_vide_d_un_membre_renvoie_a_sa_fiche_etic_members(genre: str | None) -> None:
    manquante = manque("president.civilite", FORMAT_BALISE_TEXTE, contexte=_president(genre))
    assert manquante.origine == ORIGINE_DONNEE_ANNUAIRE
    assert manquante.message == (
        "La civilité de Noa Petit (président) n'est pas renseignée sur sa fiche ETIC Members : "
        "complétez-la, puis relancez la génération."
    )
    contacts = _chef_projet(genre=genre)
    manquante = manque("contacts.chef_projet.civilite", FORMAT_BALISE_TEXTE, contacts_etic=contacts)
    assert manquante.origine == ORIGINE_DONNEE_ANNUAIRE
    assert "de Bérénice Temoinvald (chef de projet)" in manquante.message
    assert "fiche ETIC Members" in manquante.message


def test_civilite_d_un_siege_vacant_dit_que_le_poste_n_est_pas_pourvu() -> None:
    """Un siège vacant reste un siège vacant : pas une civilité à compléter."""
    manquante = manque("tresorier.civilite", FORMAT_BALISE_TEXTE)
    assert "civilité" not in manquante.message


def test_civilite_des_intervenants_de_l_etude_element_par_element() -> None:
    camille = ContactHubSpot(
        hubspot_contact_id=INTERVENANT,
        role_metier="intervenant",
        proprietes={"firstname": "Camille", "lastname": "Durand", "civilite_contact": "Mme."},
    )
    vue = contexte(contacts=[camille])
    assert valeur("intervenants[1].civilite", FORMAT_BALISE_TEXTE, contexte=vue) == "Mme"
    assert valeur("intervenants[].civilite_longue", FORMAT_BALISE_LISTE, contexte=vue) == "Madame"

    sans = contexte(contacts=[camille.model_copy(update={"proprietes": {"firstname": "Camille"}})])
    for source, format_ in (
        ("intervenants[1].civilite", FORMAT_BALISE_TEXTE),
        ("intervenants[].civilite", FORMAT_BALISE_LISTE),
    ):
        manquante = manque(source, format_, contexte=sans)
        assert "« Civilité contact »" in manquante.message, source


def test_un_intervenant_de_l_etude_sans_jeh_dit_pourquoi_sans_le_nommer() -> None:
    """Un intervenant rattaché à aucune phase : refus (un contrat n'imprime pas « 0 JEH »), avec
    sa raison plutôt que la phrase générique de l'analyse, et sans son nom (NFR-05)."""
    sans_phase = "C-INT-2"
    personnes = {
        "intervenants": [
            {"hubspot_contact_id": INTERVENANT, "taux_retribution": 0.55},
            {"hubspot_contact_id": sans_phase, "taux_retribution": 0.55},
        ],
        "clients": [{"hubspot_contact_id": "C-1"}],
    }
    contacts = [
        ContactHubSpot(
            hubspot_contact_id=sans_phase,
            role_metier="intervenant",
            proprietes={"firstname": "Bérénice", "lastname": "Temoinvald"},
        )
    ]
    vue = contexte(payload=_payload(personnes=personnes), contacts=contacts)
    assert valeur("intervenants[1].nb_jeh", FORMAT_BALISE_TEXTE, contexte=vue) == "10"
    for source, format_ in (
        ("intervenants[2].nb_jeh", FORMAT_BALISE_TEXTE),
        ("intervenants[].nb_jeh", FORMAT_BALISE_LISTE),
    ):
        manquante = manque(source, format_, contexte=vue)
        assert manquante.origine == ORIGINE_DONNEE_PHASAGE, source
        assert "n'a de JEH sur aucune phase" in manquante.message, source
        assert "Temoinvald" not in manquante.message, source


@pytest.mark.parametrize(("genre", "titre"), [("male", "Président"), ("female", "Présidente")])
def test_titre_du_president_s_accorde_a_son_genre(genre: str, titre: str) -> None:
    assert valeur("president.titre", FORMAT_BALISE_TEXTE, contexte=_president(genre)) == titre


def test_titre_d_un_dirigeant_sans_civilite_renvoie_a_sa_fiche_et_un_siege_vacant_le_dit() -> None:
    manquante = manque("president.titre", FORMAT_BALISE_TEXTE, contexte=_president(None))
    assert manquante.origine == ORIGINE_DONNEE_ANNUAIRE
    assert "fiche ETIC Members" in manquante.message
    vacant = manque("tresorier.titre", FORMAT_BALISE_TEXTE)
    assert "civilité" not in vacant.message
    assert resolution_balises.source_connue("secretaire_general.titre")


def _intervenant_etude(contact_id: str, prenom: str, nom: str, civilite: str) -> ContactHubSpot:
    return ContactHubSpot(
        hubspot_contact_id=contact_id,
        role_metier="intervenant",
        proprietes={"firstname": prenom, "lastname": nom, "civilite_contact": civilite},
    )


def test_intervenants_en_une_phrase_chacun_avec_sa_civilite() -> None:
    source = "etude.intervenants_civilite_nom"
    personnes = {
        "intervenants": [
            {"hubspot_contact_id": INTERVENANT, "taux_retribution": 0.55},
            {"hubspot_contact_id": "C-INT-2", "taux_retribution": 0.55},
        ],
        "clients": [{"hubspot_contact_id": "C-1"}],
    }
    paul = _intervenant_etude(INTERVENANT, "Paul", "Roy", "M.")
    lea = _intervenant_etude("C-INT-2", "Léa", "Martin", "Mme.")
    vue = contexte(payload=_payload(personnes=personnes), contacts=[paul, lea])
    assert valeur(source, FORMAT_BALISE_TEXTE, contexte=vue) == "M. Paul ROY et Mme Léa MARTIN"
    seule = _intervenant_etude(INTERVENANT, "Léa", "Martin", "Mme.")
    assert valeur(source, FORMAT_BALISE_TEXTE, contexte=contexte(contacts=[seule])) == (
        "Mme Léa MARTIN"
    )
    # Un seul sans civilité refuse le tout, en disant où la choisir.
    sans = lea.model_copy(update={"proprietes": {"firstname": "Léa", "lastname": "Martin"}})
    vue = contexte(payload=_payload(personnes=personnes), contacts=[paul, sans])
    assert "« Civilité contact »" in manque(source, FORMAT_BALISE_TEXTE, contexte=vue).message
    # Un contact dissocié de la transaction le dit, sans masquer la civilité manquante d'un autre.
    vue = contexte(payload=_payload(personnes=personnes), contacts=[lea])
    assert "n'est plus associé" in manque(source, FORMAT_BALISE_TEXTE, contexte=vue).message
    autre = _intervenant_etude(INTERVENANT, "Paul", "", "M.")
    vue = contexte(payload=_payload(personnes=personnes), contacts=[autre, sans])
    assert "« Civilité contact »" in manque(source, FORMAT_BALISE_TEXTE, contexte=vue).message
    # Ni à une étude sans intervenant, ni réservée aux documents intervenant.
    vide = {"intervenants": [], "clients": [{"hubspot_contact_id": "C-1"}]}
    vue = contexte(payload=_payload(personnes=vide))
    assert "aucun intervenant" in manque(source, FORMAT_BALISE_TEXTE, contexte=vue).message
    assert not resolution_balises.source_intervenant(source)


def test_chaque_personne_a_ses_deux_balises_de_civilite() -> None:
    personnes = (
        "client",
        "signataire",
        "payeur",
        "intervenant",
        "president",
        "secretaire_general",
        "tresorier",
        "contacts.chef_projet",
        "contacts.responsable_suivi",
    )
    for personne in personnes:
        for forme in ("civilite", "civilite_longue"):
            assert resolution_balises.source_connue(f"{personne}.{forme}"), personne
    assert resolution_balises.source_intervenant("intervenant.civilite_longue")
    champs = resolution_balises.COLLECTIONS["intervenants"].champs
    assert {"civilite", "civilite_longue"} <= set(champs)
