"""Lanceur d'un partage, lancé par le service ``antenne@<id>`` : prépare la carte et le réseau,
lance et surveille hostapd et dnsmasq, tient ``etat.json`` à jour, nettoie tout à l'arrêt.

Codes de sortie : 0 arrêt normal (ou automatique), 1 panne en marche (systemd relance),
2 démarrage impossible (systemd ne relance pas : il faut changer un réglage).
"""

from __future__ import annotations

import collections
import json
import os
import signal
import socket
import subprocess
import tempfile
import threading
import time

from . import appareils, connexion, hostapd, materiel, profils, reseau
from .materiel import ErreurMateriel
from .profils import ErreurProfil
from .reseau import ErreurReseau

RUN = os.environ.get("ANTENNE_RUN", "/run/antenne")
CONTROLE = os.path.join(RUN, "hostapd")
ETAT = os.path.join(RUN, "etat.json")
ERREUR = os.path.join(RUN, "erreur")
BAUX = os.path.join(RUN, "baux")
CONF_HOSTAPD = os.path.join(RUN, "hostapd.conf")


class ErreurLancement(RuntimeError):
    pass


ERREURS = (ErreurProfil, ErreurMateriel, ErreurReseau, ErreurLancement)


def journal(message: str) -> None:
    print(message, flush=True)


def notifier(message: str) -> None:
    """Prévient systemd (Type=notify) ; sans effet hors de systemd."""
    adresse = os.environ.get("NOTIFY_SOCKET")
    if not adresse:
        return
    if adresse.startswith("@"):
        adresse = "\0" + adresse[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
        s.connect(adresse)
        s.sendall(message.encode())


def ecrire_atomique(chemin: str, contenu: str, mode: int = 0o644) -> None:
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(chemin), prefix=".antenne-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(contenu)
    os.chmod(tmp, mode)
    os.replace(tmp, chemin)


def lire_etat() -> dict | None:
    try:
        with open(ETAT, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return None


def lire_erreur() -> str:
    try:
        with open(ERREUR, encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        return ""


def hostapd_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["hostapd_cli", "-p", CONTROLE, "-i", reseau.INTERFACE, *args],
                          capture_output=True, text=True, timeout=10)


def nettoyer() -> None:
    """Retire tout ce qu'un partage laisse derrière lui (règles, interface, état)."""
    reseau.retirer_regles()
    reseau.supprimer_interface()
    if connexion.revenir():  # après l'arrêt du point d'accès : la carte peut changer de canal
        journal("Connexion du PC rendue à son réglage d'avant le partage.")
    for chemin in (ETAT, CONF_HOSTAPD):
        try:
            os.unlink(chemin)
        except FileNotFoundError:
            pass


class Processus:
    """Processus fils dont la sortie part au journal ; garde ses dernières lignes."""

    def __init__(self, nom: str, commande: list[str], sur_ligne=None):
        self.nom = nom
        self.lignes: collections.deque[str] = collections.deque(maxlen=20)
        self.sur_ligne = sur_ligne
        self.proc = subprocess.Popen(commande, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, text=True, bufsize=1)
        threading.Thread(target=self._lire, daemon=True).start()

    def _lire(self) -> None:
        for ligne in self.proc.stdout:
            ligne = ligne.rstrip()
            self.lignes.append(ligne)
            journal(f"{self.nom} : {ligne}")
            if self.sur_ligne:
                self.sur_ligne(ligne)

    def vivant(self) -> bool:
        return self.proc.poll() is None

    def raison(self) -> str:
        utiles = [l for l in self.lignes if l and "CTRL-EVENT" not in l]
        return utiles[-1] if utiles else f"code {self.proc.poll()}"

    def arreter(self) -> None:
        if self.vivant():
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()


class Lanceur:
    def __init__(self, id_: str):
        self.id = id_
        self.arret = threading.Event()
        self.reveil = threading.Event()
        self.hostapd: Processus | None = None
        self.dnsmasq: Processus | None = None
        self.etat: dict = {}

    def _signal(self, *_):
        self.arret.set()
        self.reveil.set()

    def executer(self) -> int:
        signal.signal(signal.SIGTERM, self._signal)
        signal.signal(signal.SIGINT, self._signal)
        try:
            os.makedirs(RUN, mode=0o755, exist_ok=True)
            os.chmod(RUN, 0o755)
            os.makedirs(CONTROLE, mode=0o700, exist_ok=True)
            if os.path.exists(ERREUR):
                os.unlink(ERREUR)
            self._demarrer()
        except ERREURS as e:
            self._echec(str(e))
            return 2
        except Exception as e:  # imprévu : on nettoie quand même
            self._echec(f"erreur inattendue : {e}")
            raise
        try:
            return self._surveiller()
        finally:
            self._arreter_processus()
            nettoyer()
            journal("Partage arrêté, réseau nettoyé.")

    def _echec(self, message: str) -> None:
        journal(f"Erreur : {message}")
        self._arreter_processus()
        try:
            nettoyer()
        finally:
            ecrire_atomique(ERREUR, message + "\n")

    def _demarrer(self) -> None:
        partage = profils.charger(self.id)
        secret = profils.charger_secret(self.id)
        if partage.securite != "ouvert" and not secret:
            raise ErreurLancement("mot de passe absent : définissez-le dans les réglages du partage")
        nettoyer()  # restes d'un plantage

        carte = materiel.detecter(ignorer=reseau.INTERFACE)
        deplacement = None
        if connexion.a_deplacer(carte, partage.bande, partage.canal):
            avant = carte.station.frequence
            point = connexion.deplacer(carte, partage.bande, partage.canal)
            if point is not None:
                journal(f"Connexion du PC sur {avant} MHz, où ce partage ne peut pas émettre : "
                        f"passage sur le point d'accès {point.bssid} du même réseau "
                        f"({point.frequence} MHz) le temps du partage.")
                deplacement = {"de": avant, "vers": point.frequence}
                carte = materiel.detecter(ignorer=reseau.INTERFACE)
        canal = materiel.choisir_canal(carte, partage.bande, partage.canal, materiel.occupation())
        reseau.verifier_conflit(partage.adresse)
        dns = partage.dns or reseau.dns_automatiques(reseau.dns_de_la_connexion())
        station = carte.station
        journal(f"Partage « {partage.nom} » sur {carte.phy}, canal {canal.numero} "
                f"({canal.frequence} MHz) ; connexion du PC : {station.nom} "
                f"({station.ssid or 'non connectée'}) ; DNS donnés : {', '.join(dns)}")

        ecrire_atomique(CONF_HOSTAPD, hostapd.configuration(
            partage, secret, canal, reseau.INTERFACE, CONTROLE), 0o600)
        reseau.creer_interface(station.nom, reseau.mac_de(station.nom), partage.adresse)

        pret = threading.Event()

        def sur_ligne_hostapd(ligne: str) -> None:
            if "AP-ENABLED" in ligne:
                pret.set()
            if "AP-STA-" in ligne:
                self.reveil.set()

        self.hostapd = Processus("hostapd", ["stdbuf", "-oL", "hostapd", CONF_HOSTAPD],
                                 sur_ligne_hostapd)
        limite = time.monotonic() + 20
        while not pret.is_set() and time.monotonic() < limite and not self.arret.is_set():
            if not self.hostapd.vivant():
                raise ErreurLancement(f"hostapd n'a pas pu émettre : {self.hostapd.raison()}")
            try:
                if "state=ENABLED" in hostapd_cli("status").stdout:
                    pret.set()
            except (OSError, subprocess.TimeoutExpired):
                pass
            pret.wait(0.5)
        if not pret.is_set():
            raise ErreurLancement("hostapd n'a pas démarré le point d'accès en 20 secondes : "
                                  + self.hostapd.raison())

        debut, fin, masque = reseau.plage_dhcp(partage.adresse)
        ip = partage.adresse.split("/")[0]
        self.dnsmasq = Processus("dnsmasq", [
            "dnsmasq", "--keep-in-foreground", "--conf-file=/dev/null", "--port=0",
            f"--interface={reseau.INTERFACE}", "--bind-interfaces", "--except-interface=lo",
            f"--dhcp-range={debut},{fin},{masque},12h", "--dhcp-authoritative",
            f"--dhcp-option=option:router,{ip}",
            f"--dhcp-option=option:dns-server,{','.join(dns)}",
            f"--dhcp-leasefile={BAUX}", "--pid-file=", "--log-facility=-",
        ])
        time.sleep(0.5)
        if not self.dnsmasq.vivant():
            raise ErreurLancement(f"dnsmasq n'a pas démarré : {self.dnsmasq.raison()}")

        reseau.activer_routage()
        reseau.ajouter_regles(partage.adresse)

        self.partage = partage
        self.etat = {
            "version": 1, "id": partage.id, "nom": partage.nom, "securite": partage.securite,
            "masque": partage.masque, "bande": canal.bande, "canal": canal.numero,
            "frequence": canal.frequence, "interface": reseau.INTERFACE, "adresse": ip,
            "dns": dns, "connexion": station.ssid or station.nom, "debut": int(time.time()),
            "arret_auto": partage.arret_auto, "appareils": [], "deplacement": deplacement,
        }
        ecrire_atomique(ETAT, json.dumps(self.etat, ensure_ascii=False, indent=1) + "\n")
        notifier(f"READY=1\nSTATUS=« {partage.nom} » sur le canal {canal.numero}, 0 appareil")
        journal("Point d'accès prêt.")

    def _appareils(self, debuts: dict[str, int]) -> list[dict]:
        try:
            stations = appareils.analyser_stations(subprocess.run(
                ["iw", "dev", reseau.INTERFACE, "station", "dump"],
                capture_output=True, text=True, timeout=10).stdout)
        except (OSError, subprocess.TimeoutExpired):
            stations = {}
        try:
            with open(BAUX, encoding="utf-8") as f:
                baux = appareils.analyser_baux(f.read())
        except FileNotFoundError:
            baux = {}
        return appareils.fusionner(stations, baux, debuts)

    def _surveiller(self) -> int:
        debuts: dict[str, int] = {}
        dernier_appareil = time.monotonic()
        while not self.arret.is_set():
            for proc in (self.hostapd, self.dnsmasq):
                if not proc.vivant():
                    message = f"{proc.nom} s'est arrêté : {proc.raison()}"
                    journal(f"Erreur : {message}")
                    ecrire_atomique(ERREUR, message + "\n")
                    return 1
            liste = self._appareils(debuts)
            if liste:
                dernier_appareil = time.monotonic()
            if liste != self.etat["appareils"]:
                self.etat["appareils"] = liste
                ecrire_atomique(ETAT, json.dumps(self.etat, ensure_ascii=False, indent=1) + "\n")
                n = len(liste)
                notifier(f"STATUS=« {self.etat['nom']} » sur le canal {self.etat['canal']}, "
                         f"{n} appareil{'s' if n > 1 else ''}")
            minutes = self.etat["arret_auto"]
            if minutes and not liste and time.monotonic() - dernier_appareil >= minutes * 60:
                journal(f"Aucun appareil depuis {minutes} min : arrêt automatique.")
                return 0
            self.reveil.wait(5)
            self.reveil.clear()
        return 0

    def _arreter_processus(self) -> None:
        for proc in (self.dnsmasq, self.hostapd):
            if proc is not None:
                proc.arreter()


def exclure(mac: str) -> None:
    """Déconnecte un appareil et le refuse jusqu'à l'arrêt du partage."""
    mac = appareils.valider_mac(mac)
    if lire_etat() is None:
        raise ErreurLancement("aucun partage actif")
    for args in (("deny_acl", "ADD_MAC", mac), ("deauthenticate", mac)):
        resultat = hostapd_cli(*args)
        if resultat.returncode != 0 or "FAIL" in resultat.stdout:
            raise ErreurLancement(f"hostapd a refusé « {' '.join(args)} » : "
                                  f"{(resultat.stdout + resultat.stderr).strip()}")
