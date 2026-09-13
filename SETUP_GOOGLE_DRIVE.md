# Paramétrage Google Drive — de la console Google au `.env` Dokploy

Tutoriel de mise en service de l'accès Drive d'ETIC Docs. Les décisions (compte de service, Drive
partagé, moindre privilège) sont justifiées dans `INTEGRATIONS.md` §3 ; on ne les rejoue pas ici,
on les applique. Trois variables sont à produire : `GOOGLE_SERVICE_ACCOUNT_JSON`,
`GOOGLE_SHARED_DRIVE_ID` et `GOOGLE_DRIVE_ROOT_FOLDER_ID`.

Compter ~20 minutes. Il faut être administrateur du Workspace `etic-insa.com` (ou au moins pouvoir
créer un Drive partagé) et avoir un compte Google Cloud.

---

## 1. Le projet Google Cloud

1. **Créer le projet** — [console.cloud.google.com](https://console.cloud.google.com) → sélecteur
   de projet → *Nouveau projet* → nom `ETIC Docs`. Aucune facturation n'est requise : l'API Drive
   est gratuite dans les quotas standard.

2. **Activer l'API Drive** — *APIs et services* → *Bibliothèque* → chercher
   « Google Drive API » → **Activer**. Aucune autre API n'est nécessaire ; ne rien activer d'autre.

   > **Les API déjà activées à la création du projet sont normales — les laisser.** Google en active
   > un jeu par défaut (BigQuery, Cloud Storage, Datastore, Cloud SQL, Logging, Monitoring…) pour
   > que la console fonctionne. Une API activée n'accorde **aucun droit** : c'est l'IAM qui borne,
   > et le compte de service créé à l'étape 3 n'a aucun rôle sur le projet. Les désactiver
   > n'apporte rien et peut casser la console — certaines sont des dépendances du projet lui-même,
   > et Google supprime les données associées à une API désactivée après 30 jours.

3. **Créer le compte de service** — *IAM et administration* → *Comptes de service* → *Créer un
   compte de service*.
   - Nom : `etic-docs-drive`.
   - **Étape 2 (« Accorder à ce compte de service l'accès au projet ») : passer sans rien
     sélectionner.** Les rôles IAM donnent des droits sur *Google Cloud*, pas sur le Drive. L'accès
     aux fichiers viendra uniquement de l'appartenance au Drive partagé (§2). Un rôle ici
     n'apporterait rien et élargirait la surface.
   - Étape 3 : passer également.
   - **Ne pas activer la délégation à l'échelle du domaine.** Elle donnerait au compte l'accès au
     « Mon Drive » de chaque membre d'ETIC — hors de proportion avec le besoin (INT-05).

4. **Créer la clé JSON** — cliquer sur le compte créé → onglet *Clés* → *Ajouter une clé* →
   *Créer une clé* → **JSON** → *Créer*. Google télécharge un fichier
   `etic-docs-<suffixe>.json` : **c'est le seul exemplaire de la clé privée**, Google ne la
   réaffichera jamais. Si elle est perdue, il faut en générer une nouvelle et supprimer l'ancienne.

5. **Noter l'adresse du compte de service**, de la forme
   `etic-docs-drive@etic-docs-xxxxx.iam.gserviceaccount.com`. Elle sert au §2.

---

## 2. Le Drive partagé

1. [drive.google.com](https://drive.google.com) → *Drives partagés* → créer (ou ouvrir) le Drive
   nommé **`ETIC Docs`**.

2. **Ajouter le compte de service comme membre** : clic droit sur le Drive → *Gérer les membres* →
   coller l'adresse `…iam.gserviceaccount.com` → rôle **Gestionnaire de contenu**.
   - *Gestionnaire de contenu* = créer des dossiers, téléverser, lire. C'est exactement le besoin.
   - *Gestionnaire* donnerait en plus le droit de modifier les membres du Drive : à éviter.
   - Décocher la notification par e-mail : un compte de service n'a pas de boîte mail.

3. **Relever l'identifiant du Drive** : l'ouvrir dans le navigateur, l'URL est
   `https://drive.google.com/drive/folders/0AB1cD…`. Le segment après `/folders/` est
   `GOOGLE_SHARED_DRIVE_ID` (il commence en général par `0A`).

4. **Créer le dossier de confinement provisoire.** À l'intérieur du Drive partagé, créer un
   seul dossier nommé **`ETIC Docs`**, l'ouvrir, et relever son identifiant dans l'URL
   (`/drive/folders/<id>`) : c'est `GOOGLE_DRIVE_ROOT_FOLDER_ID`.
   - Le temps de la mise en service, **tout** ce que l'application crée y reste : la racine du
     Drive partagé n'est pas touchée. Vider la variable remettra plus tard `Etudes/` et
     `Templates/` directement à la racine (INT-03) — les documents déjà déposés gardent leur
     identifiant Drive, il suffira de les déplacer à la main.
   - Le dossier doit être **dans le Drive partagé**, pas dans un « Mon Drive ». Ailleurs, la
     recherche du client — bornée au Drive partagé — ne le retrouverait jamais et recréerait
     `Etudes/` à chaque démarrage.

5. **Ne rien créer d'autre à l'intérieur.** Les dossiers `Etudes/` et `Templates/` sont créés
   automatiquement par le client au premier usage (INT-03). Les templates, eux, se déposent à la
   main dans `Templates/` une fois le dossier apparu.

---

## 3. Du fichier téléchargé à une ligne de `.env`

Google fournit un fichier, Dokploy n'accepte que du texte : il faut **aplatir le JSON sur une seule
ligne** et coller ce texte comme valeur. Le backend le relit avec `json.loads`
(`backend/app/integrations/drive.py`, `_identifiants_service_account`) — il attend donc du **JSON
brut**, ni base64, ni guillemets ajoutés.

Aplatir le fichier :

```bash
# avec jq
jq -c . ~/Téléchargements/etic-docs-xxxxx.json

# ou sans jq
python3 -c "import json,sys;print(json.dumps(json.load(open(sys.argv[1])),separators=(',',':')))" \
  ~/Téléchargements/etic-docs-xxxxx.json
```

> **Le piège à connaître.** Le champ `private_key` contient des séquences `\n` : ce sont deux
> caractères — une barre oblique inverse suivie d'un `n` — *à l'intérieur* de la chaîne JSON, pas
> des retours à la ligne. `jq -c` et `json.dumps` les préservent tels quels ; c'est ce qu'il faut.
> Ne jamais « corriger » ces `\n` en vrais sauts de ligne, et ne jamais recopier la clé à la main
> depuis un éditeur qui l'aurait remise en forme : la clé devient alors illisible et Drive répond
> par une erreur d'authentification déroutante.

---

## 4. Dans Dokploy

Dokploy → projet ETIC Docs → service **`api`** → onglet *Environment*. Ajouter les trois lignes :

```
GOOGLE_SERVICE_ACCOUNT_JSON={"type":"service_account","project_id":"etic-docs-xxxxx",…}
GOOGLE_SHARED_DRIVE_ID=0AB1cD…
GOOGLE_DRIVE_ROOT_FOLDER_ID=1xY7z…
```

Trois règles, dans cet ordre d'importance :

- **Une seule ligne** pour le JSON. Si l'éditeur affiche la valeur sur plusieurs lignes, c'est
  qu'un retour à la ligne s'est glissé dedans : le fichier `.env` est alors coupé en deux et tout
  ce qui suit est perdu.
- **Pas de guillemets** autour du JSON, et **pas d'espace** autour du `=`. La valeur est prise
  littéralement ; le JSON ne contient ni `#` ni saut de ligne, il n'a donc pas besoin d'être
  protégé. (Si Dokploy refusait la ligne, l'entourer d'apostrophes simples `'…'` — jamais de
  guillemets doubles, il y en a déjà dans le JSON.)
- **Redéployer** après enregistrement : les variables ne sont injectées qu'au démarrage du
  conteneur (`docker-compose.yml`, `env_file: .env`).

Puis **supprimer le fichier JSON téléchargé** du poste, ou le ranger dans le gestionnaire de mots
de passe d'ETIC. Il ne doit jamais être commité (NFR-02).

### Variante : monter un fichier plutôt que coller le JSON

`GOOGLE_SERVICE_ACCOUNT_JSON` accepte aussi **un chemin de fichier**. Si l'on préfère éviter le
JSON en variable : Dokploy → service `api` → *Advanced* → *Volumes / File Mounts* → créer un
fichier monté, par exemple `/app/secrets/google-sa.json`, y coller le contenu du fichier
**non aplati**, puis poser `GOOGLE_SERVICE_ACCOUNT_JSON=/app/secrets/google-sa.json`. Même niveau
de secret, mais lisible dans l'interface Dokploy ; la ligne unique reste l'option par défaut.

---

## 5. Vérifier

Sur le VPS, une fois le service redéployé.

**1. La clé est bien arrivée entière :**

```bash
docker compose exec api python -c "import os,json; d=json.loads(os.environ['GOOGLE_SERVICE_ACCOUNT_JSON']); print(d['client_email']); print(d['private_key'].splitlines()[0])"
```

Doit afficher l'adresse `…iam.gserviceaccount.com` puis `-----BEGIN PRIVATE KEY-----`. Une erreur
`JSONDecodeError` = la ligne a été tronquée ou mal citée ; une première ligne autre que
`-----BEGIN PRIVATE KEY-----` = les `\n` ont été abîmés (§3).

**2. Drive répond et le compte a bien les droits :**

```bash
docker compose exec api python -c "import asyncio; from app.integrations.drive import DriveClient; print(asyncio.run(DriveClient().dossier_templates()))"
```

Doit afficher un identifiant de dossier, et le dossier `Templates` apparaît **dans
`ETIC Docs`** — pas à la racine du Drive partagé. S'il apparaît à la racine, c'est que
`GOOGLE_DRIVE_ROOT_FOLDER_ID` n'a pas été injectée (redéploiement oublié). Une `IntegrationError`
en `http_404` signifie presque toujours que le compte de service n'est pas membre du Drive partagé
(§2.2), que `GOOGLE_SHARED_DRIVE_ID` est celui d'un dossier ordinaire et non du Drive partagé
lui-même, ou que `GOOGLE_DRIVE_ROOT_FOLDER_ID` désigne un dossier inexistant.

---

## Récapitulatif

| Variable | Où la trouver | Secret |
|---|---|---|
| `GOOGLE_SERVICE_ACCOUNT_JSON` | Fichier JSON téléchargé (§1.4), aplati sur une ligne (§3) | **Oui** — clé privée |
| `GOOGLE_SHARED_DRIVE_ID` | URL du Drive partagé, segment après `/folders/` (§2.3) | Non |
| `GOOGLE_DRIVE_ROOT_FOLDER_ID` | URL du dossier `ETIC Docs`, segment après `/folders/` (§2.4) | Non |
