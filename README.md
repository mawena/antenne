# Antenne

Partage la connexion internet du PC par un **point d'accès Wi-Fi, sans couper le Wi-Fi du PC**.

Le partage de connexion d'Ubuntu (NetworkManager) déconnecte le PC de son réseau Wi-Fi pour émettre
le sien. Sur beaucoup de cartes (Intel AX2xx par exemple), il échoue même dès que le PC est connecté.
Antenne émet le point d'accès par `hostapd` sur une interface virtuelle de la même carte : le PC
reste connecté (Wi-Fi d'entreprise, partage d'un téléphone, câble…) et les appareils qui
rejoignent le partage passent par cette connexion.

- Plusieurs **partages** enregistrés : nom du réseau, mot de passe, sécurité (WPA2, WPA2/WPA3,
  WPA3, ouvert), réseau masqué, bande et canal, nombre maximum d'appareils, isolation des
  appareils, adresses, serveurs DNS, lancement au démarrage, arrêt automatique sans appareil.
- **Bouton « Partage » dans le panneau rapide de GNOME** : allumer/éteindre, choisir le
  partage, mot de passe (copie en un clic) et **QR code** à viser avec un téléphone, appareils
  connectés (et exclusion), accès aux réglages.
- **Fenêtre de réglages** pour créer, modifier et supprimer les partages.
- Commande **`antenne`** pour tout faire depuis un terminal.
- Aucun mot de passe à taper pour l'utilisateur de la session (polkit) ; tout est nettoyé à
  l'arrêt (interface, règles du pare-feu), même après un plantage.

## Installation

Antenne est publiée dans le dépôt APT signé unique de mawena, [apt.mawena.cloud](https://apt.mawena.cloud/).

### En une ligne

```bash
curl -fsSL https://apt.mawena.cloud/installer.sh | sudo sh -s -- antenne
```

Le script ([à lire](https://apt.mawena.cloud/installer.sh)) ajoute la clé et le dépôt, puis
installe Antenne : exactement les trois étapes ci-dessous.

### Pas à pas

```bash
# 1. La clé qui signe le dépôt
sudo curl -fsSL -o /usr/share/keyrings/mawena-depot.gpg https://apt.mawena.cloud/mawena-depot.gpg
# 2. Le dépôt
sudo curl -fsSL -o /etc/apt/sources.list.d/mawena-depot.sources https://apt.mawena.cloud/mawena-depot.sources
# 3. Antenne
sudo apt update && sudo apt install mawena-depot antenne
```

Empreinte de la clé du dépôt : `60A2 0BB2 21C9 1DAD F39D D55B 456B 0129 30FA 901D` (« mawena APT »).

### Mettre à jour

```bash
sudo apt update && sudo apt upgrade
```

### En dernier recours : le `.deb`

Chaque [release GitHub](https://github.com/mawena/antenne/releases) joint `antenne_<version>_all.deb` et
`SHA256SUMS` :

```bash
sha256sum -c SHA256SUMS && sudo apt install ./antenne_<version>_all.deb
```

### Activer le bouton du panneau

GNOME Shell ne voit une extension nouvellement installée qu'après son redémarrage : fermez la
session et rouvrez-la (sous X11, `Alt+F2` puis `r` suffit). Ensuite :

```bash
gnome-extensions enable antenne@mawena.github.io
```

ou activez « Antenne » dans l'application **Extensions**.

## Utilisation

### Depuis le panneau rapide

Le bouton **Partage** allume le dernier partage utilisé (ou ouvre les réglages s'il n'y en a
pas). La flèche ouvre le menu : choix du partage, mot de passe (cliquer le copie), **Afficher le
QR code**, appareils connectés (le bouton ⊘ exclut un appareil jusqu'à l'arrêt du partage),
**Réglages des partages…**. Une icône apparaît dans la barre du haut tant qu'un partage émet.

### Depuis un terminal

```bash
antenne creer "MawenaLand"            # mot de passe tiré au hasard et affiché
antenne mot-de-passe mawenaland       # en choisir un (saisie cachée)
antenne modifier mawenaland isolation=oui arret_auto=30
antenne demarrer mawenaland           # arrête l'autre partage s'il y en a un
antenne qr                            # QR code dans le terminal
antenne appareils
antenne arreter
antenne liste
antenne canaux                        # canaux sur lesquels la carte peut émettre
antenne verifier
```

Les commandes qui demandent root passent d'elles-mêmes par `pkexec`. Tous les détails :
`man antenne`.

## Réglages d'un partage

| Réglage | Valeurs | Par défaut |
|---|---|---|
| `nom` | nom du réseau (32 octets au plus) | — |
| `securite` | `wpa2`, `wpa2-wpa3`, `wpa3`, `ouvert` | `wpa2` |
| `masque` | `oui` / `non` | `non` |
| `bande` | `auto`, `2.4`, `5` | `auto` |
| `canal` | numéro ou `auto` | `auto` |
| `max_appareils` | 0 (pas de limite) à 2007 | 0 |
| `isolation` | `oui` / `non` (les appareils ne se voient pas) | `non` |
| `adresse` | adresse du PC sur le partage, avec masque | `10.77.0.1/24` |
| `dns` | jusqu'à 3 adresses, ou `auto` | `auto` (1.1.1.1 puis ceux du PC) |
| `arret_auto` | minutes sans appareil avant l'arrêt (0 : jamais) | 0 |

**Canal automatique** : le canal de la connexion Wi-Fi du PC si la carte a le droit d'y émettre
(meilleur débit), sinon le canal 1, 6 ou 11 le moins chargé en 2,4 GHz. Beaucoup de canaux 5 GHz
sont « en réception seule » pour les cartes Intel : `antenne canaux` montre ceux qui sont permis.

**Connexion sur un canal radar** : une carte qui n'a qu'un canal (Intel AX211…) doit émettre sur le
canal de la connexion du PC. Si ce canal est interdit en émission, ou hors de la bande ou du canal
du partage, Antenne passe la connexion sur un point d'accès du même réseau où la carte peut émettre
(souvent le 2,4 GHz de la même borne) le temps du partage, puis la rend à l'arrêt. Le Wi-Fi du PC
se coupe quelques secondes à chaque passage.

## Configuration requise

- Ubuntu 24.04 (GNOME 46) ou 26.04 (GNOME 50), ou équivalent, NetworkManager, systemd.
- Une carte Wi-Fi qui accepte **station et point d'accès en même temps** (`antenne canaux` le dit ;
  c'est le cas des Intel AX200/AX201/AX210/AX211). Les autres cartes ne sont pas encore prises en
  charge.
- L'extension est testée sur GNOME 46 et 50 ; elle se déclare compatible de 46 à 50.

## Fonctionnement

| Élément | Rôle |
|---|---|
| `antenne@<partage>.service` | lance `antenne lancer <partage>` : crée `antenne0`, lance hostapd et dnsmasq (DHCP seul), ajoute le NAT, surveille, nettoie |
| `/etc/antenne/partages/*.conf` | réglages des partages, sans secret (lisibles par l'extension) |
| `/etc/antenne/secrets/` | mots de passe (root seulement) |
| `/run/antenne/etat.json` | partage actif et appareils connectés (suivi par l'extension) |
| `/usr/lib/NetworkManager/conf.d/90-antenne.conf` | NetworkManager ignore `antenne0` |
| `/usr/share/polkit-1/actions/io.github.mawena.antenne.policy` | la session active gère les partages sans mot de passe |

Les règles iptables (NAT, `FORWARD` et `INPUT` en tête de chaîne, avant Docker, Tailscale ou ufw)
portent le commentaire `antenne` et sont toutes retirées à l'arrêt. dnsmasq ne fait pas DNS (le port
53 est souvent déjà pris, par BIND ou systemd-resolved) : les appareils reçoivent des serveurs DNS
joignables directement.

Journal d'un partage : `journalctl -u antenne@<partage>`.

## Structure du dépôt

```
bin/antenne                 lanceur de la commande
antenne/                    moteur Python (partages, carte, hostapd, réseau, lanceur, commande)
extension/antenne@mawena.github.io/   extension GNOME Shell (panneau rapide, préférences)
data/                      unité systemd, polkit, configuration NetworkManager
debian/                    paquet .deb
man/antenne.1               page de manuel
tests/                     tests unitaires (make test)
docs/conception.md         conception
```

## Développement

```bash
make test     # tests unitaires
make deb      # dist/antenne_<version>_all.deb, SHA256SUMS, lintian
```

## Licence

MIT, voir [LICENSE](LICENSE).
