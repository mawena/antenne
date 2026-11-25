"""Configuration de hostapd et chaîne du QR code Wi-Fi."""

from __future__ import annotations

from .materiel import Canal
from .profils import Partage, valider_mot_de_passe, valider_nom


def configuration(partage: Partage, mot_de_passe: str, canal: Canal, interface: str,
                  controle: str) -> str:
    """Texte du fichier de configuration de hostapd.

    Le nom du réseau est écrit en hexadécimal (``ssid2``) : aucun caractère ne peut casser le
    fichier. Le mot de passe est revalidé (ASCII imprimable, sans saut de ligne).
    """
    partage.valider()
    valider_nom(partage.nom)
    valider_mot_de_passe(mot_de_passe, partage.securite)
    lignes = [
        f"interface={interface}",
        "driver=nl80211",
        f"ctrl_interface={controle}",
        "ctrl_interface_group=0",
        "utf8_ssid=1",
        f"ssid2={partage.nom.encode('utf-8').hex()}",
        f"hw_mode={'g' if canal.bande == '2.4' else 'a'}",
        f"channel={canal.numero}",
        "ieee80211n=1",
        "wmm_enabled=1",
        f"ignore_broadcast_ssid={1 if partage.masque else 0}",
        f"ap_isolate={1 if partage.isolation else 0}",
        "macaddr_acl=0",
        "auth_algs=1",
    ]
    if partage.max_appareils:
        lignes.append(f"max_num_sta={partage.max_appareils}")
    if partage.securite != "ouvert":
        lignes += ["wpa=2", "rsn_pairwise=CCMP"]
    if partage.securite == "wpa2":
        lignes += ["wpa_key_mgmt=WPA-PSK", f"wpa_passphrase={mot_de_passe}"]
    elif partage.securite == "wpa2-wpa3":
        lignes += ["wpa_key_mgmt=WPA-PSK SAE", "ieee80211w=1", "sae_require_mfp=1",
                   f"wpa_passphrase={mot_de_passe}", f"sae_password={mot_de_passe}"]
    elif partage.securite == "wpa3":
        lignes += ["wpa_key_mgmt=SAE", "ieee80211w=2", f"sae_password={mot_de_passe}"]
    return "\n".join(lignes) + "\n"


def _echapper(texte: str) -> str:
    for c in "\\;,:\"":
        texte = texte.replace(c, "\\" + c)
    return texte


def chaine_qr(partage: Partage, mot_de_passe: str) -> str:
    """Chaîne « WIFI:… » que les appareils photo des téléphones savent lire."""
    if partage.securite == "ouvert":
        morceaux = ["T:nopass"]
    else:
        morceaux = [f"T:{'SAE' if partage.securite == 'wpa3' else 'WPA'}",
                    f"P:{_echapper(mot_de_passe)}"]
    morceaux.insert(1, f"S:{_echapper(partage.nom)}")
    if partage.masque:
        morceaux.append("H:true")
    return "WIFI:" + ";".join(morceaux) + ";;"
