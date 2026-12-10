# Journal des modifications

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versions [SemVer](https://semver.org/lang/fr/).

## [0.1.1] - 2026-12-10

### Corrigé
- Extension GNOME : déclarée compatible avec GNOME 49 et 50. Sous Ubuntu 26.04 (GNOME 50), GNOME
  la jugeait périmée et n'affichait plus le bouton « Partage » du panneau rapide.

## [0.1.0] - 2026-11-25

### Ajouté
- Partages enregistrés : nom du réseau, mot de passe, sécurité (WPA2, WPA2/WPA3, WPA3, ouvert),
  réseau masqué, bande et canal (automatique par défaut), nombre maximum d'appareils, isolation
  des appareils, adresse du PC et plage DHCP, serveurs DNS, lancement au démarrage, arrêt
  automatique sans appareil.
- Point d'accès émis par hostapd sur une interface virtuelle, en même temps que le Wi-Fi du PC ;
  DHCP par dnsmasq ; NAT et pare-feu marqués et nettoyés à l'arrêt (et après un plantage).
- Choix automatique du canal : celui de la connexion du PC s'il permet d'émettre, sinon le canal
  1, 6 ou 11 le moins chargé.
- Commande `antenne` (créer, modifier, démarrer, arrêter, état, appareils, exclure, QR code,
  canaux, vérifier) et service `antenne@<partage>`.
- Extension GNOME : bouton « Partage » du panneau rapide (partage, mot de passe, QR code,
  appareils, exclusion) et fenêtre de réglages des partages.
- polkit : la session active gère les partages sans mot de passe.
- Paquet `.deb`.
