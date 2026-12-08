// Exécuté par l'image mongo une seule fois, à la création du volume de données.
// Crée l'utilisateur de l'application, limité à la base livraison_express (moindre
// privilège) : l'application n'utilise jamais le compte administrateur.
db.getSiblingDB("livraison_express").createUser({
  user: process.env.MONGO_APP_USER,
  pwd: process.env.MONGO_APP_PASSWORD,
  roles: [{ role: "readWrite", db: "livraison_express" }],
});

// Compte de supervision (mongodb-exporter, docker-compose.monitoring.yml) : lecture des
// statistiques du serveur uniquement (clusterMonitor), aucun accès aux commandes.
// Créé seulement si MONGO_MONITOR_PASSWORD est défini dans .env.prod.
if (process.env.MONGO_MONITOR_PASSWORD) {
  db.getSiblingDB("admin").createUser({
    user: process.env.MONGO_MONITOR_USER || "monitoring",
    pwd: process.env.MONGO_MONITOR_PASSWORD,
    roles: [
      { role: "clusterMonitor", db: "admin" },
      { role: "read", db: "local" },
    ],
  });
}
