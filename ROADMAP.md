# Feuille de route de Relais

Conception : [docs/conception.md](docs/conception.md).

## Phase 1 — Moteur (commande `relais` et service)

- [ ] Partages : lecture, écriture, validation stricte, mot de passe à part (600)
- [ ] Matériel : cartes Wi-Fi, combinaisons station + point d'accès, canaux permis, choix du canal
- [ ] Configuration hostapd, chaîne du QR code Wi-Fi
- [ ] Réseau : interface `relais0`, NAT et pare-feu marqués, DNS automatiques, conflit d'adresses
- [ ] Lanceur : hostapd + dnsmasq surveillés, `etat.json`, arrêt automatique, nettoyage, sd_notify
- [ ] Commandes : liste, creer, modifier, mot-de-passe, enregistrer, supprimer, demarrer, arreter,
      etat, appareils, exclure, demarrage, qr, canaux, verifier
- [ ] Unité `relais@.service`, polkit, tmpfiles, configuration NetworkManager
- [ ] Tests unitaires

## Phase 2 — Bouton du panneau rapide

- [ ] Interrupteur (dernier partage utilisé), sous-titre (partage actif, nombre d'appareils)
- [ ] Menu : choix du partage, mot de passe (copie), QR code, appareils et exclusion, réglages
- [ ] Suivi de `/run/relais/etat.json`, erreurs en notification

## Phase 3 — Fenêtre de préférences

- [ ] Liste des partages (actif, lancement au démarrage), ajout, suppression
- [ ] Page d'un partage : tous les réglages, canaux permis par la carte, enregistrement

## Phase 4 — Paquet et release 0.1.0

- [ ] Paquet `.deb` (dépendances, polkit, systemd, extension, page de manuel), lintian propre
- [ ] README, CHANGELOG
- [ ] Installation sur lp-work, reprise de MawenaLand, retrait de l'ancien service `mawenaland`
- [ ] Essai réel : appareil connecté, internet, QR code, exclusion, arrêt automatique
- [ ] Release 0.1.0 : tag, release GitHub, dépôt APT commun

## Plus tard

- Repli pour les cartes sans mode simultané (prendre la carte quand le PC n'est pas en Wi-Fi)
- Liste de blocage permanente, IPv6
