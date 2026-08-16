"""Attribution du numéro d'étude — MET-13, MET-14, MET-15 (cahier §5.1).

**Ce module est LA voie unique d'attribution du numéro d'étude dans tout le code.**
C'est un critère d'acceptation vérifiable par recherche : aucune autre fonction, aucun
formulaire, aucune migration, aucun endpoint ne doit produire, saisir ou modifier un
numéro d'étude. ETIC Docs ne possède **aucune séquence interne** et ne demande **aucune
saisie manuelle** (§15.1 tranchée) : le numéro est *dérivé*, jamais *choisi*.

Règle (MET-13) : le numéro est constitué des **4 PREMIERS CARACTÈRES** de la propriété
`dealname` de la transaction HubSpot — exemple : « 0421 - Refonte du site X » → `0421`.
Le numéro est stocké en `text` pour préserver les zéros de tête (`DATABASE.md` §4.1).

Pourquoi une dérivation et pas une séquence : le numéro existe déjà dans la convention de
nommage HubSpot appliquée par l'association. Toute autre source créerait une deuxième
vérité et un risque de divergence permanent (cahier §5.1).

Deux échecs sont possibles, et aucun des deux n'est silencieux :

- **MET-14** — le nom de transaction ne commence pas par 4 chiffres : `invalid_deal_name`
  (400), message citant le nom fautif. Aucune étude n'est créée ni mise à jour, aucune
  écriture partielle. La carte HubSpot invite à corriger le nom de la transaction.
- **MET-15** — le numéro dérivé diffère du numéro déjà en base (transaction renommée) :
  `study_number_mismatch` (409). Le numéro en base **n'est jamais renuméroté
  automatiquement** — une renumérotation casserait les rattachements Drive (INT-03) et les
  références documentaires. L'écart est signalé et journalisé ; la correction relève d'une
  action d'administration `manage`.
"""

from __future__ import annotations

import re
from typing import Final

from app.core.errors import CODE_INVALID_DEAL_NAME, CODE_STUDY_NUMBER_MISMATCH, AppError

#: Longueur du numéro d'étude (cahier §5.1 : « numéro à 4 chiffres »).
LONGUEUR_NUMERO_ETUDE: Final[int] = 4

#: Forme canonique d'un numéro d'étude — miroir exact du `CHECK (numero ~ '^[0-9]{4}$')`
#: de `DATABASE.md` §4.1. `\A`/`\Z` plutôt que `^`/`$` : `$` accepterait un « 0421\n ».
MOTIF_NUMERO_ETUDE: Final[re.Pattern[str]] = re.compile(r"\A[0-9]{4}\Z")

#: Le nom de transaction est réinjecté dans un message d'erreur : on le borne pour ne pas
#: renvoyer une charge arbitraire au client ni polluer les journaux.
_LONGUEUR_MAX_NOM_CITE: Final[int] = 120


def _citer(dealname: object) -> str:
    """Représentation courte et sûre du nom de transaction pour un message d'erreur."""
    texte = "" if dealname is None else str(dealname)
    if len(texte) > _LONGUEUR_MAX_NOM_CITE:
        texte = texte[:_LONGUEUR_MAX_NOM_CITE] + "…"
    return texte


def _erreur_nom_transaction(dealname: object, raison: str) -> AppError:
    """Erreur MET-14 : explicite, citant le nom de transaction fautif."""
    nom_cite = _citer(dealname)
    return AppError(
        CODE_INVALID_DEAL_NAME,
        f"Le nom de la transaction HubSpot « {nom_cite} » ne permet pas de dériver le "
        f"numéro d'étude : {raison} Le numéro d'étude est constitué des "
        f"{LONGUEUR_NUMERO_ETUDE} premiers caractères du nom de la transaction, qui "
        f"doivent être {LONGUEUR_NUMERO_ETUDE} chiffres (exemple : « 0421 - Refonte du "
        "site X »). Corrigez le nom de la transaction dans HubSpot, puis réessayez.",
        400,
        details={
            "dealname": nom_cite,
            "raison": raison,
            "attendu": f"{LONGUEUR_NUMERO_ETUDE} chiffres en tête du nom de la transaction",
        },
    )


def est_numero_valide(numero: object) -> bool:
    """Vrai si `numero` est un numéro d'étude canonique (4 chiffres)."""
    return isinstance(numero, str) and bool(MOTIF_NUMERO_ETUDE.match(numero))


def extraire_numero_etude(dealname: str) -> str:
    """Dérive le numéro d'étude des 4 premiers caractères du `dealname` (MET-13).

    Seule normalisation appliquée : les **espaces de tête et de fin sont retirés**. Ils sont
    invisibles à l'écran, non sémantiques, et introduits par simple copier-coller dans
    HubSpot ; refuser « ␣0421 - … » ferait porter à l'utilisateur un défaut qu'il ne peut pas
    voir. Rien d'autre n'est normalisé : ni les caractères Unicode ressemblant à des
    chiffres, ni un séparateur manquant, ni la casse — le nom doit vraiment commencer par
    quatre chiffres ASCII.

    Lève `AppError("invalid_deal_name", 400)` (MET-14) si le nom est vide, trop court, ou si
    ses 4 premiers caractères ne sont pas 4 chiffres. **Jamais** de valeur de repli, jamais
    de création ni de mise à jour silencieuse.
    """
    if not isinstance(dealname, str):
        raise _erreur_nom_transaction(dealname, "le nom de la transaction est absent.")

    nom = dealname.strip()
    if not nom:
        raise _erreur_nom_transaction(dealname, "le nom de la transaction est vide.")

    if len(nom) < LONGUEUR_NUMERO_ETUDE:
        raise _erreur_nom_transaction(
            dealname,
            f"le nom est trop court ({len(nom)} caractère(s) pour "
            f"{LONGUEUR_NUMERO_ETUDE} attendus).",
        )

    candidat = nom[:LONGUEUR_NUMERO_ETUDE]
    if not est_numero_valide(candidat):
        raise _erreur_nom_transaction(
            dealname,
            f"ses {LONGUEUR_NUMERO_ETUDE} premiers caractères « {candidat} » ne sont pas "
            f"{LONGUEUR_NUMERO_ETUDE} chiffres.",
        )
    return candidat


def detecter_ecart_numero(*, numero_en_base: str, dealname: str) -> str | None:
    """Retourne le numéro dérivé s'il diffère de celui en base, sinon `None` (MET-15).

    Variante **non levante**, destinée à l'affichage : la carte HubSpot et l'admin peuvent
    signaler l'écart dans un bandeau sans transformer une consultation en erreur.
    Un `dealname` non conforme lève quand même `invalid_deal_name` (MET-14) : un nom
    illisible n'est pas un écart, c'est un défaut à corriger.
    """
    numero_derive = extraire_numero_etude(dealname)
    return None if numero_derive == numero_en_base else numero_derive


def verifier_numero_inchange(*, numero_en_base: str, dealname: str) -> str:
    """Vérifie que le `dealname` dérive toujours le numéro en base (MET-15).

    Retourne le numéro dérivé s'il concorde. Lève `AppError("study_number_mismatch", 409)`
    sinon : **aucune renumérotation automatique**, l'écart est signalé et la correction
    relève d'une action d'administration `manage`.
    """
    numero_derive = detecter_ecart_numero(numero_en_base=numero_en_base, dealname=dealname)
    if numero_derive is None:
        return numero_en_base

    raise AppError(
        CODE_STUDY_NUMBER_MISMATCH,
        f"Le nom de la transaction HubSpot « {_citer(dealname)} » désigne désormais "
        f"l'étude {numero_derive}, alors que l'étude enregistrée porte le numéro "
        f"{numero_en_base}. Le numéro n'est pas modifié automatiquement : une "
        "renumérotation casserait les dossiers Drive et les documents déjà rattachés. "
        "Corrigez le nom de la transaction dans HubSpot, ou faites traiter l'écart par un "
        "administrateur.",
        409,
        details={
            "numero_en_base": numero_en_base,
            "numero_derive": numero_derive,
            "dealname": _citer(dealname),
        },
    )
