#!/usr/bin/env node
/**
 * `npm run gen:api` — dérive les types TypeScript du contrat OpenAPI réel.
 *
 * Chaîne : `backend/scripts/export_openapi.py` (écrit le document OpenAPI sur
 * la sortie standard en interrogeant `create_app().openapi()` SANS démarrer de
 * serveur) → `openapi-typescript` → `src/types/openapi.gen.ts`, qui est
 * COMMITÉ. La CI régénère puis exige `git diff --exit-code`, et le build du
 * front (`tsc -b`) compile contre ce fichier : un champ Pydantic renommé devient
 * une erreur de compilation, pas un `undefined` au runtime (ARCHITECTURE.md §8,
 * §11).
 *
 * Ce script échoue bruyamment plutôt que de produire un fichier approximatif :
 * un contrat d'API silencieusement périmé est pire que pas de contrat du tout.
 */
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const racineFront = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const racineDepot = resolve(racineFront, "..");
const scriptExport = join(racineDepot, "backend", "scripts", "export_openapi.py");
const sortie = join(racineFront, "src", "types", "openapi.gen.ts");
const tampon = join(racineFront, "node_modules", ".tmp", "openapi.json");

function echouer(message) {
  console.error(`\n[gen:api] ${message}\n`);
  process.exit(1);
}

if (!existsSync(scriptExport)) {
  echouer(
    `Introuvable : ${scriptExport}\n` +
      `Ce script est fourni par le backend (ARCHITECTURE.md §8). Sans lui, il n'y a\n` +
      `pas de contrat d'API à dériver — et il n'est PAS question de retomber sur des\n` +
      `types écrits à la main : ils cesseraient d'être vérifiés au premier renommage.`,
  );
}

/**
 * Interpréteur Python porteur du backend, par ordre de priorité :
 *
 *   1. `PYTHON` — surcharge explicite (`uv run python`, interpréteur système…) ;
 *   2. `VIRTUAL_ENV` — venv actif : c'est là que `pip install -e ../backend` a
 *      posé FastAPI, et `python3` nu ne le verrait pas ;
 *   3. `python3` — cas de la CI, où `pip install -e ./backend` (sans l'extra
 *      `dev` : l'export n'importe que `app.main`) installe dans l'interpréteur
 *      de `actions/setup-python`.
 *
 * Le front ne présume donc pas de la façon dont le backend est installé, et la
 * commande reste identique en local et en CI.
 */
function trouverInterpreteur() {
  if (process.env.PYTHON) return process.env.PYTHON;
  const venv = process.env.VIRTUAL_ENV;
  if (venv) {
    for (const candidat of [join(venv, "bin", "python"), join(venv, "Scripts", "python.exe")]) {
      if (existsSync(candidat)) return candidat;
    }
  }
  return "python3";
}

const interpreteur = trouverInterpreteur();
const openapi = spawnSync(interpreteur, [scriptExport], {
  cwd: join(racineDepot, "backend"),
  encoding: "utf8",
  maxBuffer: 64 * 1024 * 1024,
  // `APP_ENV=prod` désactive /docs et /openapi.json côté backend : on force un
  // environnement de développement pour exporter l'API TELLE QUE LE FRONT LA
  // CONSOMME, quelle que soit la variable présente dans le shell appelant.
  env: { ...process.env, APP_ENV: process.env.APP_ENV_OPENAPI ?? "dev" },
});

if (openapi.error) {
  echouer(
    `Impossible d'exécuter « ${interpreteur} » : ${openapi.error.message}\n` +
      `Installez le backend (« pip install -e ../backend[dev] ») ou désignez son\n` +
      `interpréteur : « PYTHON=/chemin/vers/python npm run gen:api ».`,
  );
}
if (openapi.status !== 0) {
  echouer(`« ${interpreteur} ${scriptExport} » a échoué (code ${openapi.status}) :\n${openapi.stderr}`);
}

let document;
try {
  document = JSON.parse(openapi.stdout);
} catch (cause) {
  echouer(
    `La sortie de ${scriptExport} n'est pas du JSON valide : ${cause.message}\n` +
      `Le script doit écrire le document OpenAPI SEUL sur stdout (logs sur stderr).`,
  );
}
if (!document?.paths) echouer("Le document OpenAPI reçu ne contient aucune route (clé `paths`).");

mkdirSync(dirname(tampon), { recursive: true });
writeFileSync(tampon, JSON.stringify(document));

const generation = spawnSync(
  "npx",
  ["--no-install", "openapi-typescript", tampon, "--output", sortie],
  { cwd: racineFront, encoding: "utf8", stdio: "inherit" },
);
if (generation.status !== 0) echouer("openapi-typescript a échoué.");

console.log(`[gen:api] ${sortie} régénéré depuis ${scriptExport} (via ${interpreteur}).`);
console.log(
  "[gen:api] Le fichier est COMMITÉ : si `git diff` le montre modifié, c'est que le\n" +
    "[gen:api] contrat a bougé — relire l'écart, adapter src/types/api.ts et les pages,\n" +
    "[gen:api] puis committer la régénération avec le changement de contrat.",
);
