"""Connexion Wi-Fi du PC sur un canal où le partage ne peut pas émettre.

Une carte qui n'a qu'un canal quand elle émet (Intel AX211…) doit faire le point d'accès sur le
canal de sa connexion. Si ce canal est interdit en émission (radar, réception seule) ou n'est pas
celui que le partage demande, on cherche un point d'accès du même réseau sur un canal permis, on y
attache la connexion le temps du partage (changement temporaire du profil NetworkManager, perdu
au redémarrage), puis on la rend à l'arrêt.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass

from . import materiel
from .materiel import Carte

MEMO = os.path.join(os.environ.get("ANTENNE_RUN", "/run/antenne"), "station.json")


@dataclass
class Point:
    ssid: str
    bssid: str
    frequence: int
    signal: int


def _nmcli(*args: str) -> str:
    try:
        return subprocess.run(["nmcli", *args], capture_output=True, text=True,
                              timeout=45).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def analyser_points(texte: str) -> list[Point]:
    """``nmcli -t -f SSID,BSSID,FREQ,SIGNAL device wifi list`` (« : » échappés en « \\: »)."""
    points = []
    for ligne in texte.splitlines():
        champs = [c.replace("\\:", ":").replace("\\\\", "\\")
                  for c in re.split(r"(?<!\\):", ligne)]
        if len(champs) != 4:
            continue
        frequence = re.match(r"(\d+)", champs[2])
        if frequence and champs[3].isdigit():
            points.append(Point(champs[0], champs[1].upper(), int(frequence.group(1)),
                                int(champs[3])))
    return points


def frequences_permises(carte: Carte, bande: str, canal: int) -> set[int]:
    """Fréquences où ce partage peut émettre (bande et canal du partage, droits de la carte)."""
    return {c.frequence for c in materiel.canaux_permis(carte, bande)
            if not canal or c.numero == canal}


def a_deplacer(carte: Carte, bande: str, canal: int) -> bool:
    """Vrai si la connexion du PC empêche le partage d'émettre comme il le demande."""
    st = carte.station
    if st is None or st.frequence is None or carte.canaux_max > 1:
        return False
    return st.frequence not in frequences_permises(carte, bande, canal)


def choisir_point(points: list[Point], ssid: str, permises: set[int]) -> Point | None:
    candidats = [p for p in points if p.ssid == ssid and p.frequence in permises]
    return max(candidats, key=lambda p: p.signal, default=None)


def deplacer(carte: Carte, bande: str, canal: int, nmcli=_nmcli, memo: str = MEMO) -> Point | None:
    """Attache la connexion du PC à un point d'accès du même réseau sur un canal permis.

    Renvoie ce point, ou None s'il n'y en a pas (rien n'est changé)."""
    st = carte.station
    if st is None or not st.ssid:
        return None
    uuid = nmcli("-g", "GENERAL.CON-UUID", "device", "show", st.nom).strip()
    if not uuid:
        return None
    permises = frequences_permises(carte, bande, canal)
    point = None
    for rescan in ("no", "yes"):  # liste récente d'abord, nouveau balayage sinon
        sortie = nmcli("-t", "-f", "SSID,BSSID,FREQ,SIGNAL", "device", "wifi", "list",
                       "ifname", st.nom, "--rescan", rescan)
        point = choisir_point(analyser_points(sortie), st.ssid, permises)
        if point:
            break
    if point is None:
        return None
    bssid = nmcli("-g", "802-11-wireless.bssid", "connection", "show", uuid).strip()
    with open(memo, "w") as f:  # avant tout changement : l'arrêt saura le défaire
        json.dump({"interface": st.nom, "uuid": uuid, "bssid": bssid.replace("\\:", ":")}, f)
    nmcli("connection", "modify", "--temporary", uuid, "802-11-wireless.bssid", point.bssid)
    nmcli("--wait", "30", "connection", "up", uuid, "ifname", st.nom)
    return point


def revenir(nmcli=_nmcli, memo: str = MEMO) -> bool:
    """Défait ``deplacer`` : rend le réglage du profil et, s'il est toujours connecté, le
    reconnecte au meilleur point d'accès. À appeler une fois le point d'accès arrêté."""
    try:
        with open(memo) as f:
            avant = json.load(f)
    except (OSError, ValueError):
        return False
    os.unlink(memo)
    uuid, interface = avant.get("uuid"), avant.get("interface")
    if not uuid or not interface:
        return False
    nmcli("connection", "modify", "--temporary", uuid, "802-11-wireless.bssid",
          avant.get("bssid", ""))
    if nmcli("-g", "GENERAL.CON-UUID", "device", "show", interface).strip() == uuid:
        nmcli("--wait", "20", "connection", "up", uuid, "ifname", interface)
    return True
