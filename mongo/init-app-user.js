// Exécuté par l'image mongo une seule fois, à la création du volume de données.
// Crée l'utilisateur de l'application, limité à la base livraison_express (moindre
// privilège) : l'application n'utilise jamais le compte administrateur.
db.getSiblingDB("livraison_express").createUser({
  user: process.env.MONGO_APP_USER,
  pwd: process.env.MONGO_APP_PASSWORD,
  roles: [{ role: "readWrite", db: "livraison_express" }],
});
