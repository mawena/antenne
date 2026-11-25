"""Réseau du partage : interface virtuelle, plage DHCP, DNS, NAT et pare-feu.

Les règles iptables portent le commentaire « antenne » : le nettoyage retire toutes celles-là, même
après un plantage, sans toucher aux autres (Docker, Tailscale, ufw…).
"""

from __future__ import annotations

import ipaddress
import json
import subprocess

INTERFACE = "antenne0"
COMMENTAIRE = "antenne"
DNS_PUBLIC = "1.1.1.1"
RESEAUX_EXCLUS_DNS = [ipaddress.ip_network(n) for n in ("127.0.0.0/8", "169.254.0.0/16",
                                                         "100.64.0.0/10")]


class ErreurReseau(RuntimeError):
    """Problème réseau (message en français, montré tel quel)."""


def _lancer(*args: str, verifier: bool = True) -> subprocess.CompletedProcess:
    try:
        resultat = subprocess.run(list(args), capture_output=True, text=True)
    except FileNotFoundError:
        raise ErreurReseau(f"commande absente : {args[0]}") from None
    if verifier and resultat.returncode != 0:
        raise ErreurReseau(f"{' '.join(args)} : {resultat.stderr.strip() or resultat.returncode}")
    return resultat


def mac_derivee(mac: str) -> str:
    """Adresse MAC du point d'accès : celle de la carte, marquée « locale » et différente."""
    octets = [int(x, 16) for x in mac.split(":")]
    octets[0] = (octets[0] | 0x02) & 0xFE
    octets[5] ^= 0x01
    return ":".join(f"{o:02x}" for o in octets)


def plage_dhcp(adresse: str) -> tuple[str, str, str]:
    """(début, fin, masque) : la plus grande plage continue du réseau qui évite l'adresse du PC,
    en laissant libres les 9 premières adresses quand le réseau est assez grand."""
    itf = ipaddress.ip_interface(adresse)
    net, ip = itf.network, int(itf.ip)
    premier, dernier = int(net.network_address) + 1, int(net.broadcast_address) - 1
    if dernier - premier > 30:
        premier += 9
    morceaux = [(premier, min(dernier, ip - 1)), (max(premier, ip + 1), dernier)]
    debut, fin = max(morceaux, key=lambda m: m[1] - m[0])
    if fin < debut:
        raise ErreurReseau(f"réseau {net} trop petit pour distribuer des adresses")
    return (str(ipaddress.IPv4Address(debut)), str(ipaddress.IPv4Address(fin)), str(net.netmask))


def reseaux_occupes(ignorer: str = INTERFACE) -> list[tuple[str, ipaddress.IPv4Network]]:
    sortie = _lancer("ip", "-j", "-4", "addr", "show").stdout or "[]"
    occupes = []
    for lien in json.loads(sortie):
        if lien.get("ifname") == ignorer:
            continue
        for a in lien.get("addr_info", []):
            try:
                occupes.append((lien["ifname"], ipaddress.ip_interface(
                    f"{a['local']}/{a['prefixlen']}").network))
            except (KeyError, ValueError):
                continue
    return occupes


def verifier_conflit(adresse: str, occupes: list | None = None) -> None:
    net = ipaddress.ip_interface(adresse).network
    for nom, autre in occupes if occupes is not None else reseaux_occupes():
        if net.overlaps(autre):
            raise ErreurReseau(f"le réseau du partage ({net}) chevauche celui de {nom} ({autre}) : "
                               "choisissez une autre adresse dans les réglages du partage")


def dns_de_la_connexion() -> list[str]:
    """Serveurs DNS de la connexion qui porte la route par défaut (selon NetworkManager)."""
    try:
        routes = json.loads(_lancer("ip", "-j", "-4", "route", "show", "default").stdout or "[]")
        interface = routes[0]["dev"]
        sortie = _lancer("nmcli", "-t", "-g", "IP4.DNS", "device", "show", interface).stdout
    except (ErreurReseau, IndexError, KeyError, ValueError):
        return []
    serveurs = []
    for morceau in sortie.replace("|", " ").split():
        try:
            ip = ipaddress.ip_address(morceau)
        except ValueError:
            continue
        if ip.version == 4 and not any(ip in n for n in RESEAUX_EXCLUS_DNS):
            serveurs.append(str(ip))
    return serveurs


def dns_automatiques(de_la_connexion: list[str]) -> list[str]:
    """1.1.1.1 d'abord (certains DNS d'entreprise refusent l'EDNS des téléphones), puis ceux de la
    connexion du PC en secours (utiles si le réseau bloque les DNS extérieurs)."""
    serveurs = [DNS_PUBLIC]
    for s in de_la_connexion:
        if s not in serveurs:
            serveurs.append(s)
    return serveurs[:3]


def regles(adresse: str, interface: str = INTERFACE) -> list[list[str]]:
    """Règles à insérer (table, chaîne, critères). FORWARD et INPUT en tête : avant les chaînes de
    Docker (FORWARD en DROP), de Tailscale et de ufw."""
    net = str(ipaddress.ip_interface(adresse).network)
    marque = ["-m", "comment", "--comment", COMMENTAIRE]
    return [
        ["-t", "nat", "-I", "POSTROUTING", "-s", net, "!", "-o", interface, *marque,
         "-j", "MASQUERADE"],
        ["-I", "FORWARD", "-i", interface, *marque, "-j", "ACCEPT"],
        ["-I", "FORWARD", "-o", interface, "-m", "conntrack", "--ctstate",
         "RELATED,ESTABLISHED", *marque, "-j", "ACCEPT"],
        ["-I", "INPUT", "-i", interface, "-p", "udp", "--dport", "67", *marque, "-j", "ACCEPT"],
    ]


def ajouter_regles(adresse: str) -> None:
    for regle in regles(adresse):
        _lancer("iptables", "-w", *regle)


def regles_a_retirer(sortie_s: str, table: str) -> list[list[str]]:
    """Ordres de suppression des règles « antenne » à partir de ``iptables -S``."""
    retraits = []
    for ligne in sortie_s.splitlines():
        mots = ligne.split()
        if (mots[:1] == ["-A"] and "--comment" in mots[:-1]
                and mots[mots.index("--comment") + 1] == COMMENTAIRE):
            retraits.append((["-t", table] if table != "filter" else []) + ["-D"] + mots[1:])
    return retraits


def retirer_regles() -> None:
    for table in ("filter", "nat"):
        sortie = _lancer("iptables", "-w", "-t", table, "-S", verifier=False).stdout
        for retrait in regles_a_retirer(sortie, table):
            _lancer("iptables", "-w", *retrait, verifier=False)


def activer_routage() -> None:
    with open("/proc/sys/net/ipv4/ip_forward", "w") as f:
        f.write("1\n")


def interface_existe(nom: str = INTERFACE) -> bool:
    return _lancer("ip", "link", "show", "dev", nom, verifier=False).returncode == 0


def creer_interface(station: str, mac_station: str, adresse: str) -> None:
    _lancer("iw", "dev", station, "interface", "add", INTERFACE, "type", "__ap")
    # Ceinture et bretelles : la configuration du paquet dit déjà à NetworkManager de l'ignorer.
    _lancer("nmcli", "device", "set", INTERFACE, "managed", "no", verifier=False)
    _lancer("ip", "link", "set", "dev", INTERFACE, "address", mac_derivee(mac_station))
    _lancer("ip", "addr", "add", adresse, "dev", INTERFACE)


def supprimer_interface() -> None:
    if interface_existe():
        _lancer("iw", "dev", INTERFACE, "del", verifier=False)
        if interface_existe():
            _lancer("ip", "link", "delete", INTERFACE, verifier=False)


def mac_de(interface: str) -> str:
    with open(f"/sys/class/net/{interface}/address", encoding="ascii") as f:
        return f.read().strip()
