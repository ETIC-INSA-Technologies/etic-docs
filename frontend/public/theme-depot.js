// Page de dépôt du phasage (/phasage/depot) : toujours en clair, comme la fenêtre HubSpot qui
// l'affiche (app/RacineDepot.tsx). Chargé juste après theme-boot.js, avant la première image :
// le thème sombre qu'il a pu peindre (compte ou système) est retiré avant que la page ne
// s'affiche, au lieu de basculer une fois React monté. Fichier externe : la CSP
// (`script-src 'self'`) refuse un script en ligne.
;(function () {
  if (window.location.pathname.indexOf("/phasage/depot") === 0) {
    document.documentElement.classList.remove("dark")
  }
})()
