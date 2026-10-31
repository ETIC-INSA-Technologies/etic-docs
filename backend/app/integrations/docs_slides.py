"""Clients Google Docs et Google Slides — **remplissage et composition d'un document** (GEN-03).

§5.5, §5.7, INT-05, NFR-03, NFR-06, NFR-07. Deux gestes de la génération, dans cet ordre :

- `lire_entier()` lit le **template** pour relever les balises qu'il porte réellement (son
  `texte`) et, s'il en a, ses marqueurs (sa `structure()`), en un seul `get`. Avant la copie,
  parce que GEN-04 refuse une génération incomplète et qu'un refus après la copie laisserait le
  fichier orphelin qu'interdit NFR-06 ; `texte()` en est le relevé seul ;
- `remplacer_balises()` remplit la **copie** déposée par `drive.copier`.

Et deux de plus pour la **génération composée** (§5.7, GEN-09 à GEN-15), branchées par les
exécuteurs des rendus (`services/rendus/executeur_docs.py`, `executeur_slides.py`) :

- `lire_structure()` lit un template ou sa copie avec ses identifiants d'objets, indices et
  tailles (`docs_slides_structure`) — ce qu'un rendu doit savoir pour dupliquer, insérer ou
  supprimer, et ce que le contrôle des marqueurs lit (`services/rendus/marqueurs.py`) ;
- `appliquer()` envoie un lot de requêtes quelconques (`docs_slides_requetes`) en un seul
  `batchUpdate`, atomique côté Google.

La copie garde le type de sa source, et c'est ce type qui désigne l'API :
`application/vnd.google-apps.document` → API Google Docs, `…presentation` → API Google Slides.

**Ce module ne connaît pas la convention des balises, et c'est voulu.** Une balise s'écrit
`{{cle}}` (GEN-02), mais cette forme est rendue par `services/resolution_balises.py`
(`marqueur`, `MOTIF_BALISE`), qui en a besoin de toute façon pour relever les balises réellement
présentes dans un document. La faire vivre **aussi** ici la ferait vivre à deux endroits, donc
diverger un jour : `remplacer_balises` reçoit le **texte à chercher** tel quel et le remplace. Une
couche d'intégration transporte, elle n'interprète pas.

**Moindre privilège (INT-05, NFR-03) — rien à ajouter côté scopes.** `documents.batchUpdate`,
`presentations.batchUpdate`, `documents.get` et `presentations.get` acceptent tous
`https://www.googleapis.com/auth/drive`, déjà demandé par le client Drive. Demander en plus
`auth/documents` et `auth/presentations` n'aurait
rien restreint : ces scopes s'ajoutent, ils ne remplacent pas celui du Drive, dont la génération a
besoin de bout en bout (copier, exporter, téléverser). Le périmètre réel reste l'appartenance du
compte de service au **seul** Drive partagé « ETIC Docs ».

Ce qui reste à faire **côté Google Cloud**, et qui n'est pas une affaire de scope : **activer
l'API Google Docs et l'API Google Slides** dans le projet. Sans cette activation, un appel part et
revient en `403 accessNotConfigured` — traduit ici en `IntegrationError` `http_403`, donc en `502`
lisible, mais dont la cause est une case à cocher dans la console.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from app.integrations.base import SERVICE_DRIVE, IntegrationError
from app.integrations.docs_slides_requetes import remplacer_tout_texte
from app.integrations.docs_slides_structure import (
    MASQUE_DOCUMENT,
    MASQUE_PRESENTATION,
    StructureDocument,
    StructurePresentation,
    iterer_onglets,
    lire_document,
    lire_presentation,
)
from app.integrations.drive import (
    MIME_DOCUMENT,
    MIME_PRESENTATION,
    SCOPES_DRIVE,
    ClientGoogle,
)

logger = logging.getLogger(__name__)

#: Scopes de la génération : **ceux du Drive, et aucun autre** (voir l'en-tête de module).
SCOPES_DOCS_SLIDES: Final[tuple[str, ...]] = SCOPES_DRIVE

#: Types de template que la génération sait remplir. Un template d'un autre type (PDF, Sheets)
#: est une erreur de configuration du référentiel, pas un cas d'exécution : elle se voit au
#: rattachement du template (ADM-03), avant qu'une génération ne soit lancée.
MIMES_TEMPLATE_SUPPORTES: Final[frozenset[str]] = frozenset({MIME_DOCUMENT, MIME_PRESENTATION})


def est_template_supporte(mime_type: str) -> bool:
    """Un template de ce type peut-il être rempli ? (ADM-03, avant toute génération)."""
    return mime_type in MIMES_TEMPLATE_SUPPORTES


#: Masque de `DocsSlidesClient.revision` : la révision seule.
MASQUE_REVISION: Final[str] = "revisionId"


@dataclass(frozen=True, slots=True)
class LectureEntiere:
    """La réponse entière d'un `documents.get` ou `presentations.get` (`lire_entier`)."""

    mime_type: str
    reponse: Mapping[str, Any]

    @property
    def revision(self) -> str | None:
        """Le `revisionId` de la réponse, entière ou masquée ; `None` s'il manque."""
        return self.reponse.get("revisionId") or None

    @property
    def texte(self) -> str:
        """Le texte relevé, paragraphe par paragraphe — celui de `DocsSlidesClient.texte()`."""
        paragraphes = (
            _paragraphes_document(self.reponse)
            if self.mime_type == MIME_DOCUMENT
            else _paragraphes_presentation(self.reponse)
        )
        return "\n".join(paragraphes)

    def structure(self) -> StructurePresentation | StructureDocument:
        """La structure — celle de `DocsSlidesClient.lire_structure()`, lue sans masque."""
        if self.mime_type == MIME_DOCUMENT:
            return lire_document(self.reponse)
        return lire_presentation(self.reponse)


def occurrences_remplacees(reponse: Mapping[str, Any] | None) -> int:
    """`occurrencesChanged` de la réponse d'un `replaceAllText` (Docs ou Slides) ; `0` pour une
    réponse absente, vide ou d'une autre requête."""
    remplacement = (reponse or {}).get("replaceAllText") or {}
    return int(remplacement.get("occurrencesChanged") or 0)


class DocsSlidesClient(ClientGoogle):
    """Remplissage des balises d'un document ou d'une présentation Google (GEN-03, §5.5).

    Même socle que `DriveClient` : même compte de service, même traduction des pannes (NFR-06),
    même nom de service dans les erreurs — les trois API parlent du même Drive partagé. Les
    lectures sont rejouées par `num_retries` de `googleapiclient` (NFR-07) ; un `batchUpdate`,
    **jamais** (`_batch_update`).

    Deux services `googleapiclient` au lieu d'un, `docs` et `slides`, construits **par thread**,
    **dans** la fonction que l'exécuteur joue, et **à la demande** : une association qui n'a que
    des templates Docs ne construira jamais le service Slides.

    En production, passer par `client_docs_slides_partage()` : un client par processus garde ses
    services construits d'une génération à l'autre, là où un client neuf par requête repaierait la
    découverte de l'API et la signature du jeton.
    """

    SCOPES = SCOPES_DOCS_SLIDES

    #: API et version de chacun des deux services, par type de fichier.
    _APIS: Final[Mapping[str, tuple[str, str]]] = {
        MIME_DOCUMENT: ("docs", "v1"),
        MIME_PRESENTATION: ("slides", "v1"),
    }

    async def remplacer_balises(
        self, *, file_id: str, mime_type: str, remplacements: Mapping[str, str]
    ) -> dict[str, int]:
        """Remplace toutes les balises d'un document, **en un seul `batchUpdate`** (GEN-03).

        `remplacements` va du **texte à chercher** — le marqueur complet, `{{numero_etude}}` — au
        texte qui le remplace. C'est exactement ce que rend
        `services/resolution_balises.ResolutionBalises.remplacements()` : la convention des balises
        vit là-bas, et une seule fois (voir l'en-tête de module).

        Rend, pour chaque texte cherché, le **nombre d'occurrences remplacées** —
        `occurrencesChanged` de l'API. Un `0` n'est pas une erreur : il signifie que le référentiel
        (§8.3) déclare une balise que le template ne contient pas. L'appel réussit, et c'est à
        l'orchestration de décider ce qu'elle en fait ; le client, lui, ne juge pas.

        **Ce que `replaceAllText` garantit réellement**, d'après la référence des deux API
        (`documents.batchUpdate`, `presentations.batchUpdate`), vérifiée le 2026-09-26 :

        - « Each request is validated before being applied. If any request is not valid, then the
          entire request will fail and nothing will be applied. » — une balise mal formée ne
          produit **pas** un document à moitié rempli ;
        - « The updates in your request are guaranteed to be applied together atomically. » — les
          N remplacements sont **une seule** transaction côté Google. C'est la raison de fond du
          lot unique ; l'économie d'appels (un au lieu de N, §14.3) n'en est que le bénéfice
          visible ;
        - la portée. `tabsCriteria` (Docs) omis : « When omitted, the replacement applies to all
          tabs. » `pageObjectIds` (Slides) omis : « If non-empty, limits the matches to page
          elements only on the given pages » — donc aucune restriction de page. Côté Slides, le
          critère cherche « text in a shape » et « in the shape or table » : formes et tableaux
          sont couverts. Les deux références s'arrêtent là : elles ne disent rien de ce qui arrive
          à une balise **coupée en deux fragments de mise en forme** dans le template (une lettre
          passée en gras, une correction orthographique acceptée). Rien n'est donc promis ici à ce
          sujet, et c'est le genre de piège qui se constate sur un vrai template, pas dans un test.

        **Ordre des remplacements.** Les requêtes d'un lot s'appliquent **dans l'ordre**. Un texte
        de remplacement qui contiendrait littéralement une autre balise serait donc repris par une
        requête postérieure. Les requêtes sont construites par texte cherché **trié** : le
        comportement est au moins **déterministe** et reproductible, ce qu'un dictionnaire ne
        garantissait pas.

        **Valeur vide ou absente : pas le problème de ce client.** Il remplace ce qu'on lui donne,
        exactement. Un document à trous est refusé **en amont**, avant la copie du template :
        GEN-04 veut la liste des données manquantes et leur provenance, ce qui se décide dans
        l'orchestration, avec le contexte d'étude sous les yeux — pas ici, où une chaîne vide est
        indiscernable d'une chaîne vide voulue.

        `ValueError` si le fichier n'est ni un Google Docs ni un Google Slides : l'appelant
        traduit ce refus en erreur métier (le template du référentiel est d'un type inexploitable).
        """
        if mime_type not in self._APIS:
            raise ValueError(f"Type de template non remplissable : {mime_type!r}")
        if not remplacements:
            # Un `requests` vide est refusé par les deux API (`400`). Rien à remplacer est un
            # résultat valide, pas une panne à traduire.
            return {}

        cherches = sorted(remplacements)
        # Sans critère de page ni d'onglet, `replaceAllText` a le même corps dans les deux API :
        # `matchCase` y est posé — `{{Client}}` et `{{client}}` sont deux balises, pas une.
        requetes = [remplacer_tout_texte(cherche, remplacements[cherche]) for cherche in cherches]
        reponses = await self._batch_update(file_id, mime_type, requetes, "remplacer les balises")
        return self._occurrences(cherches, reponses)

    async def appliquer(
        self, *, file_id: str, mime_type: str, requetes: Sequence[Mapping[str, Any]]
    ) -> list[dict[str, Any]]:
        """Applique un lot de requêtes quelconques en **un seul** `batchUpdate` (§5.7).

        Les requêtes viennent des constructeurs de `docs_slides_requetes` ; Google les valide
        toutes avant d'en appliquer une, puis les applique **dans l'ordre** et **atomiquement** :
        un lot refusé ne laisse rien (même garantie que `remplacer_balises`, NFR-06).

        Rend une réponse **par requête**, dans l'ordre — `{}` pour une requête sans réponse
        (`deleteObject`, `insertTableRows`…), `{"duplicateObject": {"objectId": …}}` pour une
        duplication, `{"replaceAllText": {"occurrencesChanged": …}}` pour un remplacement
        (`occurrences_remplacees`). Une réponse plus courte que le lot est complétée par des
        `{}` plutôt que de lever au milieu d'une génération.

        Même traduction des pannes que les autres appels, mais **aucun rejeu** (`_batch_update`) :
        un `batchUpdate` refusé est une `IntegrationError` `http_400`, sans rien du document dans
        le message (NFR-05). Un lot vide n'appelle pas l'API, que Google refuserait en `400`.

        `ValueError` si le fichier n'est ni un Google Docs ni un Google Slides.

        Appelé par les exécuteurs des rendus (`services/rendus/executeur_docs.py`,
        `services/rendus/executeur_slides.py`).
        """
        if mime_type not in self._APIS:
            raise ValueError(f"Type de document non modifiable : {mime_type!r}")
        if not requetes:
            return []
        reponses = await self._batch_update(
            file_id, mime_type, [dict(r) for r in requetes], "composer un document"
        )
        return [
            dict(reponses[rang]) if rang < len(reponses) else {} for rang in range(len(requetes))
        ]

    async def lire_structure(
        self, *, file_id: str, mime_type: str
    ) -> StructurePresentation | StructureDocument:
        """Structure d'un Google Slides ou d'un Google Docs, pour composer (§5.7).

        À la différence de `texte()`, garde ce qu'un rendu doit viser : identifiants d'objets,
        rang des diapositives, tailles et transformations (Slides, en EMU), indices de début et
        de fin (Docs, en unités UTF-16), lignes et cellules des tableaux, taille de police de
        chaque fragment. Voir `docs_slides_structure` pour le modèle.

        **Un masque `fields`** ne demande que l'utile (`MASQUE_PRESENTATION`, `MASQUE_DOCUMENT`) :
        ni masters, ni layouts, ni la plupart des styles. Le choix inverse de `texte()`, et pour
        une raison inverse : là, un masque incomplet ferait manquer une balise ; ici, un élément
        non décrit reste visible (`SorteElement.AUTRE`) et un sous-arbre trop profond est demandé
        entier.

        Ce qui est lu, et qui diffère de `texte()` :

        - **Slides** — les notes du présentateur **sont** lues (`Diapositive.notes`) : un rendu
          peut y trouver une consigne ; ce n'est pas un relevé de balises ;
        - **Docs** — tous les onglets (`includeTabsContent=True`), à plat ; le corps en éléments
          structurels, et les en-têtes et pieds par identifiant de segment. Les notes de bas de
          page et le contenu d'un sommaire ne sont pas détaillés.

        `ValueError` si le fichier n'est ni un Google Docs ni un Google Slides ;
        `IntegrationError` `reponse_inexploitable` pour un document sans onglet.
        """
        if mime_type not in self._APIS:
            raise ValueError(f"Type de document non lisible : {mime_type!r}")
        masque = MASQUE_DOCUMENT if mime_type == MIME_DOCUMENT else MASQUE_PRESENTATION
        return await self._get(
            file_id,
            mime_type,
            LectureEntiere.structure,
            libelle="lire la structure d'un document",
            fields=masque,
        )

    async def _batch_update(
        self, file_id: str, mime_type: str, requetes: list[dict[str, Any]], libelle: str
    ) -> list[Any]:
        """Un `batchUpdate`, une requête HTTP ; rend la liste `replies`.

        Service et requête sont construits **dans** `_executer`, donc dans le thread qui
        l'exécute (voir `ClientGoogle`). Les deux API diffèrent par le nom de la collection et
        celui du paramètre d'identifiant ; le corps, lui, a la même forme.

        **Aucun rejeu** (`num_retries=0`), comme `DriveClient.copier` : un lot n'est pas
        idempotent. `googleapiclient` rejouerait après un délai dépassé ou un `5xx`, alors que
        Google a pu appliquer le lot : une composition Slides échouerait en `400` (identifiants
        déjà pris), une composition Docs insérerait ou supprimerait **une seconde fois** à des
        indices décalés, et un remplacement rendrait `occurrencesChanged = 0`, donc un faux
        `409 balise_non_remplacee`. Un lot en échec fait échouer la génération, compensée
        (NFR-06), que l'utilisateur relance. Son délai est `GOOGLE_TIMEOUT_LOT_SECONDS`.
        """
        http_error = _erreur_http_google()
        corps = {"requests": requetes}

        def _executer() -> dict[str, Any]:
            service = self._service(mime_type, self._delai_lot)
            requete = (
                service.documents().batchUpdate(documentId=file_id, body=corps)
                if mime_type == MIME_DOCUMENT
                else service.presentations().batchUpdate(presentationId=file_id, body=corps)
            )
            return requete.execute(num_retries=0)

        reponse = await self._appeler(_executer, http_error, libelle)
        return list((reponse or {}).get("replies") or [])

    async def texte(self, *, file_id: str, mime_type: str) -> str:
        """Texte d'un template Google Docs ou Slides, **paragraphe par paragraphe** (GEN-04).

        Sert au relevé des balises **réellement présentes** dans un template
        (`services/resolution_balises.cles_du_texte`) : c'est ce qui permet de refuser une
        génération **avant** la copie, quand le template porte un `{{…}}` que le référentiel ne
        déclare pas — un refus après la copie laisserait le fichier orphelin que NFR-06 interdit.

        Lecture seule (`documents.get`, `presentations.get`), couverte par `auth/drive` : aucun
        scope de plus. Rend les paragraphes joints par des retours à la ligne ; l'appelant y passe
        son motif de balise.

        **Les fragments d'un même paragraphe sont concaténés avant d'être rendus.** C'est le seul
        point qui compte vraiment ici : Google découpe un paragraphe en `textRun` dès qu'une mise
        en forme change, et un `{{numero_etude}}` dont une lettre a été passée en gras arrive en
        deux morceaux. Les relever séparément ferait manquer la balise, donc générer un document à
        trous sans que personne ne l'ait vu. C'est aussi le seul endroit du dépôt qui **compense**
        ce découpage : `replaceAllText` ne promet rien à ce sujet (voir `remplacer_balises`), et
        une balise trouvée ici mais non remplacée là-bas se verra à son `occurrencesChanged` nul.

        Ce qui est parcouru, et pourquoi :

        - **Docs** — `includeTabsContent=True`, donc **tous les onglets** (enfants compris) : c'est
          exactement la portée de `replaceAllText` sans `tabsCriteria`, et relever moins que ce
          qu'on remplace serait incohérent. Dans chaque onglet : corps, **cellules de tableau**,
          sommaire, en-têtes, pieds de page et notes de bas de page — tout ce qui part dans le
          document livré ;
        - **Slides** — les `slides` : formes, cellules de tableau et éléments groupés,
          récursivement. Ni les `masters` ni les `layouts` (un template ETIC écrit dans ses
          diapositives), ni les **notes du présentateur** : une balise laissée dans une note n'est
          pas une donnée du document, et faire échouer une génération pour un commentaire de
          rédaction serait un mauvais service.

          L'asymétrie est **volontaire et bénigne**, et il vaut la peine de savoir pourquoi :
          `pageObjectIds` ne fait que *restreindre* (« If non-empty, limits the matches… »), donc
          omis, le remplacement atteint aussi les pages de notes — la référence ne le dit pas en
          ces termes, c'est une déduction de ce qu'elle dit. Conséquence : une balise **déclarée**
          laissée dans une note est quand même remplie, et le document n'a pas de trou ; seule une
          balise **inconnue du référentiel** y survivrait en clair. C'est-à-dire un commentaire de
          rédaction, pas une donnée contractuelle.

        Aucun masque `fields` n'est posé : le texte se cache dans une union de types imbriqués dont
        le masque serait long et, surtout, **silencieusement incomplet** le jour où un élément
        nouveau apparaît. Un masque qui laisse échapper une balise est précisément la panne que
        GEN-04 ne doit pas avoir ; quelques dizaines de kilo-octets de styles en trop, si.

        `ValueError` si le fichier n'est ni un Google Docs ni un Google Slides.
        """
        return (await self.lire_entier(file_id=file_id, mime_type=mime_type)).texte

    async def lire_entier(self, *, file_id: str, mime_type: str) -> LectureEntiere:
        """Un Google Docs ou Slides lu **en un `get`, sans masque** : son texte (`texte()`) et,
        à la demande, sa structure (`lire_structure()`), tirés de la même réponse.

        C'est la lecture d'un template avant la génération (`types_document.examiner_template`) :
        le relevé des balises et l'analyse des marqueurs portent sur un seul et même état du
        fichier, en un appel au lieu de deux. Le masque de `lire_structure` ne fait que
        restreindre la réponse (« fields » de la référence) : la structure lue sur la réponse
        entière est la même.

        `ValueError` si le fichier n'est ni un Google Docs ni un Google Slides.
        """
        if mime_type not in self._APIS:
            raise ValueError(f"Type de template non lisible : {mime_type!r}")
        return await self._get(
            file_id, mime_type, lambda lu: lu, libelle="lire le texte d'un template"
        )

    async def revision(self, *, file_id: str, mime_type: str) -> str | None:
        """Le `revisionId` d'un Google Docs ou Slides, sous masque : quelques octets.

        Il change avec le contenu dès l'enregistrement : c'est lui qui indexe le cache de
        l'analyse des templates (`types_document.examiner_template`). Google le dit opaque, et
        libre de changer pour des raisons internes — au pire une relecture de trop : il ne sert
        qu'à ce cache, et ne se conserve pas. `None` si la réponse n'en porte pas.

        `ValueError` si le fichier n'est ni un Google Docs ni un Google Slides.
        """
        if mime_type not in self._APIS:
            raise ValueError(f"Type de template non lisible : {mime_type!r}")
        return await self._get(
            file_id,
            mime_type,
            lambda lu: lu.revision,
            libelle="lire la révision d'un template",
            fields=MASQUE_REVISION,
        )

    async def _get[T](
        self,
        file_id: str,
        mime_type: str,
        lire: Callable[[LectureEntiere], T],
        *,
        libelle: str,
        fields: str | None = None,
    ) -> T:
        """Un `documents.get` (tous onglets) ou `presentations.get`, sous masque `fields` s'il
        est donné, rejoué par `num_retries` comme toute lecture.

        `lire` tire de la réponse ce que l'appelant en garde ; il tourne **dans** le thread de
        l'exécuteur, avec la requête : le parcours d'une réponse de plusieurs centaines de
        kilo-octets ne bloque pas la boucle d'événements.
        """
        http_error = _erreur_http_google()
        masque = {} if fields is None else {"fields": fields}

        def _executer() -> T:
            service = self._service(mime_type)
            requete = (
                service.documents().get(documentId=file_id, includeTabsContent=True, **masque)
                if mime_type == MIME_DOCUMENT
                else service.presentations().get(presentationId=file_id, **masque)
            )
            reponse = requete.execute(num_retries=self._max_retries)
            return lire(LectureEntiere(mime_type=mime_type, reponse=reponse or {}))

        return await self._appeler(_executer, http_error, libelle)

    @staticmethod
    def _occurrences(cherches: list[str], reponses: list[Any]) -> dict[str, int]:
        """Apparie les réponses aux requêtes — « The order of replies matches that of the
        requests. »

        Une réponse plus courte que la liste des requêtes ne devrait pas exister ; si elle
        arrivait, mieux vaut un `0` explicite qu'une `IndexError` au milieu d'une génération.
        """
        return {
            cherche: occurrences_remplacees(reponses[rang] if rang < len(reponses) else None)
            for rang, cherche in enumerate(cherches)
        }

    # ------------------------------------------------------------------ interne

    def _service(self, mime_type: str, delai: float | None = None) -> Any:
        """Service Docs **ou** Slides, propre au thread courant (`httplib2` n'est pas thread-safe),
        au délai d'une lecture par défaut. À n'appeler que dans une fonction passée à `_appeler`
        — construit sur la boucle, il serait partagé par tous les threads de l'exécuteur."""
        api, version = self._APIS[mime_type]
        return self._service_du_thread(api, version, self._timeout if delai is None else delai)


# --------------------------------------------------------------------------------------
# Parcours du texte — les structures des deux API, et rien d'autre
# --------------------------------------------------------------------------------------


def _paragraphes_document(document: Mapping[str, Any]) -> list[str]:
    """Paragraphes d'un Google Docs, **tous onglets confondus** (`includeTabsContent=True`).

    `IntegrationError` si la réponse ne porte aucun onglet : avec `includeTabsContent=True`, le
    contenu vit dans `tabs` et nulle part ailleurs — « Document content populates in the
    `Document.tabs` field instead of the text content fields ». Une réponse sans onglet rendrait
    un texte vide, donc un template « sans balise », donc un refus de génération incompréhensible.
    Mieux vaut nommer la panne.
    """
    onglets = [
        onglet["documentTab"]
        for onglet in iterer_onglets(document.get("tabs") or [])
        if isinstance(onglet.get("documentTab"), Mapping)
    ]
    if not onglets:
        raise IntegrationError(
            SERVICE_DRIVE,
            "reponse_inexploitable",
            "Le document Google lu ne porte aucun onglet exploitable.",
        )
    paragraphes: list[str] = []
    for onglet in onglets:
        for conteneur in _conteneurs_onglet(onglet):
            paragraphes.extend(_paragraphes_structurels(conteneur.get("content") or []))
    return paragraphes


def _conteneurs_onglet(onglet: Mapping[str, Any]) -> Iterator[Mapping[str, Any]]:
    """Corps, en-têtes, pieds de page et notes de bas de page : tout ce qui est livré.

    Le corps ne contient « the full document contents except headers, footers and footnotes » —
    ignorer les trois autres laisserait un `{{…}}` d'en-tête invisible au relevé.
    """
    corps = onglet.get("body")
    if isinstance(corps, Mapping):
        yield corps
    for nom in ("headers", "footers", "footnotes"):
        for element in (onglet.get(nom) or {}).values():
            if isinstance(element, Mapping):
                yield element


def _paragraphes_structurels(elements: Iterable[Any]) -> Iterator[str]:
    """Paragraphes d'une liste de `StructuralElement`, cellules de tableau comprises.

    Récursif : un tableau contient des lignes, des cellules, et chaque cellule une liste
    d'éléments structurels — donc éventuellement un autre tableau.
    """
    for element in elements:
        if not isinstance(element, Mapping):
            continue
        paragraphe = element.get("paragraph")
        if isinstance(paragraphe, Mapping):
            yield _fragments_concatenes(paragraphe.get("elements") or [])
            continue
        tableau = element.get("table")
        if isinstance(tableau, Mapping):
            for ligne in tableau.get("tableRows") or []:
                for cellule in (ligne or {}).get("tableCells") or []:
                    yield from _paragraphes_structurels((cellule or {}).get("content") or [])
            continue
        sommaire = element.get("tableOfContents")
        if isinstance(sommaire, Mapping):
            yield from _paragraphes_structurels(sommaire.get("content") or [])
        # `sectionBreak` ne porte pas de texte : rien à relever.


def _fragments_concatenes(fragments: Iterable[Any]) -> str:
    """Les `textRun` d'un paragraphe (Docs) ou d'un `TextContent` (Slides), **recollés**.

    Sans cette concaténation, une balise coupée par un changement de mise en forme serait
    introuvable. Voir `DocsSlidesClient.texte`.
    """
    return "".join(
        str(((fragment or {}).get("textRun") or {}).get("content") or "")
        for fragment in fragments
        if isinstance(fragment, Mapping)
    )


def _paragraphes_presentation(presentation: Mapping[str, Any]) -> list[str]:
    """Textes d'une présentation : ses diapositives, et elles seules (voir `texte`)."""
    paragraphes: list[str] = []
    for diapositive in presentation.get("slides") or []:
        if isinstance(diapositive, Mapping):
            paragraphes.extend(_textes_elements(diapositive.get("pageElements") or []))
    return paragraphes


def _textes_elements(elements: Iterable[Any]) -> Iterator[str]:
    """Textes des `pageElement` d'une diapositive — formes, tableaux, groupes (récursif)."""
    for element in elements:
        if not isinstance(element, Mapping):
            continue
        forme = element.get("shape")
        if isinstance(forme, Mapping):
            yield _texte_contenu(forme.get("text") or {})
            continue
        tableau = element.get("table")
        if isinstance(tableau, Mapping):
            for ligne in tableau.get("tableRows") or []:
                for cellule in (ligne or {}).get("tableCells") or []:
                    yield _texte_contenu((cellule or {}).get("text") or {})
            continue
        groupe = element.get("elementGroup")
        if isinstance(groupe, Mapping):
            yield from _textes_elements(groupe.get("children") or [])
        # Une image ou une vidéo ne porte pas de texte : rien à relever.


def _texte_contenu(contenu: Mapping[str, Any]) -> str:
    """Texte d'un `TextContent` de Slides — ses `textElements` recollés."""
    return _fragments_concatenes(contenu.get("textElements") or [])


#: Client partagé par le processus — voir `client_docs_slides_partage`.
_client_partage: DocsSlidesClient | None = None


def client_docs_slides_partage() -> DocsSlidesClient:
    """Le client Docs/Slides **du processus**, créé au premier appel (§14.3).

    Paresseux comme `client_drive_partage()` : la configuration est lue au premier usage, et les
    services `googleapiclient` sont construits à la première génération, pas à l'import.
    """
    global _client_partage
    if _client_partage is None:
        _client_partage = DocsSlidesClient()
    return _client_partage


def reinitialiser_client_docs_slides() -> None:
    """Oublie le client partagé — entre deux tests (`ARCHITECTURE.md` §11)."""
    global _client_partage
    _client_partage = None


def _erreur_http_google() -> Any:
    """Importe `HttpError` à l'usage — même import différé que `drive.py`, et pour la même raison.

    Nommée autrement que le `_charger_google` de `drive.py`, qui rend un couple : deux contrats
    sous un même nom finissent par se confondre.

    `googleapiclient` est lourd : un module qui ne génère aucun document ne doit pas payer son
    import.
    """
    from googleapiclient.errors import HttpError

    return HttpError
