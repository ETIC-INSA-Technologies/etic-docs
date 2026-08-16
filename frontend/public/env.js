// Valeurs par défaut de développement — REMPLACÉ à l'exécution par
// `docker-entrypoint.sh` dans l'image nginx. Ne pas y mettre de secret :
// ce fichier est servi tel quel au navigateur.
window.__ENV__ = {
  API_BASE_URL: "",
  APP_ENV: "dev",
};
