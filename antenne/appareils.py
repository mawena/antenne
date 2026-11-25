"""Appareils connectés : stations de ``iw … station dump`` et baux DHCP de dnsmasq."""

from __future__ import annotations

import re
import time

MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")


def valider_mac(mac: str) -> str:
    mac = (mac or "").strip().lower().replace("-", ":")
    if not MAC_RE.match(mac):
        raise ValueError(f"adresse MAC invalide : {mac!r}")
    return mac


def analyser_stations(texte: str) -> dict[str, dict]:
    """{mac: {"connecte": secondes, "signal": dBm ou None}}"""
    stations: dict[str, dict] = {}
    courante = None
    for ligne in texte.splitlines():
        m = re.match(r"^Station ([0-9a-fA-F:]{17})", ligne)
        if m:
            courante = stations.setdefault(m.group(1).lower(), {"connecte": 0, "signal": None})
            continue
        if courante is None:
            continue
        m = re.match(r"^\s+connected time:\s+(\d+)", ligne)
        if m:
            courante["connecte"] = int(m.group(1))
        m = re.match(r"^\s+signal:\s+(-?\d+)", ligne)
        if m:
            courante["signal"] = int(m.group(1))
    return stations


def analyser_baux(texte: str) -> dict[str, dict]:
    """Baux de dnsmasq (« fin mac ip nom id ») : {mac: {"ip": …, "nom": … ou ""}}"""
    baux = {}
    for ligne in texte.splitlines():
        champs = ligne.split()
        if len(champs) >= 4 and MAC_RE.match(champs[1].lower()):
            baux[champs[1].lower()] = {"ip": champs[2], "nom": "" if champs[3] == "*" else champs[3]}
    return baux


def fusionner(stations: dict[str, dict], baux: dict[str, dict], debuts: dict[str, int],
              maintenant: float | None = None) -> list[dict]:
    """Liste stable des appareils ; ``debuts`` garde l'heure de connexion de chaque appareil (pour
    que l'état ne change pas à chaque seconde)."""
    maintenant = int(maintenant if maintenant is not None else time.time())
    for mac in list(debuts):
        if mac not in stations:
            del debuts[mac]
    appareils = []
    for mac, st in stations.items():
        debuts.setdefault(mac, maintenant - st["connecte"])
        bail = baux.get(mac, {})
        appareils.append({"mac": mac, "ip": bail.get("ip", ""), "nom": bail.get("nom", ""),
                          "depuis": debuts[mac]})
    return sorted(appareils, key=lambda a: (a["depuis"], a["mac"]))
