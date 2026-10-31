"""Marqueurs du template : rendus repérés et contrôle du template — GEN-09 à GEN-15.

L'analyse est pure : elle lit une structure (`docs_slides_structure`) bâtie par les fabriques du
faux service, sans appel. Le guide qu'elle applique est `docs/templates/GUIDE_MARQUEURS.md`.
"""

from __future__ import annotations

import pytest

from app.core.natures import CIBLE_INTERVENANT, CIBLE_LIVRABLE
from app.integrations.docs_slides_structure import lire_document, lire_presentation
from app.services.rendus.conditions import Condition, NatureCondition
from app.services.rendus.marqueurs import (
    CodeConstat,
    CodeConstatSignature,
    ConditionInvalideError,
    Constat,
    ParagrapheMarque,
    analyser_document,
    analyser_presentation,
    constats_signature,
    est_signature,
    lire_condition,
    message_ancienne_syntaxe,
    porte_des_marqueurs,
    roles_signature,
)
from app.services.resolution_balises import analyser_balise_element, formes_du_texte
from tests.faux_docs_slides_structure import (
    diapositive,
    document,
    forme,
    groupe,
    paragraphe,
    presentation,
    tableau,
    tableau_docs,
)

TABLEAU_LIVRABLES = [
    ["Livrable", "Pièce"],
    ["{{livrable.nom}}", "{{livrable.format}} ({{numero}})"],
    ["Total", "{{nb_livrables}}"],
]


def _codes(analyse) -> list[CodeConstat]:
    return [constat.code for constat in analyse.constats]


# --- Balises d'élément et conditions -----------------------------------------------------


def test_gen09_une_balise_d_element_nomme_sa_liste_au_singulier():
    assert analyser_balise_element("phase.titre") == ("phases", "titre")
    assert analyser_balise_element("element_client.nom") == ("elements_client", "nom")
    assert analyser_balise_element("intervenant.nom_complet") == ("intervenants", "nom_complet")
    assert analyser_balise_element("numero_etude") is None
    assert analyser_balise_element("client.nom") is None
    assert porte_des_marqueurs(["numero", "#if livrables empty"])
    assert porte_des_marqueurs(["livrable.nom"])
    # Un champ inconnu annonce aussi des marqueurs : le contrôle le nommera.
    assert porte_des_marqueurs(["livrable.couleur"])
    assert not porte_des_marqueurs(["numero", "client.nom"])
    # Les balises de l'intervenant d'un RM sont les siennes : pas de rendu annoncé.
    assert not porte_des_marqueurs(["intervenant.nom"], cible=CIBLE_INTERVENANT)
    assert porte_des_marqueurs(["intervenant.nom"])


@pytest.mark.parametrize(
    ("texte", "attendu"),
    [
        ("livrables empty", Condition(NatureCondition.LISTE_VIDE, "livrables")),
        ("elements_client not empty", Condition(NatureCondition.LISTE_NON_VIDE, "elements_client")),
        ("livrables count 1", Condition(NatureCondition.NOMBRE_EGAL, "livrables", 1)),
        ("phases count at least 2", Condition(NatureCondition.NOMBRE_AU_MOINS, "phases", 2)),
        (
            "type_client is Particulier",
            Condition(NatureCondition.VALEUR_EGALE, "type_client", "Particulier"),
        ),
        (
            "type_client is « Grande entreprise »",
            Condition(NatureCondition.VALEUR_EGALE, "type_client", "Grande entreprise"),
        ),
    ],
)
def test_gen14_chaque_condition_du_catalogue_s_ecrit(texte, attendu):
    assert lire_condition(texte) == attendu


@pytest.mark.parametrize(
    "texte",
    [
        "livrables",
        "livrables plein",
        "bidules empty",
        "phases count deux",
        "type_client is",
    ],
)
def test_gen14_une_condition_hors_catalogue_est_refusee(texte):
    with pytest.raises(ConditionInvalideError):
        lire_condition(texte)


# --- Docs : tableaux à lignes répétées -----------------------------------------------------


def test_gen10_un_tableau_se_reconnait_a_sa_ligne_modele():
    structure = lire_document(
        document(
            paragraphe("PVF de l'étude {{numero}}"),
            tableau_docs(TABLEAU_LIVRABLES, entete=1),
            paragraphe("Fin"),
        )
    )

    analyse = analyser_document(structure)

    assert analyse.constats == ()
    (repete,) = analyse.tableaux
    assert repete.liste == "livrables"
    assert repete.ligne_modele == 1
    assert repete.cellules == ("{{livrable.nom}}", "{{livrable.format}} ({{numero}})")
    tableau_lu = next(structure.onglets[0].tableaux())
    assert repete.debut == tableau_lu.debut
    assert repete.fin_ligne_modele == tableau_lu.tableau.lignes[1].fin
    # Les balises d'élément sortent du relevé ordinaire ; `numero`, ordinaire, y reste.
    assert analyse.cles_composition == {"livrable.nom", "livrable.format"}
    assert analyse.porte_des_rendus


def test_gen09_hors_d_une_ligne_modele_une_balise_d_element_reste_ordinaire():
    """`{{intervenant.nom}}` d'un RM, écrit dans un paragraphe : une balise du référentiel."""
    analyse = analyser_document(
        lire_document(document(paragraphe("Je soussigné(e) {{intervenant.nom}}")))
    )

    assert analyse.tableaux == ()
    assert analyse.constats == ()
    assert analyse.cles_composition == frozenset()
    assert not analyse.porte_des_rendus


def test_gen10_une_balise_d_element_aussi_ordinaire_reste_au_releve():
    analyse = analyser_document(
        lire_document(
            document(
                paragraphe("Premier livrable : {{livrable.nom}}"),
                tableau_docs(TABLEAU_LIVRABLES, entete=1),
            )
        )
    )
    assert analyse.cles_composition == {"livrable.format"}


def test_gen10_une_ligne_modele_docs_qui_manque_de_cellules_est_irreguliere():
    """Une cellule fusionnée laisse la ligne modèle avec moins de cellules que le tableau n'a
    de colonnes : elle ne se reproduit pas."""
    analyse = analyser_document(
        lire_document(document(tableau_docs([["Livrable", "Pièce"], ["{{livrable.nom}}"]])))
    )
    assert _codes(analyse) == [CodeConstat.LIGNE_MODELE_IRREGULIERE]


def test_gen10_une_ligne_modele_slides_fusionnee_est_irreguliere():
    budget = tableau("budget_tableau", [["Phase", "Prix"], ["{{phase.titre}}", "x"]])
    budget["table"]["tableRows"][1]["tableCells"][0]["columnSpan"] = 2
    analyse = analyser_presentation(
        lire_presentation(
            presentation(diapositive("budget", forme("zone", "", titre="zone"), budget))
        )
    )
    assert CodeConstat.LIGNE_MODELE_IRREGULIERE in _codes(analyse)


@pytest.mark.parametrize(
    ("lignes", "code"),
    [
        (
            [["{{livrable.nom}}"], ["{{livrable.format}}"]],
            CodeConstat.LIGNE_MODELE_MULTIPLE,
        ),
        ([["{{livrable.nom}}", "{{phase.titre}}"]], CodeConstat.LIGNE_MODELE_LISTES_MELEES),
        ([["{{livrable.inexistant}}"]], CodeConstat.CHAMP_INCONNU),
        ([["{{#if livrables empty}}"]], CodeConstat.DIRECTIVE_MAL_PLACEE),
    ],
)
def test_gen09_une_ligne_modele_mal_formee_est_nommee(lignes, code):
    analyse = analyser_document(lire_document(document(tableau_docs(lignes), paragraphe("Fin"))))
    assert code in _codes(analyse)
    assert all(constat.message for constat in analyse.constats)


def test_gen09_un_champ_inconnu_d_une_ligne_modele_nomme_les_champs_de_sa_liste():
    """Le champ inconnu est un constat du contrôle, pas une clé ordinaire que la résolution
    refuserait ensuite comme une balise que le type n'emploie pas."""
    analyse = analyser_document(
        lire_document(
            document(tableau_docs([["{{livrable.nom}}", "{{livrable.couleur}}"]]), paragraphe(""))
        )
    )

    (constat,) = analyse.constats
    assert constat.code is CodeConstat.CHAMP_INCONNU
    assert "livrable.couleur" in constat.message
    assert "fonctionnalites" in constat.message


# --- Docs : élément désigné par le document (RM, PVFR) -----------------------------------


def test_gen09_dans_un_rm_une_ligne_des_seules_balises_de_l_intervenant_n_est_pas_repetee():
    """`{{intervenant.nom}}` d'un RM est son intervenant : la ligne reste une ligne ordinaire,
    ses balises restent au relevé, et aucun rendu n'est composé."""
    structure = lire_document(
        document(
            tableau_docs(
                [["Intervenant", "Courriel"], ["{{intervenant.nom}}", "{{intervenant.email}}"]]
            ),
            paragraphe("Fin"),
        )
    )

    analyse = analyser_document(structure, cible=CIBLE_INTERVENANT)

    assert analyse.tableaux == ()
    assert analyse.constats == ()
    assert analyse.cles_composition == frozenset()
    assert not analyse.porte_des_rendus
    # La même ligne, dans un document d'étude, répète l'équipe.
    (repete,) = analyser_document(structure).tableaux
    assert repete.liste == "intervenants"


def test_gen10_dans_un_rm_une_ligne_de_phases_garde_l_intervenant_pour_balise_ordinaire():
    """Une ligne modèle des phases peut citer l'intervenant du RM : ce n'est pas un mélange de
    listes, et `intervenant.nom` reste au relevé pour être résolu comme toute balise."""
    analyse = analyser_document(
        lire_document(
            document(
                tableau_docs([["Phase"], ["{{phase.titre}} — {{intervenant.nom}}"]], entete=1),
                paragraphe("Fin"),
            )
        ),
        cible=CIBLE_INTERVENANT,
    )

    assert analyse.constats == ()
    (repete,) = analyse.tableaux
    assert repete.liste == "phases"
    assert analyse.cles_composition == {"phase.titre"}


def test_gen09_dans_un_pvfr_les_balises_du_livrable_designe_sont_ordinaires():
    analyse = analyser_document(
        lire_document(document(tableau_docs([["{{livrable.nom}}"]]), paragraphe("Fin"))),
        cible=CIBLE_LIVRABLE,
    )

    assert analyse.tableaux == ()
    assert analyse.constats == ()


# --- Docs : blocs conditionnels ------------------------------------------------------------


def test_gen14_un_bloc_encadre_ses_paragraphes_et_ses_tableaux():
    structure = lire_document(
        document(
            paragraphe("Intro"),
            paragraphe("{{#if livrables not empty}}"),
            tableau_docs(TABLEAU_LIVRABLES, entete=1),
            paragraphe("{{/if}}"),
            paragraphe("{{#if type_client is Entreprise}}"),
            paragraphe("Clause réservée aux entreprises."),
            paragraphe("{{/if}}"),
            paragraphe("Fin"),
        )
    )
    corps = structure.onglets[0].corps

    analyse = analyser_document(structure)

    assert analyse.constats == ()
    liste, client = analyse.blocs
    assert liste.condition == Condition(NatureCondition.LISTE_NON_VIDE, "livrables")
    assert liste.listes_encadrees == {"livrables"}
    # L'ouverture précède un tableau : son retour à la ligne ne peut pas partir.
    assert liste.ouverture.protege
    assert not liste.fermeture.protege
    assert (liste.ouverture.debut, liste.ouverture.fin) == (corps[2].debut, corps[2].fin)
    assert client.condition.cible == "type_client"
    assert client.listes_encadrees == frozenset()
    assert analyse.cles_conditions == ("type_client",)
    assert {"#if livrables not empty", "/if", "#if type_client is Entreprise"} <= (
        analyse.cles_composition
    )
    assert analyse.listes == {"livrables"}


def test_gen14_un_bloc_imbrique_n_encadre_que_ses_propres_tableaux():
    analyse = analyser_document(
        lire_document(
            document(
                paragraphe("{{#if type_client is Entreprise}}"),
                paragraphe("{{#if livrables not empty}}"),
                tableau_docs(TABLEAU_LIVRABLES, entete=1),
                paragraphe("{{/if}}"),
                paragraphe("{{/if}}"),
                paragraphe("Fin"),
            )
        )
    )
    interieur, exterieur = analyse.blocs
    assert interieur.listes_encadrees == {"livrables"}
    assert exterieur.listes_encadrees == frozenset()


@pytest.mark.parametrize(
    ("paragraphes", "code"),
    [
        (["{{#if livrables empty}}", "Texte"], CodeConstat.BLOC_NON_FERME),
        (["Texte", "{{/if}}"], CodeConstat.FERMETURE_SANS_OUVERTURE),
        (["{{#if livrables plein}}", "{{/if}}"], CodeConstat.CONDITION_INCONNUE),
        (["{{#if bidules empty}}", "{{/if}}"], CodeConstat.LISTE_INCONNUE),
        # Une balise de bloc qui partage son paragraphe sans s'y apparier.
        (["Avant {{#if livrables empty}}", "{{/if}}"], CodeConstat.DIRECTIVE_MAL_PLACEE),
        (["{{#if livrables empty}}", "{{/if}} Après"], CodeConstat.DIRECTIVE_MAL_PLACEE),
        (["{{/if}}{{#if livrables empty}}a"], CodeConstat.DIRECTIVE_MAL_PLACEE),
        (["{{#repeat phases}}"], CodeConstat.DIRECTIVE_INCONNUE),
        (["{{#if livrables empty}}a{{/if}} {{#repeat phases}}"], CodeConstat.DIRECTIVE_INCONNUE),
    ],
)
def test_gen09_un_bloc_mal_forme_est_nomme(paragraphes, code):
    analyse = analyser_document(
        lire_document(document(*(paragraphe(p) for p in paragraphes), paragraphe("Fin")))
    )
    assert code in _codes(analyse)


def test_gen14_un_paragraphe_porte_des_blocs_dans_son_texte():
    """Les deux marques d'un bloc dans le même paragraphe : un bloc du texte, comme dans une
    cellule de ligne modèle. Ses balises sont relevées avec lui et avec le bloc du corps qui
    l'entoure."""
    texte = (
        "Convention {{reference}}{{#if avenant_signe is Oui}}, modifiée par l'avenant "
        "{{avenant}}{{/if}} et relative à {{titre}}."
    )
    structure = lire_document(
        document(
            paragraphe("{{#if type_client is Entreprise}}"),
            paragraphe(texte),
            paragraphe("{{/if}}"),
            paragraphe("Fin"),
        )
    )
    (porteur,) = [e for e in structure.onglets[0].corps if e.texte == f"{texte}\n"]

    analyse = analyser_document(structure)

    assert analyse.constats == ()
    (exterieur,) = analyse.blocs
    (lu,) = analyse.paragraphes
    (bloc,) = lu.blocs
    assert lu.paragraphe == ParagrapheMarque(porteur.debut, porteur.fin, protege=False)
    assert lu.texte == texte
    assert bloc.condition == Condition(NatureCondition.VALEUR_EGALE, "avenant_signe", "Oui")
    assert bloc.element is None
    assert texte[bloc.ouverture[0] : bloc.ouverture[1]] == "{{#if avenant_signe is Oui}}"
    assert texte[bloc.fermeture[0] : bloc.fermeture[1]] == "{{/if}}"
    assert analyse.porte_des_rendus
    assert analyse.cles_conditions == ("type_client", "avenant_signe")
    assert {"#if avenant_signe is Oui", "/if"} <= analyse.cles_composition
    assert analyse.portees == {
        "reference": (frozenset({exterieur.nom}),),
        "avenant": (frozenset({exterieur.nom, bloc.nom}),),
        "titre": (frozenset({exterieur.nom}),),
        # La donnée de la condition du bloc du texte, dans le bloc du corps qui l'entoure.
        "avenant_signe": (frozenset({exterieur.nom}),),
    }
    parents = {c.nom: c.parents for c in analyse.conditionnels()}
    assert parents == {exterieur.nom: frozenset(), bloc.nom: frozenset({exterieur.nom})}


def test_gen14_un_bloc_du_texte_d_un_paragraphe_ne_lit_pas_l_element_d_un_modele():
    analyse = analyser_document(
        lire_document(document(paragraphe("Recette{{#if phase.livrables count 1}} unique{{/if}}.")))
    )

    assert _codes(analyse) == [CodeConstat.DIRECTIVE_MAL_PLACEE]


TABLEAU_COORDONNEES = [
    ["Étude", "{{numero}}"],
    ["{{#if type_client is Entreprise}}SIRET", "{{siret}}"],
]


def test_gen14_une_ligne_de_tableau_est_conditionnelle_par_sa_premiere_cellule():
    structure = lire_document(
        document(
            paragraphe("Coordonnées :"),
            tableau_docs(TABLEAU_COORDONNEES),
            paragraphe("Fin {{numero}}"),
        )
    )
    cellule = structure.onglets[0].corps[2].tableau.lignes[1].cellules[0]

    analyse = analyser_document(structure)

    assert analyse.constats == ()
    assert analyse.tableaux == ()
    (ligne,) = analyse.lignes
    assert ligne.condition == Condition(NatureCondition.VALEUR_EGALE, "type_client", "Entreprise")
    assert ligne.ligne == 1
    assert ligne.tableau == structure.onglets[0].corps[2].debut
    # La marque, et elle seule : « SIRET » reste.
    assert (ligne.debut, ligne.fin) == (
        cellule.contenu[0].debut,
        cellule.contenu[0].debut + len("{{#if type_client is Entreprise}}"),
    )
    assert analyse.porte_des_rendus
    assert "#if type_client is Entreprise" in analyse.cles_composition
    # Le SIRET n'est que dans la ligne ; le numéro est aussi hors de toute unité.
    assert analyse.portees == {"siret": (frozenset({ligne.nom}),)}


def test_gen14_une_balise_d_un_bloc_imbrique_nomme_tous_ses_blocs():
    analyse = analyser_document(
        lire_document(
            document(
                paragraphe("{{#if type_client is Entreprise}}"),
                paragraphe("Société {{raison}}"),
                paragraphe("{{#if livrables not empty}}"),
                paragraphe("Livrables de {{raison}}"),
                tableau_docs(TABLEAU_COORDONNEES),
                paragraphe("{{/if}}"),
                paragraphe("{{/if}}"),
                paragraphe("Fin {{numero}}"),
            )
        )
    )

    assert analyse.constats == ()
    interieur, exterieur = analyse.blocs
    (ligne,) = analyse.lignes
    assert analyse.portees == {
        "raison": (frozenset({exterieur.nom}), frozenset({exterieur.nom, interieur.nom})),
        "numero": (frozenset({exterieur.nom, interieur.nom}), frozenset()),
        "siret": (frozenset({exterieur.nom, interieur.nom, ligne.nom}),),
        # La donnée de la condition du bloc extérieur, hors de tout bloc, puis celle de la
        # ligne, dans les deux blocs.
        "type_client": (frozenset(), frozenset({exterieur.nom, interieur.nom})),
    }
    assert [c.nom for c in analyse.conditionnels()] == [interieur.nom, exterieur.nom, ligne.nom]
    assert analyse.listes == {"livrables"}


def test_gen14_la_donnee_d_une_condition_imbriquee_est_portee_par_les_blocs_qui_l_entourent():
    """La donnée d'une condition `is` posée dans un bloc est relevée avec les blocs qui
    l'entourent, pas avec le sien : retirés, ils l'emportent (GEN-14). Chaque unité connaît les
    unités qui la contiennent."""
    analyse = analyser_document(
        lire_document(
            document(
                paragraphe("{{#if type_client is Entreprise}}"),
                paragraphe("SIRET {{siret}}"),
                paragraphe("{{#if forme is SAS}}"),
                paragraphe("Capital {{capital}}"),
                tableau_docs([["Gérant", "{{gerant}}"], ["{{#if forme is SA}}Conseil", "x"]]),
                paragraphe("{{/if}}"),
                paragraphe("{{/if}}"),
                paragraphe("Fin"),
            )
        )
    )

    assert analyse.constats == ()
    interieur, exterieur = analyse.blocs
    (ligne,) = analyse.lignes
    assert analyse.cles_conditions == ("type_client", "forme")
    assert analyse.portees["forme"] == (
        frozenset({exterieur.nom}),
        frozenset({exterieur.nom, interieur.nom}),
    )
    assert "type_client" not in analyse.portees
    parents = {c.nom: c.parents for c in analyse.conditionnels()}
    assert parents == {
        exterieur.nom: frozenset(),
        interieur.nom: frozenset({exterieur.nom}),
        ligne.nom: frozenset({exterieur.nom, interieur.nom}),
    }


def test_gen14_un_groupe_d_une_diapositive_conditionnelle_a_la_diapositive_pour_parent():
    analyse = analyser_presentation(
        lire_presentation(
            presentation(
                diapositive(
                    "societe",
                    groupe("g", forme("x", "Capital {{capital}}"), titre="{{#if forme is SAS}}"),
                    notes="{{#if type_client is Entreprise}}",
                )
            )
        )
    )

    assert analyse.constats == ()
    (condition_diapositive,) = analyse.conditions
    (groupe_lu,) = analyse.groupes
    assert analyse.portees["forme"] == (frozenset({condition_diapositive.nom}),)
    parents = {c.nom: c.parents for c in analyse.conditionnels()}
    assert parents[groupe_lu.nom] == {condition_diapositive.nom}
    assert parents[condition_diapositive.nom] == frozenset()


@pytest.mark.parametrize(
    "lignes",
    [
        # Dans un tableau à lignes répétées, dont la composition déplace les lignes.
        [["Livrable"], ["{{livrable.nom}}"], ["{{#if type_client is Entreprise}}Total"]],
        # Toutes les lignes conditionnelles : le tableau pourrait n'en garder aucune.
        [
            ["{{#if type_client is Entreprise}}SIRET"],
            ["{{#if type_client is Particulier}}Né le"],
        ],
    ],
)
def test_gen14_une_ligne_conditionnelle_mal_placee_est_nommee(lignes):
    analyse = analyser_document(lire_document(document(tableau_docs(lignes), paragraphe("Fin"))))

    assert CodeConstat.DIRECTIVE_MAL_PLACEE in _codes(analyse)


def test_gen14_une_balise_de_bloc_ailleurs_qu_en_tete_de_ligne_reste_mal_placee():
    analyse = analyser_document(
        lire_document(
            document(
                tableau_docs(
                    [["SIRET {{#if type_client is Entreprise}}", "{{siret}}"], ["A", "B"]]
                ),
                paragraphe("Fin"),
            )
        )
    )

    assert _codes(analyse) == [CodeConstat.DIRECTIVE_MAL_PLACEE]
    assert analyse.lignes == ()


def test_gen14_une_ligne_a_condition_inconnue_est_nommee():
    analyse = analyser_document(
        lire_document(
            document(tableau_docs([["{{#if livrables plein}}X"], ["Y"]]), paragraphe("Fin"))
        )
    )

    assert _codes(analyse) == [CodeConstat.CONDITION_INCONNUE]


def test_gen09_une_balise_de_bloc_dans_un_en_tete_est_mal_placee():
    analyse = analyser_document(
        lire_document(document(paragraphe("Texte"), entete="{{#if livrables empty}}"))
    )
    assert _codes(analyse) == [CodeConstat.DIRECTIVE_MAL_PLACEE]


# --- Slides : directives des notes ---------------------------------------------------------


def test_gen09_les_directives_des_notes_et_des_groupes_se_lisent():
    conditionnel = {
        **groupe("encart", forme("encart_texte", "Particulier")),
        "title": "{{#if type_client is Particulier}}",
    }
    structure = lire_presentation(
        presentation(
            diapositive("sommaire", forme("s", "Budget p. {{#page Budget}}")),
            diapositive(
                "phase",
                forme("t", "{{phase.titre}}"),
                notes="{{#repeat phases}}",
            ),
            diapositive(
                "budget",
                forme("zone", "", titre="zone"),
                tableau("budget_tableau", [["Phase"], ["{{phase.titre}}"]]),
                conditionnel,
                notes="{{#section Budget}}",
            ),
        )
    )

    analyse = analyser_presentation(structure)

    assert analyse.constats == ()
    lues = [
        (d.diapositive, d.directive.nom, d.directive.parametre, d.objet) for d in analyse.directives
    ]
    assert lues == [
        ("phase", "repeat", "phases", None),
        ("budget", "section", "Budget", None),
        ("budget", "if", "type_client is Particulier", "encart"),
    ]


def test_gen14_un_slides_porte_des_lignes_conditionnelles_et_la_portee_de_ses_balises():
    structure = lire_presentation(
        presentation(
            diapositive(
                "coordonnees",
                tableau("coord", TABLEAU_COORDONNEES),
                {
                    **groupe("encart", forme("encart_texte", "Gérant : {{gerant}}")),
                    "title": "{{#if type_client is Entreprise}}",
                },
                forme("pied", "Étude {{numero}}"),
            ),
            diapositive(
                "annexe",
                forme("a", "Annexe de {{raison}}"),
                notes="{{#if type_client is Entreprise}}",
            ),
        )
    )

    analyse = analyser_presentation(structure)

    assert analyse.constats == ()
    (ligne,) = analyse.lignes
    assert (ligne.diapositive, ligne.tableau, ligne.ligne) == ("coordonnees", "coord", 1)
    assert ligne.condition == Condition(NatureCondition.VALEUR_EGALE, "type_client", "Entreprise")
    assert (ligne.debut, ligne.fin) == (0, len("{{#if type_client is Entreprise}}"))
    (groupe_conditionnel,) = analyse.groupes
    (condition_annexe,) = analyse.conditions
    assert analyse.portees == {
        "siret": (frozenset({ligne.nom}),),
        "gerant": (frozenset({groupe_conditionnel.nom}),),
        "raison": (frozenset({condition_annexe.nom}),),
    }
    assert [c.nom for c in analyse.conditionnels()] == [
        condition_annexe.nom,
        groupe_conditionnel.nom,
        ligne.nom,
    ]


def test_gen14_un_tableau_a_ligne_modele_de_slides_ne_porte_pas_de_ligne_conditionnelle():
    analyse = analyser_presentation(
        lire_presentation(
            presentation(
                diapositive(
                    "budget",
                    forme("zone", "", titre="zone", hauteur=4_000_000),
                    tableau(
                        "budget_tableau",
                        [
                            ["Phase"],
                            ["{{phase.titre}}"],
                            ["{{#if type_client is Entreprise}}Total"],
                        ],
                    ),
                )
            )
        )
    )

    assert CodeConstat.DIRECTIVE_MAL_PLACEE in _codes(analyse)


def test_gen09_le_controle_d_un_slides_nomme_ce_qui_manque():
    structure = lire_presentation(
        presentation(
            diapositive("a", forme("t", "x"), notes="{{#repeat bidules}}"),
            diapositive("b", forme("t", "x"), notes="{{#grid phases}}"),
            diapositive("c", tableau("e", [["S1"], [""]]), notes="{{#timeline}}"),
            diapositive("d", tableau("budget", [["Phase"], ["{{phase.titre}}"]])),
            diapositive("e", forme("t", "x"), notes="{{#danser}} {{#if phases plein}}"),
        )
    )

    codes = _codes(analyser_presentation(structure))

    assert codes == [
        CodeConstat.LISTE_INCONNUE,
        CodeConstat.CARTE_ABSENTE,
        CodeConstat.ZONE_ABSENTE,
        CodeConstat.LEGENDE_ABSENTE,  # couleurs des barres
        CodeConstat.LEGENDE_ABSENTE,  # jalons
        CodeConstat.LIGNE_MODELE_ABSENTE,
        CodeConstat.ZONE_ABSENTE,
        CodeConstat.DIRECTIVE_INCONNUE,
        CodeConstat.CONDITION_INCONNUE,
    ]


def test_gen09_une_grille_complete_et_un_echeancier_legende_passent_le_controle():
    structure = lire_presentation(
        presentation(
            diapositive(
                "grille",
                groupe("carte_1", forme("c1", "{{phase.titre}}")),
                notes="{{#grid phases}}",
            ),
            diapositive(
                "echeancier",
                forme("zone", "", titre="zone", largeur=9_000_000, hauteur=4_000_000),
                forme("jalon_1", "", titre="milestone sent"),
                forme("jalon_2", "", titre="Milestone Validated"),
                forme("couleur_1", "Phase", titre="phase", fond=(0.2, 0.4, 0.8)),
                forme("couleur_2", "Recette", titre="Acceptance", fond=(0.6, 0.8, 1.0)),
                forme("couleur_3", "Option", titre="option", fond=(0.8, 0.8, 0.8)),
                tableau("grille_temps", [["", "S1"], ["{{phase.titre}}", ""]]),
                notes="{{#timeline}}",
            ),
        )
    )
    analyse = analyser_presentation(structure)

    assert analyse.constats == ()
    assert [len(v.cartes) for g in analyse.grilles for v in g.variantes] == [1]
    (echeancier,) = analyse.echeanciers
    assert (echeancier.colonnes_libelle, echeancier.zone.capacite_lignes) == (1, 9)
    # Dans une carte et dans la ligne modèle de l'échéancier, `phase.titre` n'est pas ordinaire.
    assert analyse.cles_composition == frozenset({"phase.titre"})


# --- Conditions par élément (§15.28) -----------------------------------------------------------


def test_gen14_une_condition_lit_la_liste_propre_a_un_element():
    assert lire_condition("phase.livrables count 1") == Condition(
        NatureCondition.NOMBRE_EGAL, "phase.livrables", 1
    )
    assert lire_condition("phase.livrables not empty").cible == "phase.livrables"
    with pytest.raises(ConditionInvalideError) as erreur:
        lire_condition("phase.titre empty")
    assert erreur.value.code is CodeConstat.LISTE_INCONNUE


def _phase_recette(*elements, notes="{{#repeat phases}}"):
    return presentation(diapositive("phase", forme("t", "{{phase.titre}}"), *elements, notes=notes))


def test_gen14_les_conditions_d_une_diapositive_repetee_se_decident_par_element():
    encart = groupe(
        "encart",
        forme("e", "{{annexe}}"),
        titre="{{#if phase.estimation is OFFERT}}",
    )
    texte = forme(
        "recette",
        "{{phase.description}}{{#if phase.livrables not empty}} Voir {{annexe}}.{{/if}}",
        y=700_000,
    )
    analyse = analyser_presentation(lire_presentation(_phase_recette(encart, texte)))

    assert analyse.constats == ()
    (groupe_lu,) = analyse.groupes
    assert groupe_lu.element == "phases"
    (repetition,) = analyse.repetitions
    (texte_lu,) = repetition.textes
    (bloc,) = texte_lu.blocs
    assert (texte_lu.object_id, bloc.element) == ("recette", "phases")
    assert [b.element for b in analyse.conditionnels()] == ["phases", "phases"]
    # Ni liste à compter, ni balise de condition à résoudre pour tout le document.
    assert analyse.listes == {"phases"}
    assert analyse.cles_conditions == ()
    # Une balise ordinaire d'un bloc par élément n'est écartée que s'il part de chaque copie.
    assert analyse.portees == {
        "annexe": (frozenset({groupe_lu.nom}), frozenset({bloc.nom})),
    }


@pytest.mark.parametrize(
    "brute",
    [
        # Dans les notes, elle retirerait une copie entière.
        _phase_recette(notes="{{#repeat phases}}\n{{#if phase.livrables empty}}"),
        # Hors d'une diapositive répétée sur les phases.
        presentation(
            diapositive(
                "d",
                groupe("g", forme("x", "x"), titre="{{#if phase.livrables not empty}}"),
            )
        ),
        # Un bloc du texte hors d'un modèle.
        presentation(diapositive("d", forme("x", "{{#if livrables empty}}x{{/if}}"))),
    ],
    ids=["notes", "hors_modele", "texte_hors_modele"],
)
def test_gen14_une_condition_par_element_mal_placee_est_nommee(brute):
    analyse = analyser_presentation(lire_presentation(brute))

    assert CodeConstat.DIRECTIVE_MAL_PLACEE in _codes(analyse)


def test_gen14_un_bloc_du_texte_non_ferme_est_nomme():
    brute = _phase_recette(forme("r", "{{#if phase.livrables not empty}}Recette", y=700_000))

    assert _codes(analyser_presentation(lire_presentation(brute))) == [CodeConstat.BLOC_NON_FERME]


def test_gen14_un_bloc_de_la_ligne_modele_docs_se_decide_par_element():
    structure = lire_document(
        document(
            tableau_docs(
                [
                    ["Phase", "Recette"],
                    ["{{phase.titre}}", "{{#if phase.livrables count 1}}{{numero}}{{/if}}"],
                ]
            ),
            paragraphe("{{#if phase.livrables empty}}"),
            paragraphe("Rien"),
            paragraphe("{{/if}}"),
        )
    )
    analyse = analyser_document(structure)

    # Un bloc du corps n'est dans aucun modèle : sa condition par élément est mal placée.
    assert _codes(analyse) == [CodeConstat.DIRECTIVE_MAL_PLACEE]
    (tableau_lu,) = analyse.tableaux
    ((), (bloc,)) = tableau_lu.blocs
    assert bloc.element == "phases"
    assert analyse.portees["numero"] == (frozenset({bloc.nom}),)


# --- Ancienne syntaxe française (§15.30) ---------------------------------------------------

#: Chaque mot-clé français de l'ancienne syntaxe, et la forme anglaise que son constat donne.
ANCIENNES_FORMES = [
    ("#si livrables vide", "#si", "{{#if livrables empty}}"),
    ("/si", "/si", "{{/if}}"),
    ("#repeter phases", "#repeter", "{{#repeat phases}}"),
    ("#grille phases", "#grille", "{{#grid phases}}"),
    ("#echeancier", "#echeancier", "{{#timeline}}"),
    ("#annexe", "#annexe", "{{#appendix}}"),
    ("#pages_annexe", "#pages_annexe", "{{#appendix_pages}}"),
    ("#suite", "#suite", "{{#continued}}"),
    ("#répéter phases", "#répéter", "{{#repeat phases}}"),
]


@pytest.mark.parametrize(("cle", "ancien", "attendue"), ANCIENNES_FORMES)
def test_chaque_directive_francaise_donne_sa_forme_anglaise(cle, ancien, attendue):
    message = message_ancienne_syntaxe(cle)

    assert message == (
        f"« {{{{{cle}}}}} » est de l'ancienne syntaxe : « {ancien} » n'existe plus, écrivez "
        f"« {attendue} »."
    )


@pytest.mark.parametrize("cle", ["#if livrables empty", "/if", "#section Budget", "#danser", "x"])
def test_une_directive_anglaise_ou_inconnue_n_est_pas_de_l_ancienne_syntaxe(cle):
    assert message_ancienne_syntaxe(cle) is None


@pytest.mark.parametrize(
    ("condition", "ancien", "recrite"),
    [
        ("livrables vide", "vide", "livrables empty"),
        ("livrables non vide", "non vide", "livrables not empty"),
        ("phases compte 2", "compte", "phases count 2"),
        ("phases compte au moins 2", "compte au moins", "phases count at least 2"),
        ("type_client vaut « Grande entreprise »", "vaut", "type_client is « Grande entreprise »"),
        ("phase.livrables non vide", "non vide", "phase.livrables not empty"),
    ],
)
def test_chaque_mot_de_condition_francais_donne_sa_forme_anglaise(condition, ancien, recrite):
    """Jamais lu : la condition française est refusée, même dans un `#if`, et le message donne
    la condition récrite."""
    with pytest.raises(ConditionInvalideError) as erreur:
        lire_condition(condition)

    assert erreur.value.code is CodeConstat.CONDITION_INCONNUE
    assert f"« {ancien} » n'existe plus" in str(erreur.value)
    assert f"(« {recrite} »)" in str(erreur.value)
    # Une donnée inconnue après `vaut` ne fait pas une « liste inconnue ».
    assert "Liste inconnue" not in str(erreur.value)


def test_un_is_dont_la_valeur_porte_un_mot_francais_reste_une_condition_de_valeur():
    assert lire_condition("type_client is vide") == Condition(
        NatureCondition.VALEUR_EGALE, "type_client", "vide"
    )


def _messages(analyse) -> list[str]:
    return [constat.message for constat in analyse.constats]


def test_un_docs_a_l_ancienne_syntaxe_est_refuse_a_chaque_lieu_et_jamais_compose():
    structure = lire_document(
        document(
            paragraphe("{{#si type_client vaut Entreprise}}"),
            paragraphe("Texte"),
            paragraphe("{{/si}}"),
            tableau_docs(
                [
                    ["Phase", "Recette"],
                    ["{{phase.titre}}", "{{#si phase.livrables non vide}}x{{/si}}"],
                ]
            ),
            tableau_docs(
                [["Étude", "{{numero}}"], ["{{#si type_client vaut Particulier}}Né", "-"]]
            ),
            paragraphe("Fin"),
            entete="{{#suite}}",
        )
    )

    analyse = analyser_document(structure)

    assert set(_codes(analyse)) == {CodeConstat.DIRECTIVE_INCONNUE}
    messages = " ".join(_messages(analyse))
    for attendue in (
        "{{#if type_client is Entreprise}}",
        "{{/if}}",
        "{{#if phase.livrables not empty}}",
        "{{#if type_client is Particulier}}",
        "{{#continued}}",
    ):
        assert f"écrivez « {attendue} »" in messages
    # Rien n'est interprété : ni bloc, ni ligne conditionnelle, ni bloc du texte de la ligne.
    assert (analyse.blocs, analyse.lignes) == ((), ())
    (tableau_lu,) = analyse.tableaux
    assert tableau_lu.blocs == ((), ())
    # Les marques françaises restent des directives : jamais demandées comme balises.
    assert "#si type_client vaut Entreprise" in analyse.cles_composition
    assert "/si" in analyse.cles_composition


def test_un_slides_a_l_ancienne_syntaxe_est_refuse_a_chaque_lieu_et_jamais_compose():
    structure = lire_presentation(
        presentation(
            diapositive("phase", forme("t", "{{phase.titre}}"), notes="{{#repeter phases}}"),
            diapositive(
                "grille", groupe("c", forme("c1", "{{phase.titre}}")), notes="{{#grille phases}}"
            ),
            diapositive(
                "annexe",
                forme("p", "{{#pages_annexe}} pages, {{#suite}}"),
                groupe("g", forme("g1", "x"), titre="{{#si type_client vaut Entreprise}}"),
                notes="{{#annexe}}\n{{#si livrables non vide}}",
            ),
        )
    )

    analyse = analyser_presentation(structure)

    assert set(_codes(analyse)) == {CodeConstat.DIRECTIVE_INCONNUE}
    messages = " ".join(_messages(analyse))
    for attendue in (
        "{{#repeat phases}}",
        "{{#grid phases}}",
        "{{#appendix_pages}}",
        "{{#continued}}",
        "{{#if type_client is Entreprise}}",
        "{{#appendix}}",
        "{{#if livrables not empty}}",
    ):
        assert f"écrivez « {attendue} »" in messages
    assert messages.count("Diapositive 3 : ") == 5
    assert (analyse.repetitions, analyse.grilles, analyse.paginations) == ((), (), ())
    assert (analyse.conditions, analyse.groupes) == ((), ())


def test_un_echeancier_a_l_ancienne_syntaxe_nomme_ses_titres_et_sa_directive():
    legende = [
        forme("z", "", titre="zone", largeur=9_000_000, hauteur=4_000_000),
        forme("p", "Phase", titre="phase", fond=(0.2, 0.4, 0.8)),
        forme("r", "Recette", titre="Recette", fond=(0.6, 0.8, 1.0)),
        forme("o", "Option", titre="option", fond=(0.8, 0.8, 0.8)),
        forme("e", "", titre="Jalon envoyé"),
        forme("v", "", titre="jalon valide"),
        tableau("temps", [["", "S1"], ["{{phase.titre}}", ""]]),
    ]
    francais = presentation(diapositive("planning", *legende, notes="{{#timeline}}"))

    analyse = analyser_presentation(lire_presentation(francais))

    # Un constat par ancien titre, qui donne le titre anglais — pas de « légende absente ».
    assert analyse.constats == tuple(
        Constat(
            CodeConstat.LEGENDE_ABSENTE,
            f"Diapositive 1 : le texte alternatif « {ancien} » est de l'ancienne syntaxe : "
            f"écrivez « {nouveau} ».",
        )
        for ancien, nouveau in (
            ("Recette", "acceptance"),
            ("Jalon envoyé", "milestone sent"),
            ("jalon valide", "milestone validated"),
        )
    )
    assert analyse.echeanciers == ()


# --- Directives de signature ---------------------------------------------------------------

SIGNATURES = ("#signature president", "#signature recipient")


def test_sig_les_directives_de_signature_d_un_docs_sont_relevees_et_laissees_en_place():
    """Dans le corps comme dans une cellule, à côté d'un bloc : relevées, retirées des balises
    ordinaires, et sans rendu ni constat — la copie les garde telles quelles."""
    analyse = analyser_document(
        lire_document(
            document(
                paragraphe("Convention {{numero}}"),
                paragraphe("{{#if livrables not empty}}"),
                paragraphe("Pour ETIC : {{#signature president}}"),
                paragraphe("{{/if}}"),
                tableau_docs([["Le client", "{{ #signature recipient }}"]]),
            )
        )
    )

    assert analyse.constats == ()
    assert roles_signature(analyse.cles_composition) == {"president", "recipient"}
    assert set(SIGNATURES) <= analyse.cles_composition
    assert "numero" not in analyse.cles_composition
    # Le bloc ne voit pas la directive qu'il contient : ni constat, ni unité de plus.
    (bloc,) = analyse.blocs
    assert bloc.condition.cible == "livrables"
    assert analyse.tableaux == ()


def test_sig_un_docs_aux_seules_directives_de_signature_n_a_aucun_rendu():
    """Un template sans autre marqueur s'analyse (une directive annonce des marqueurs) : ses
    directives sortent des balises ordinaires, et il suit le chemin sans rendu."""
    texte = "Contrat {{numero}}\n{{#signature president}}\n{{#signature recipient}}"
    assert porte_des_marqueurs(formes_du_texte(texte))
    assert roles_signature(formes_du_texte(texte)) == {"president", "recipient"}

    analyse = analyser_document(
        lire_document(
            document(
                paragraphe("Contrat {{numero}}"),
                paragraphe("{{#signature president}}"),
                paragraphe("{{#signature recipient}}"),
            )
        )
    )

    assert (analyse.constats, analyse.porte_des_rendus) == ((), False)
    assert analyse.cles_composition == frozenset(SIGNATURES)


@pytest.mark.parametrize("argument", ["président", "client", "destinataire", ""])
def test_sig_une_directive_de_signature_a_l_argument_inconnu_est_un_constat(argument):
    cle = f"#signature {argument}".strip()
    analyse = analyser_document(lire_document(document(paragraphe(f"{{{{{cle}}}}}"))))

    assert _codes(analyse) == [CodeConstat.DIRECTIVE_INCONNUE]
    assert "« {{#signature president}} » ou « {{#signature recipient}} »" in (
        analyse.constats[0].message
    )
    assert cle in analyse.cles_composition


def test_sig_une_directive_de_signature_dans_un_en_tete_est_mal_placee():
    analyse = analyser_document(
        lire_document(document(paragraphe("Texte"), entete="{{#signature president}}"))
    )

    assert _codes(analyse) == [CodeConstat.DIRECTIVE_MAL_PLACEE]
    assert "répétée sur chaque page" in analyse.constats[0].message


def test_sig_les_directives_de_signature_d_un_slides_se_lisent_dans_les_formes_et_tableaux():
    analyse = analyser_presentation(
        lire_presentation(
            presentation(
                diapositive(
                    "signatures",
                    forme("etic", "Pour ETIC {{#signature president}}"),
                    tableau("client", [["Le client"], ["{{#signature recipient}}"]]),
                )
            )
        )
    )

    assert analyse.constats == ()
    assert roles_signature(analyse.cles_composition) == {"president", "recipient"}
    assert set(SIGNATURES) <= analyse.cles_composition
    assert (analyse.paginations, analyse.porte_des_rendus) == ((), False)


@pytest.mark.parametrize(
    ("elements", "notes", "attendu"),
    [
        ((), "{{#signature president}}", "notes du présentateur"),
        ((forme("f", "", titre="{{#signature president}}"),), "", "texte alternatif"),
        (
            (forme("t", "{{phase.titre}} {{#signature president}}"),),
            "{{#repeat phases}}",
            "diapositive répétée sur les phases",
        ),
    ],
)
def test_sig_une_directive_de_signature_hors_du_pdf_ou_repetee_est_mal_placee(
    elements, notes, attendu
):
    analyse = analyser_presentation(
        lire_presentation(presentation(diapositive("d", *elements, notes=notes)))
    )

    assert _codes(analyse) == [CodeConstat.DIRECTIVE_MAL_PLACEE]
    assert attendu in analyse.constats[0].message


def test_sig_le_constat_d_un_type_signable_sans_directive_ne_vaut_que_pour_lui():
    assert est_signature("#signature president")
    assert est_signature("#signature autre")
    assert not est_signature("#signatures president")
    assert not est_signature("#signature-president")
    assert not est_signature("signature")
    # Une directive voisine n'est pas une signature : elle reste au contrôle ordinaire.
    analyse = analyser_document(lire_document(document(paragraphe("{{#signature-president}}"))))
    assert _codes(analyse) == [CodeConstat.DIRECTIVE_INCONNUE]
    assert constats_signature({"president", "recipient"}, signable=True) == ()
    assert constats_signature(set(), signable=False) == ()
    (constat,) = constats_signature({"president"}, signable=True)
    assert constat.code is CodeConstatSignature.SIGNATURE_ABSENTE
    assert "« {{#signature recipient}} »" in constat.message
    assert [c.code for c in constats_signature((), signable=True)] == [
        CodeConstatSignature.SIGNATURE_ABSENTE
    ] * 2
    assert "signature_absente" not in {code.value for code in CodeConstat}
