# Antenne — conception

## Intention

Partager la connexion internet du PC (Wi-Fi, câble, partage d'un téléphone…) en créant un point
d'accès Wi-Fi, **sans perdre le Wi-Fi auquel le PC est connecté**. Ubuntu sait faire un point
d'accès, mais par NetworkManager, qui coupe le Wi-Fi en cours : sur une carte Intel (AX211),
wpa_supplicant force toute interface en mode station et la carte n'accepte qu'une station
(EBUSY). Antenne émet par `hostapd` sur une interface virtuelle, en parallèle de la station.

On crée des **partages** (nom du réseau, mot de passe, réglages), on en allume un depuis le
panneau rapide de GNOME, on voit les appareils connectés, on montre un QR code.

## Objectifs

- Plusieurs partages enregistrés ; un seul actif à la fois (la carte n'émet qu'un réseau).
- Réglages : nom du réseau, mot de passe, réseau masqué, sécurité (WPA2, WPA2/WPA3, WPA3,
  ouvert), bande et canal (automatique par défaut), nombre maximum d'appareils, isolation des
  appareils, adresse du PC et plage DHCP, serveurs DNS, lancement au démarrage, arrêt
  automatique après X minutes sans appareil.
- Bouton du panneau rapide : allumer/éteindre, choisir le partage, mot de passe et QR code,
  appareils connectés (et les exclure), accès aux réglages.
- Fenêtre de préférences : liste des partages, création, modification, suppression.
- Aucun mot de passe à taper pour l'utilisateur de la session (polkit).
- Paquet `.deb` dans le dépôt APT commun apt.mawena.cloud.

## Non-objectifs (0.1.0)

- Intégration dans les Paramètres d'Ubuntu (gnome-control-center n'accepte pas de panneau).
- Cartes sans mode simultané station + point d'accès : message clair, pas de repli.
- IPv6 pour les appareils, filtrage par adresse MAC permanent, partage en Bluetooth ou USB.
- Publication sur extensions.gnome.org (l'extension a besoin du service système).

## Anti-objectifs

- Couper ou dégrader la connexion du PC pour allumer le partage.
- Laisser des règles de pare-feu ou une interface derrière soi après l'arrêt ou un plantage.
- Ouvrir une porte root : la commande lancée par polkit valide tout ce qu'elle reçoit.

## Approches envisagées

1. **NetworkManager (profil `mode ap`)** : écarté, c'est justement ce qui échoue (station unique).
2. **Service D-Bus système en Python** : propre mais lourd (interface D-Bus, activation, droits).
3. **Commande `antenne` + service systemd `antenne@<partage>` + polkit (retenu)** : la commande fait
   tout ; root par `pkexec` sans mot de passe pour la session active ; le service lance et
   surveille hostapd et dnsmasq. Même modèle que Gagarine, peu de code, testable.

Choix de Charles : un outil général (pas seulement MawenaLand), avec bouton dans le panneau et
fenêtre de préférences. Le reste (langage, structure) est mon choix.

## Fonctionnement

- **Partages** : `/etc/antenne/partages/<id>.conf` (INI, lisible par tous, sans secret) et
  `/etc/antenne/secrets/<id>` (mot de passe, 600). L'extension lit la liste sans droits ; le mot de
  passe, les écritures et le démarrage passent par `pkexec antenne …`.
- **Service** `antenne@<id>.service` (Type=notify) lance `antenne lancer <id>` :
  1. carte Wi-Fi détectée (phy capable de point d'accès + station simultanés) ;
  2. canal : celui de la station s'il permet d'émettre, sinon le canal 1/6/11 le moins chargé
     (canaux « No IR », désactivés ou radar exclus) ; canal imposé vérifié ; carte à un seul
     canal dont la station est sur un canal inutilisable : `connexion.deplacer` attache le profil
     NetworkManager (`connection modify --temporary … 802-11-wireless.bssid`) à un point d'accès
     du même SSID sur un canal permis, mémo dans `/run/antenne/station.json`, défait par
     `nettoyer()` une fois `antenne0` supprimée ;
  3. interface `antenne0` (`iw … type __ap`), adresse MAC locale dérivée, ignorée par
     NetworkManager (`/usr/lib/NetworkManager/conf.d/90-antenne.conf`) ;
  4. `hostapd` (contrôle dans `/run/antenne/hostapd`) puis `dnsmasq` en DHCP seul (`--port=0` : le
     port 53 peut être pris, par BIND par exemple) ; DNS donnés aux appareils : 1.1.1.1 puis ceux
     de la connexion du PC (réglable) ;
  5. NAT et pare-feu par iptables, règles marquées `antenne` (POSTROUTING, FORWARD en tête pour
     passer avant Docker et Tailscale, INPUT pour le DHCP) ;
  6. `/run/antenne/etat.json` (sans secret) réécrit quand les appareils changent ; l'extension le
     surveille ;
  7. arrêt automatique si aucun appareil pendant X minutes ; nettoyage complet à l'arrêt, et au
     démarrage (restes d'un plantage).
- **Un seul partage actif** : `antenne demarrer` arrête les autres ; `antenne demarrage <id> oui`
  désactive le lancement au démarrage des autres.
- **Polkit** : action `io.github.mawena.antenne.administrer`, `allow_active=yes`, pour
  `/usr/bin/antenne` ; `antenne lancer` refuse d'être appelé par pkexec.
- **Extension** `antenne@mawena.github.io` (GNOME 46 à 50, modules ES) : `QuickMenuToggle` + préférences
  libadwaita (pages par partage). Les secrets passent par l'entrée standard, jamais par la ligne
  de commande.

## Laissé au constructeur

Mise en page exacte du menu et des préférences, textes, icônes, gestion fine des erreurs.
