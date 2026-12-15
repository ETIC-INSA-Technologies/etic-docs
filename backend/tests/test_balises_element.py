"""Balises d'élément des rendus — GEN-09, GEN-04 (cahier §5.7).

Un rendu reproduit un modèle pour chaque élément d'une liste ; le modèle porte des balises
`<élément>.<champ>` (`{{phase.titre}}`). Ces tests éprouvent le contrat que l'exécuteur des rendus
consomme (`elements`, `texte_element`, `ElementsResolus`) : chaque liste, un champ manquant, un
index hors bornes, le format de chaque champ — et surtout qu'un champ d'élément se lit
**exactement** comme la source indexée équivalente (`phases[2].titre`), textes et manques compris.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.core import libelles
from app.core.constants import (
    FORMAT_BALISE_LISTE,
    FORMAT_BALISE_MONTANT,
    FORMAT_BALISE_MONTANT_COURT,
    FORMAT_BALISE_MONTANT_LETTRES,
    ORIGINE_DONNEE_HUBSPOT,
    ORIGINE_DONNEE_PHASAGE,
    ORIGINE_DONNEE_RETRIBUTION,
)
from app.core.typographie import FINE_INSECABLE, INSECABLE, montant_document, montant_ecran
from app.integrations.base import SERVICE_HUBSPOT
from app.schemas.contexte import ContactHubSpot, ContexteEtude
from app.services import resolution_balises
from app.services.resolution_balises import (
    DonneeManquante,
    ElementConcerne,
    ElementManquantError,
    analyser_balise_element,
    champs_element,
    elements,
    manquante_liste_vide,
    regrouper_manquantes,
    texte_element,
)
from tests.reglages_generation import contexte_generation
from tests.test_resolution_balises import INTERVENANT, Balise, _payload, contexte

LISTES = ("phases", "livrables", "elements_client", "intervenants")


def _contacts(*, avec_intervenant: bool = True) -> list[ContactHubSpot]:
    contacts = [
        ContactHubSpot(
            hubspot_contact_id="C-1",
            role_metier="client",
            proprietes={"firstname": "Alice", "lastname": "Martin"},
        )
    ]
    if avec_intervenant:
        contacts.append(
            ContactHubSpot(
                hubspot_contact_id=INTERVENANT,
                role_metier="intervenant",
                proprietes={
                    "firstname": "Camille",
                    "lastname": "Durand",
                    "email": "camille@exemple.fr",
                    "phone": "",
                },
            )
        )
    return contacts


def _vue(etude: ContexteEtude | None = None) -> Any:
    """La vue d'une résolution, comme la génération la tient : celle de `resoudre`."""
    vue = resolution_balises.resoudre(
        etude or contexte(contacts=_contacts()), [], generation=contexte_generation()
    ).vue
    assert vue is not None
    return vue


# --------------------------------------------------------------------------------------
# Grammaire
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cle", "attendu"),
    [
        ("phase.titre", ("phases", "titre")),
        ("phase.prix_phase", ("phases", "prix_phase")),
        ("livrable.format", ("livrables", "format")),
        ("element_client.nom", ("elements_client", "nom")),
        ("intervenant.nom_complet", ("intervenants", "nom_complet")),
        (" phase.titre ", ("phases", "titre")),
    ],
)
def test_gen09_une_balise_d_element_designe_une_liste_et_un_champ(
    cle: str, attendu: tuple[str, str]
) -> None:
    assert analyser_balise_element(cle) == attendu


@pytest.mark.parametrize(
    "cle",
    [
        "phase.couleur",  # champ que la liste ne déclare pas
        "phases.titre",  # la liste, pas l'élément
        "intervenant.phases",  # collection de l'intervenant désigné, pas un champ d'élément
        "intervenant.adresse",  # donnée d'un document intervenant, jamais d'un élément
        "phase",
        "Phase.titre",
        "phase.titre.court",
        "numero_etude",
        "",
    ],
)
def test_gen09_une_cle_hors_grammaire_n_est_pas_une_balise_d_element(cle: str) -> None:
    assert analyser_balise_element(cle) is None


def test_gen09_chaque_liste_declare_ses_champs_et_son_element() -> None:
    assert dict(resolution_balises.LISTES_PAR_ELEMENT) == {
        "phase": "phases",
        "livrable": "livrables",
        "element_client": "elements_client",
        "intervenant": "intervenants",
        # Les phases de l'intervenant désigné d'un RM (décision du 2026-10-20).
        "phase_intervenant": "intervenant.phases",
    }
    assert {"titre", "prix_phase", "date_debut", "duree_semaines", "livrables"} <= champs_element(
        "phases"
    )
    # Les champs d'une phase, plus ceux de l'intervenant sur cette phase.
    assert champs_element("intervenant.phases") == champs_element("phases") | {
        "jeh_intervenant",
        "retribution",
    }
    assert champs_element("livrables") >= {"nom", "format"}
    assert champs_element("intervenants") == {
        "prenom",
        "nom",
        "nom_complet",
        "email",
        "telephone",
        "civilite",
        "civilite_longue",
        "nb_jeh",
    }


@pytest.mark.parametrize("liste", ["phase_intervenant", "phase", "inconnue"])
def test_gen09_une_liste_que_ne_composent_pas_les_rendus_est_une_faute_du_code(liste: str) -> None:
    with pytest.raises(KeyError):
        champs_element(liste)
    with pytest.raises(KeyError):
        elements(liste, _vue())


# --------------------------------------------------------------------------------------
# Nombre d'éléments
# --------------------------------------------------------------------------------------


def test_gen09_chaque_liste_compte_ses_elements() -> None:
    vue = _vue()
    assert {liste: elements(liste, vue) for liste in LISTES} == {
        "phases": 2,
        "livrables": 2,
        "elements_client": 1,
        "intervenants": 1,
    }


def test_gen14_une_liste_vide_compte_zero_et_l_executeur_decide() -> None:
    """Vide n'est pas illisible : une liste facultative retire son bloc (GEN-14)."""
    vue = _vue(contexte(payload=_payload(elements_client=[]), contacts=_contacts()))
    assert elements("elements_client", vue) == 0


def test_gen04_une_liste_vide_non_facultative_dit_ce_que_dit_la_source_entiere() -> None:
    """Le refus d'une liste vide est celui de la balise `{{phases}}` sur une étude sans phase."""
    resolution = resolution_balises.resoudre(
        contexte(payload=_payload(phases=[])),
        [Balise("phases", "phases", "liste")],
        generation=contexte_generation(),
    )
    (attendue,) = resolution.manquantes
    assert manquante_liste_vide("phases") == attendue


def test_gen04_hubspot_indisponible_rend_l_equipe_illisible_pas_vide() -> None:
    vue = _vue(
        contexte(contacts=[], sources_indisponibles=[SERVICE_HUBSPOT]),
    )
    manquante = elements("intervenants", vue)
    assert isinstance(manquante, DonneeManquante)
    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT
    assert "n'a pas répondu" in manquante.message


# --------------------------------------------------------------------------------------
# Texte d'un champ
# --------------------------------------------------------------------------------------


def test_gen09_chaque_champ_se_rend_dans_le_format_de_son_entree() -> None:
    vue = _vue()
    assert texte_element("phases", 0, "titre", vue) == "Étude de l'existant"
    assert texte_element("phases", 1, "prix_phase", vue) == montant_document(2400.0)
    assert texte_element("phases", 0, "date_debut", vue) == "2 septembre 2026"
    assert texte_element("phases", 0, "nb_jeh", vue) == "4"
    assert texte_element("livrables", 0, "format", vue) == "Figma"
    assert texte_element("elements_client", 0, "nom", vue) == "Charte graphique"
    assert texte_element("intervenants", 0, "nom_complet", vue) == "Camille DURAND"
    assert texte_element("intervenants", 0, "nb_jeh", vue) == "10"


@pytest.mark.parametrize("liste", LISTES)
def test_gen09_un_champ_d_element_se_lit_comme_la_source_indexee(liste: str) -> None:
    """Mêmes textes, mêmes manques que `<liste>[rang].<champ>` : la grammaire d'élément n'ajoute
    aucune règle de rendu, seulement une façon de nommer."""
    vue = _vue()
    nombre = elements(liste, vue)
    assert isinstance(nombre, int)
    assert nombre > 0
    collection = resolution_balises.COLLECTIONS[liste]
    for index in range(nombre):
        for champ, entree in collection.champs.items():
            source = f"{liste}[{index + 1}].{champ}"
            resolution = resolution_balises.resoudre(
                vue.contexte,
                [Balise("b", source, entree.format_defaut)],
                generation=contexte_generation(),
            )
            obtenu = texte_element(liste, index, champ, vue)
            if resolution.manquantes:
                (attendue,) = resolution.manquantes
                assert isinstance(obtenu, DonneeManquante), (source, obtenu)
                assert obtenu.cle == f"{collection.element}.{champ}"
                assert (obtenu.source, obtenu.libelle, obtenu.origine, obtenu.message) == (
                    attendue.source,
                    attendue.libelle,
                    attendue.origine,
                    attendue.message,
                )
            else:
                assert obtenu == resolution.valeurs["b"], source


def _phases_en_semaines() -> list[dict[str, Any]]:
    return [
        {"numero": numero, "titre": f"Phase {numero}", "nb_jeh": 2, "prix_jeh": 400.0, **semaines}
        for numero, semaines in (
            (1, {"semaine_debut": 1, "semaine_fin": 2}),
            (2, {"semaine_debut": 3, "semaine_fin": 5}),
            (3, {"semaine_debut": 6, "semaine_fin": 8}),
        )
    ]


def test_gen16_la_livraison_d_un_element_client_est_le_debut_de_sa_premiere_phase() -> None:
    """Calculée, jamais stockée : la première de ses phases dans l'ordre des phases (la 2, quoi
    qu'il cite d'abord), qui commence le lundi de la semaine 3 — signature le mardi 1er
    septembre 2026, semaine 1 le lundi 7."""
    vue = _vue(
        contexte(
            payload=_payload(
                phases=_phases_en_semaines(),
                elements_client=[{"nom": "Charte", "phases": [3, 2]}],
            ),
            contacts=_contacts(),
        )
    )

    assert texte_element("elements_client", 0, "date_livraison", vue) == "21 septembre 2026"
    assert texte_element("elements_client", 0, "semaine_livraison", vue) == "3"


def test_gen16_avant_la_signature_seule_la_semaine_de_livraison_est_connue() -> None:
    vue = _vue(
        contexte(
            payload=_payload(
                dates={"signature": None, "fin_etude": None},
                phases=_phases_en_semaines(),
                elements_client=[{"nom": "Charte", "phases": [1]}],
            ),
            contacts=_contacts(),
        )
    )

    manquante = texte_element("elements_client", 0, "date_livraison", vue)
    assert isinstance(manquante, DonneeManquante)
    assert manquante.cle == "element_client.date_livraison"
    assert texte_element("elements_client", 0, "semaine_livraison", vue) == "1"


def test_gen04_un_element_sans_valeur_requise_est_une_donnee_manquante() -> None:
    """Le second livrable n'a pas d'utilisation : manquante, nommée avec son rang (à partir de
    1)."""
    manquante = texte_element("livrables", 1, "utilisation", _vue())
    assert isinstance(manquante, DonneeManquante)
    assert manquante.cle == "livrable.utilisation"
    assert manquante.source == "livrables[2].utilisation"
    assert manquante.libelle == "Livrable - utilisation n° 2"
    assert manquante.origine == ORIGINE_DONNEE_PHASAGE


def test_gen04_les_manques_d_un_meme_champ_se_regroupent_dans_l_ordre_de_la_liste() -> None:
    """Relevés dans n'importe quel ordre ; une donnée hors liste reste à part, à sa place."""
    vue = _vue()
    premier, second = (texte_element("livrables", rang, "utilisation", vue) for rang in (0, 1))
    assert isinstance(premier, DonneeManquante)
    assert isinstance(second, DonneeManquante)
    vide = manquante_liste_vide("phases")

    groupe, autre = regrouper_manquantes([second, vide, premier])

    assert groupe.libelle == "Livrable - utilisation"
    assert "Manque pour : « Maquettes », « Code source »." in groupe.message
    assert autre == vide


def test_gen08_un_groupe_garde_le_bouton_qui_mene_au_reglage() -> None:
    """Le bouton se lit dans la phrase d'action, que le message du groupe ne porte plus seule."""
    taux = DonneeManquante(
        cle="phase_intervenant.retribution",
        source="intervenant.phases[1].retribution",
        libelle="Phase - rétribution n° 1",
        origine=ORIGINE_DONNEE_RETRIBUTION,
        message=libelles.ACTIONS_ORIGINE_DONNEE[ORIGINE_DONNEE_RETRIBUTION],
        element=ElementConcerne("Phase - rétribution", 0, "« Étude »"),
    )
    assert taux.destination is not None

    (groupe,) = regrouper_manquantes([taux])

    assert groupe.destination == taux.destination


@pytest.mark.parametrize("format_", [None, "", "  "])
def test_gen04_un_format_absent_s_imprime_vide(format_: str | None) -> None:
    """Le format est facultatif : un livrable ou un élément à fournir sans format ne bloque
    jamais la génération."""
    vue = _vue(
        contexte(
            payload=_payload(
                livrables=[{"nom": "Code source", "format": format_, "phase": 1}],
                elements_client=[{"nom": "Accès serveur", "format": format_, "phases": [1]}],
            ),
            contacts=_contacts(),
        )
    )
    assert texte_element("livrables", 0, "format", vue) == ""
    assert texte_element("elements_client", 0, "format", vue) == ""


def test_gen04_un_intervenant_que_hubspot_n_associe_plus_n_a_pas_d_identite() -> None:
    vue = _vue(contexte(contacts=_contacts(avec_intervenant=False)))
    assert elements("intervenants", vue) == 1
    manquante = texte_element("intervenants", 0, "nom", vue)
    assert isinstance(manquante, DonneeManquante)
    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT
    # Ses JEH, eux, viennent du JSON d'étude.
    assert texte_element("intervenants", 0, "nb_jeh", vue) == "10"


def test_gen08_l_equipe_de_l_etude_n_expose_pas_le_taux_de_retribution() -> None:
    """La liste se lit dans une PC ou une CE, qui n'affichent jamais la part du JEH revenant à
    l'intervenant : le taux reste une donnée de l'intervenant désigné."""
    assert analyser_balise_element("intervenant.taux_retribution") is None
    assert not resolution_balises.source_connue("intervenants[].taux_retribution")


@pytest.mark.parametrize("index", [-1, 2, 99])
def test_gen09_un_index_hors_bornes_est_une_faute_de_l_appelant(index: int) -> None:
    with pytest.raises(IndexError):
        texte_element("phases", index, "titre", _vue())


def test_gen09_un_champ_que_la_liste_ne_declare_pas_est_une_faute_de_l_appelant() -> None:
    with pytest.raises(KeyError):
        texte_element("elements_client", 0, "phase", _vue())


def test_gen04_un_champ_d_une_liste_illisible_dit_pourquoi_la_liste_manque() -> None:
    vue = _vue(contexte(contacts=[], sources_indisponibles=[SERVICE_HUBSPOT]))
    manquante = texte_element("intervenants", 0, "nom", vue)
    assert isinstance(manquante, DonneeManquante)
    assert manquante.cle == "intervenants"


# --------------------------------------------------------------------------------------
# L'adaptateur de l'exécuteur des rendus
# --------------------------------------------------------------------------------------


def test_gen09_la_resolution_fournit_les_elements_sans_relire_le_contexte() -> None:
    resolution = resolution_balises.resoudre(
        contexte(contacts=_contacts()), [], generation=contexte_generation()
    )
    fournisseur = resolution.fournisseur()

    assert fournisseur.nombre("phases") == 2
    assert fournisseur.texte("phases", 1, "titre") == "Développement"
    assert fournisseur.tolerant is False
    with pytest.raises(ElementManquantError) as refus:
        fournisseur.liste_vide("livrables")
    assert refus.value.manquante == manquante_liste_vide("livrables")  # type: ignore[attr-defined]


def test_gen04_l_adaptateur_leve_la_donnee_manquante_au_lieu_de_la_rendre() -> None:
    fournisseur = resolution_balises.resoudre(
        contexte(), [], generation=contexte_generation()
    ).fournisseur()
    with pytest.raises(ElementManquantError) as leve:
        fournisseur.texte("livrables", 1, "utilisation")
    assert leve.value.manquante.cle == "livrable.utilisation"

    hubspot_muet = resolution_balises.resoudre(
        contexte(contacts=[], sources_indisponibles=[SERVICE_HUBSPOT]),
        [],
        generation=contexte_generation(),
    ).fournisseur()
    with pytest.raises(ElementManquantError) as leve:
        hubspot_muet.nombre("intervenants")
    assert leve.value.manquante.cle == "intervenants"


def test_gen04_ajouter_une_donnee_manquante_garde_la_vue() -> None:
    resolution = resolution_balises.resoudre(contexte(), [], generation=contexte_generation())
    ajoutee = DonneeManquante(
        cle="x", source=None, libelle="X", origine=ORIGINE_DONNEE_HUBSPOT, message="m"
    )

    completee = resolution.avec_manquantes(ajoutee)

    assert completee.manquantes == (ajoutee,)
    assert completee.vue is resolution.vue
    assert completee.fournisseur().nombre("phases") == 2


def test_une_resolution_construite_sans_vue_ne_fournit_aucun_element() -> None:
    with pytest.raises(ValueError, match="pas de vue"):
        resolution_balises.Resolution().fournisseur()


# --------------------------------------------------------------------------------------
# Phases offertes et optionnelles (GEN-16)
# --------------------------------------------------------------------------------------


def _phases_gen16(*, prix_jeh_facturee: float = 400.0, prix_jeh_offerte: float = 400.0):
    """Une phase facturée, une offerte (à 0 JEH), une optionnelle à 300 €."""
    return contexte(
        payload=_payload(
            phases=[
                {"numero": 1, "titre": "Réalisation", "nb_jeh": 4, "prix_jeh": prix_jeh_facturee},
                {
                    "numero": 2,
                    "titre": "Formation",
                    "nb_jeh": 0,
                    "prix_jeh": prix_jeh_offerte,
                    "offerte": True,
                },
                {
                    "numero": 3,
                    "titre": "Maintenance",
                    "nb_jeh": 1,
                    "prix_jeh": 300.0,
                    "optionnelle": True,
                },
            ]
        ),
        contacts=_contacts(),
    )


def test_gen16_une_phase_offerte_s_imprime_offert_dans_tous_ses_formats() -> None:
    """Balise d'élément, source indexée en chiffres et en lettres, projection, ligne de liste :
    « OFFERT » partout, jamais le prix calculé de la phase."""
    etude = _phases_gen16()
    resolution = resolution_balises.resoudre(
        etude,
        [
            Balise("chiffres", "phases[2].prix_phase", FORMAT_BALISE_MONTANT),
            Balise("lettres", "phases[2].prix_phase", FORMAT_BALISE_MONTANT_LETTRES),
            Balise("projection", "phases[].prix_phase", FORMAT_BALISE_LISTE),
            Balise("liste", "phases", FORMAT_BALISE_LISTE),
        ],
        generation=contexte_generation(),
    )

    assert resolution.manquantes == ()
    assert resolution.valeurs["chiffres"] == resolution_balises.LIBELLE_OFFERT == "OFFERT"
    assert resolution.valeurs["lettres"] == "OFFERT"
    assert resolution.valeurs["projection"].split("\n")[1] == "OFFERT"
    assert resolution.valeurs["liste"].split("\n")[1] == "Phase 2 - Formation : OFFERT"
    vue = resolution.vue
    assert texte_element("phases", 1, "prix_phase", vue) == "OFFERT"
    assert resolution.fournisseur().texte("phases", 1, "prix_phase") == "OFFERT"


def test_gen16_une_phase_offerte_sans_prix_s_imprime_aussi_offert() -> None:
    vue = _vue(_phases_gen16(prix_jeh_offerte=0.0))
    assert texte_element("phases", 1, "prix_phase", vue) == "OFFERT"


def test_gen16_une_phase_optionnelle_garde_son_prix() -> None:
    vue = _vue(_phases_gen16())
    assert texte_element("phases", 2, "prix_phase", vue) == montant_document(300.0)
    assert texte_element("phases", 0, "prix_phase", vue) == montant_document(1600.0)


def test_15_26_une_phase_payante_porte_ses_jeh_en_estimation_et_au_budget() -> None:
    """Au budget, les cases au format des commerciaux : « 4 JEH », « 400 € », « 1 600 € » ;
    ailleurs, le prix de la phase garde ses centimes."""
    vue = _vue(_phases_gen16())
    assert texte_element("phases", 0, "estimation", vue) == f"4{INSECABLE}JEH"
    assert texte_element("phases", 0, "nb_jeh_budget", vue) == f"4{INSECABLE}JEH"
    assert texte_element("phases", 0, "prix_jeh_budget", vue) == montant_ecran(400.0)
    assert texte_element("phases", 0, "prix_phase_budget", vue) == montant_ecran(1600.0)
    assert montant_ecran(1600.0) == f"1{FINE_INSECABLE}600{INSECABLE}€"
    assert texte_element("phases", 0, "prix_phase", vue) == montant_document(1600.0)
    # Une phase optionnelle est proposée à son prix : elle garde ses JEH et son prix du JEH.
    assert texte_element("phases", 2, "estimation", vue) == f"1{INSECABLE}JEH"
    assert texte_element("phases", 2, "nb_jeh_budget", vue) == f"1{INSECABLE}JEH"
    assert texte_element("phases", 2, "prix_jeh_budget", vue) == montant_ecran(300.0)
    assert texte_element("phases", 2, "prix_phase_budget", vue) == montant_ecran(300.0)


def test_budget_un_prix_non_entier_garde_ses_centimes() -> None:
    etude = contexte(
        payload=_payload(
            phases=[{"numero": 1, "titre": "Réalisation", "nb_jeh": 3, "prix_jeh": 370.5}]
        ),
        contacts=_contacts(),
    )
    vue = _vue(etude)
    assert texte_element("phases", 0, "prix_jeh_budget", vue) == f"370,50{INSECABLE}€"
    assert texte_element("phases", 0, "prix_phase_budget", vue) == (
        f"1{FINE_INSECABLE}111,50{INSECABLE}€"
    )


def test_15_26_une_phase_offerte_porte_offerte_au_budget_sans_donnee_manquante() -> None:
    """« OFFERT » pour estimation ; « OFFERTE » dans les trois cases du budget, en tout format
    de montant — pas une donnée manquante."""
    etude = _phases_gen16()
    resolution = resolution_balises.resoudre(
        etude,
        [
            Balise("estimation", "phases[2].estimation"),
            Balise("nb", "phases[2].nb_jeh_budget"),
            Balise("prix", "phases[2].prix_jeh_budget", FORMAT_BALISE_MONTANT_COURT),
            Balise("prix_lettres", "phases[2].prix_jeh_budget", FORMAT_BALISE_MONTANT_LETTRES),
            Balise("montant", "phases[2].prix_phase_budget", FORMAT_BALISE_MONTANT),
        ],
        generation=contexte_generation(),
    )

    assert resolution.manquantes == ()
    assert resolution.valeurs == {
        "estimation": "OFFERT",
        "nb": "OFFERTE",
        "prix": "OFFERTE",
        "prix_lettres": "OFFERTE",
        "montant": "OFFERTE",
    }
    fournisseur = resolution.fournisseur()
    assert fournisseur.texte("phases", 1, "estimation") == "OFFERT"
    for champ in ("nb_jeh_budget", "prix_jeh_budget", "prix_phase_budget"):
        assert fournisseur.texte("phases", 1, champ) == resolution_balises.LIBELLE_OFFERTE
    # La valeur brute reste celle de la phase : une offerte est à 0 JEH.
    assert fournisseur.texte("phases", 1, "nb_jeh") == "0"
    assert fournisseur.texte("phases", 1, "prix_phase") == "OFFERT"


def test_gen16_une_phase_a_0_jeh_s_imprime_offerte() -> None:
    """0 = offert (GEN-16) : une phase à 0 JEH est offerte, et s'imprime comme telle —
    « OFFERT » pour estimation, « OFFERTE » au budget —, jamais « 0 JEH »."""
    etude = contexte(
        payload=_payload(phases=[{"numero": 1, "titre": "Cadrage", "nb_jeh": 0}]),
        contacts=_contacts(),
    )
    vue = _vue(etude)
    assert texte_element("phases", 0, "estimation", vue) == "OFFERT"
    assert texte_element("phases", 0, "nb_jeh_budget", vue) == "OFFERTE"
    assert texte_element("phases", 0, "prix_jeh_budget", vue) == "OFFERTE"
    resolution = resolution_balises.resoudre(
        etude, [Balise("liste", "phases", FORMAT_BALISE_LISTE)], generation=contexte_generation()
    )
    assert resolution.valeurs["liste"] == "Phase 1 - Cadrage : OFFERT"


def test_gen04_une_phase_sans_prix_du_jeh_connu_reste_manquante() -> None:
    """Un prix du JEH vide n'est pas connu : la phase qui a des JEH refuse (GEN-04), là où
    une phase à 0 € s'imprime « OFFERT »."""
    etude = contexte(
        payload=_payload(phases=[{"numero": 1, "titre": "Réalisation", "nb_jeh": 3}]),
        contacts=_contacts(),
    )
    vue = _vue(etude)
    for champ in ("prix_phase", "prix_jeh_budget", "prix_phase_budget"):
        manquante = texte_element("phases", 0, champ, vue)
        assert isinstance(manquante, DonneeManquante), champ
        assert manquante.origine == ORIGINE_DONNEE_PHASAGE


@pytest.mark.parametrize(
    ("semaines", "attendu"),
    [((3, 3), f"1{INSECABLE}semaine"), ((3, 4), f"2{INSECABLE}semaines")],
    ids=["singulier", "pluriel"],
)
def test_15_26_la_duree_d_une_phase_accorde_son_unite(
    semaines: tuple[int, int], attendu: str
) -> None:
    debut, fin = semaines
    etude = contexte(
        payload=_payload(
            phases=[
                {
                    "numero": 1,
                    "titre": "Réalisation",
                    "nb_jeh": 2,
                    "semaine_debut": debut,
                    "semaine_fin": fin,
                }
            ]
        ),
        contacts=_contacts(),
    )
    vue = _vue(etude)
    assert texte_element("phases", 0, "duree", vue) == attendu
    # Le nombre seul reste servi, pour les templates qui écrivent l'unité eux-mêmes.
    assert texte_element("phases", 0, "duree_semaines", vue) == str(fin - debut + 1)


def test_15_26_une_phase_sans_semaines_n_a_pas_de_duree() -> None:
    manquante = texte_element("phases", 0, "duree", _vue(_phases_gen16()))
    assert isinstance(manquante, DonneeManquante)
    assert manquante.cle == "phase.duree"


def test_gen16_une_phase_facturee_a_0_euro_s_imprime_offerte() -> None:
    """0 = offert (GEN-16) : facturée à un prix du JEH nul, la phase s'imprime « OFFERT »."""
    etude = _phases_gen16(prix_jeh_facturee=0.0)
    assert texte_element("phases", 0, "prix_phase", _vue(etude)) == "OFFERT"

    resolution = resolution_balises.resoudre(
        etude, [Balise("liste", "phases", FORMAT_BALISE_LISTE)], generation=contexte_generation()
    )
    assert not resolution.manquantes


# --------------------------------------------------------------------------------------
# Cache de l'analyse des chemins
# --------------------------------------------------------------------------------------


def test_l_analyse_d_un_chemin_est_faite_une_fois_par_chaine() -> None:
    """L'analyse ne dépend que de la chaîne et d'un catalogue figé : un chemin déjà vu (espaces
    autour compris) reprend la même analyse, au lieu d'être reparsé à chaque balise."""
    premiere = resolution_balises._analyser("phases[1].titre")
    avant = resolution_balises._analyser_normalise.cache_info().hits

    assert resolution_balises._analyser("  phases[1].titre ") is premiere
    assert resolution_balises.source_connue("phases[1].titre")
    assert resolution_balises._analyser_normalise.cache_info().hits >= avant + 2
    assert resolution_balises._analyser("inconnu.champ") is None
