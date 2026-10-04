"""Rapprochement des intervenants et blocs de phasage — PHA-04, PHA-06 (cahier §5.6).

Tests **unitaires** du module pur : ce sont les règles que le reste du parcours suppose
acquises. Deux d'entre elles méritent d'être fixées ici, parce qu'elles décident du sort d'un
phasage entier :

- ce qu'on **tolère** en comparant un nom saisi dans un PDF et un nom saisi dans HubSpot :
  accents, casse, traits d'union, ordre des deux champs ;
- ce qu'on **refuse** de deviner : un diminutif, une initiale, un nom partiel. Un rapprochement
  approximatif affecterait des JEH à la mauvaise personne (§5.4.1) ; le cahier veut un écart
  nommé, pas une supposition.
"""

from __future__ import annotations

import pytest

from app.core.constants import ECART_INTERVENANT_AMBIGU, ECART_INTERVENANT_INTROUVABLE
from app.integrations.hubspot import ContactAssocie
from app.schemas.extraction_phasage import ExtractionPhasage
from app.services import phasage_resultat
from tests.phasage_exemples import extraction_complete, extraction_lacunaire


def _contact(contact_id: str, prenom: str, nom: str, libelle: str = "intervenant"):
    return ContactAssocie(
        contact_id=contact_id,
        libelles=(libelle,),
        proprietes={"firstname": prenom, "lastname": nom},
    )


JEANNE = _contact("C-1", "Jeanne", "Martin")
PAUL = _contact("C-2", "Paul", "Ferrand")


def _extraction(fiche=None) -> ExtractionPhasage:
    return ExtractionPhasage.model_validate(fiche or extraction_complete())


# --- Normalisation des noms ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("prenom", "nom"),
    [
        ("Jeanne", "Martin"),
        ("JEANNE", "MARTIN"),
        ("Jeanne", "martin"),
        ("  Jeanne  ", "Martin"),
        ("Jeanne", "  Martin "),
    ],
)
def test_pha04_la_casse_et_les_espaces_ne_separent_pas_deux_fois_la_meme_personne(prenom, nom):
    """Un nom saisi dans un PDF et le même saisi dans HubSpot doivent se rapprocher."""
    assert phasage_resultat.cle_nom(prenom, nom) == phasage_resultat.cle_nom("Jeanne", "Martin")


@pytest.mark.parametrize(
    ("prenom", "nom"),
    [("Zoé", "Le Goff"), ("ZOE", "LE-GOFF"), ("Zoe", "le goff"), ("Le Goff", "Zoé")],
)
def test_pha04_accents_traits_d_union_et_ordre_ne_separent_pas_deux_fois_la_meme_personne(
    prenom, nom
):
    """Accents, traits d'union et inversion prénom / nom sont les écarts de saisie courants."""
    assert phasage_resultat.cle_nom(prenom, nom) == phasage_resultat.cle_nom("Zoé", "Le Goff")


@pytest.mark.parametrize(
    ("prenom", "nom"),
    [("J.", "Martin"), ("Jean", "Martin"), (None, "Martin"), ("Jeanne", "Martinet")],
)
def test_pha04_rien_n_est_devine_au_dela_de_la_saisie(prenom, nom):
    """Ni initiale, ni diminutif, ni nom partiel : ce sont des personnes différentes."""
    assert phasage_resultat.cle_nom(prenom, nom) != phasage_resultat.cle_nom("Jeanne", "Martin")


# --- Rapprochement ------------------------------------------------------------------------


def test_pha04_chaque_nom_cite_designe_un_contact_intervenant():
    """PHA-04 : le rapprochement rend l'identifiant de contact de chaque nom résolu."""
    rapprochement = phasage_resultat.rapprocher(_extraction(), [JEANNE, PAUL])

    assert phasage_resultat.ecarts_de_rapprochement(rapprochement) == []
    assert set(rapprochement.par_cle.values()) == {"C-1", "C-2"}


def test_pha04_un_nom_sans_contact_est_un_ecart_nomme():
    """CA de PHA-04 : le nom **tel que le document l'écrit** est ce qu'on montre."""
    rapprochement = phasage_resultat.rapprocher(_extraction(), [JEANNE])

    assert rapprochement.introuvables == ("Paul Ferrand",)
    ecarts = phasage_resultat.ecarts_de_rapprochement(rapprochement)
    assert [ecart["ecart"] for ecart in ecarts] == [ECART_INTERVENANT_INTROUVABLE]


def test_pha04_un_nom_correspondant_a_deux_contacts_est_un_ecart():
    """PHA-04 : deux homonymes associés à la même transaction ne se départagent pas seuls."""
    jumeau = _contact("C-3", "Paul", "Ferrand")

    rapprochement = phasage_resultat.rapprocher(_extraction(), [JEANNE, PAUL, jumeau])

    assert rapprochement.ambigus == ("Paul Ferrand",)
    ecarts = phasage_resultat.ecarts_de_rapprochement(rapprochement)
    assert [ecart["ecart"] for ecart in ecarts] == [ECART_INTERVENANT_AMBIGU]


def test_met03_un_contact_qui_n_est_pas_intervenant_ne_sert_pas_au_rapprochement():
    """MET-03, §5.2 : `signataire` désigne le **client** — le confondre serait un bug de rôle."""
    client_homonyme = _contact("C-9", "Paul", "Ferrand", libelle="signataire")

    rapprochement = phasage_resultat.rapprocher(_extraction(), [JEANNE, client_homonyme])

    assert rapprochement.introuvables == ("Paul Ferrand",)


def test_pha04_un_nom_cite_par_deux_phases_n_est_rapproche_qu_une_fois():
    """L'écart nomme une personne, pas une occurrence : Paul apparaît dans les deux phases."""
    rapprochement = phasage_resultat.rapprocher(_extraction(), [JEANNE])

    assert rapprochement.introuvables == ("Paul Ferrand",)


# --- Manques imposés par l'application ------------------------------------------------------


def test_pha02_une_phase_sans_nombre_de_jeh_est_un_manque_pas_un_zero():
    """MET-06 : le prix de phase se calcule ; sans JEH ni prix unitaire, rien ne s'applique."""
    fiche = extraction_complete()
    fiche["phases"][0]["nb_jeh"] = None
    fiche["phases"][1]["prix_jeh"] = None

    champs = {manque.champ for manque in phasage_resultat.manques(_extraction(fiche))}

    assert "phases[0].nb_jeh" in champs
    assert "phases[1].prix_jeh" in champs


def test_pha06_un_document_sans_aucune_phase_est_un_manque_pas_un_resultat_applicable():
    """Le garde-fou de PHA-06 : sans phases, rien ne se rapproche et rien ne se compare.

    Un tel résultat passerait tous les contrôles de PHA-04 — aucun nom à rapprocher, aucun
    total à comparer — et serait déclaré prêt ; l'appliquer **effacerait** les phases déjà
    présentes, puisque l'application remplace intégralement. C'est le cas d'un PDF qui n'est
    pas un phasage et dont le fournisseur ne déclare aucun manque.
    """
    fiche = extraction_complete()
    fiche["phases"] = []

    champs = {manque.champ for manque in phasage_resultat.manques(_extraction(fiche))}

    assert champs == {"phases"}


def test_pha02_un_phasage_complet_ne_produit_aucun_manque():
    """CA de PHA-02 : un phasage qui dit tout s'applique sans rien réclamer."""
    assert phasage_resultat.manques(_extraction()) == []


def test_pha02_un_phasage_lacunaire_produit_les_manques_correspondants():
    """CA de PHA-02 : dates et répartition absentes sont nommées, et rien n'est inventé."""
    champs = {
        manque.champ for manque in phasage_resultat.manques(_extraction(extraction_lacunaire()))
    }

    assert {"phases[0].date_debut", "phases[0].intervenants"} <= champs


# --- Blocs de provenance phasage ------------------------------------------------------------


def test_pha06_les_blocs_recopient_le_resultat_avec_les_identifiants_de_contact():
    """PHA-06 : seule traduction, l'intervenant — prénom et nom entrent, identifiant sort."""
    extraction = _extraction()
    rapprochement = phasage_resultat.rapprocher(extraction, [JEANNE, PAUL])

    blocs = phasage_resultat.blocs_phasage(extraction, rapprochement)

    assert set(blocs) == {"synthese", "phases", "livrables", "elements_client"}
    assert blocs["phases"][0]["intervenants"] == [
        {"hubspot_contact_id": "C-1", "nb_jeh": 5},
        {"hubspot_contact_id": "C-2", "nb_jeh": 3},
    ]
    assert blocs["synthese"]["objectifs"].startswith("Moderniser")
    assert blocs["livrables"][0]["nom"] == "Site vitrine"


def test_nfr05_aucun_nom_de_personne_n_entre_dans_les_blocs_appliques():
    """MET-18 : le JSON d'étude ne porte que l'identifiant de contact, jamais un nom."""
    extraction = _extraction()
    rapprochement = phasage_resultat.rapprocher(extraction, [JEANNE, PAUL])

    blocs = phasage_resultat.blocs_phasage(extraction, rapprochement)

    assert "Ferrand" not in str(blocs)
    assert "Jeanne" not in str(blocs)
