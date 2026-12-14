# Feuille de route d’Antenne

Conception : [docs/conception.md](docs/conception.md).

## Phase 1 — Moteur (commande `antenne` et service)

- [x] Partages : lecture, écriture, validation stricte, mot de passe à part (600)
- [x] Matériel : cartes Wi-Fi, combinaisons station + point d'accès, canaux permis, choix du canal
- [x] Configuration hostapd, chaîne du QR code Wi-Fi
- [x] Réseau : interface `antenne0`, NAT et pare-feu marqués, DNS automatiques, conflit d'adresses
- [x] Lanceur : hostapd + dnsmasq surveillés, `etat.json`, arrêt automatique, nettoyage, sd_notify
- [x] Commandes : liste, creer, modifier, mot-de-passe, enregistrer, supprimer, demarrer, arreter,
      etat, appareils, exclure, demarrage, qr, canaux, verifier
- [x] Unité `antenne@.service`, polkit, tmpfiles, configuration NetworkManager
- [x] Tests unitaires

## Phase 2 — Bouton du panneau rapide

- [x] Interrupteur (dernier partage utilisé), sous-titre (partage actif, nombre d'appareils)
- [x] Menu : choix du partage, mot de passe (copie), QR code, appareils et exclusion, réglages
- [x] Suivi de `/run/antenne/etat.json`, erreurs en notification

## Phase 3 — Fenêtre de préférences

- [x] Liste des partages (actif, lancement au démarrage), ajout, suppression
- [x] Page d'un partage : tous les réglages, canaux permis par la carte, enregistrement

## Phase 4 — Paquet et release 0.1.0

- [x] Paquet `.deb` (dépendances, polkit, systemd, extension, page de manuel), lintian propre
- [x] README, CHANGELOG
- [x] Installation sur lp-work, reprise de MawenaLand, retrait de l'ancien service `mawenaland`
- [x] Essai réel : appareil connecté, internet, QR code, exclusion, règles du pare-feu sans doublon
- [ ] Essai réel de l'arrêt automatique (à faire quand aucun appareil ne dépend du partage)
- [ ] Essai du bouton « Réglages des partages… » dans la vraie session GNOME
- [x] Release 0.1.0 : tag, release GitHub, dépôt APT commun

## Correctif 0.1.1 — Ubuntu 26.04

- [x] Extension déclarée compatible avec GNOME 49 et 50 (sous GNOME 50.1, elle était « périmée » et le
  bouton « Partage » avait disparu)
- [x] Release 0.1.1 : tag, release GitHub, dépôt APT commun

## 0.2.0 — Connexion du PC sur un canal radar

- [x] Carte à un seul canal, connexion sur un canal interdit en émission (ZAGO-TECH canal 136,
  14/12) ou hors de la bande du partage : passage sur un point d'accès du même réseau sur un
  canal permis le temps du partage (profil NetworkManager changé en mémoire seulement)
- [x] Retour au point d'accès d'origine à l'arrêt (y compris après un plantage)
- [x] Message qui dit quoi faire quand aucun point d'accès ne convient
- [x] Essai réel sur lp-work : 5680 → 2462 MHz au démarrage, retour à 5680 MHz à l'arrêt

## Plus tard

- Repli pour les cartes sans mode simultané (prendre la carte quand le PC n'est pas en Wi-Fi)
- Liste de blocage permanente, IPv6
