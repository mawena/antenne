"""Commande « antenne » : partages, démarrage, état, appareils, QR code.

Les commandes qui modifient quelque chose ou lisent un mot de passe demandent root. Lancées par
un utilisateur, elles se relancent d'elles-mêmes par pkexec (polkit laisse passer sans mot de
passe l'utilisateur de la session active). Les secrets passent par l'entrée standard, jamais par
la ligne de commande (visible de tous dans la liste des processus).
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys

from . import VERSION, hostapd, lanceur, materiel, profils, reseau
from .lanceur import ErreurLancement
from .materiel import ErreurMateriel
from .profils import ErreurProfil, Partage
from .reseau import ErreurReseau

EXE = "/usr/bin/antenne"
WANTS = os.environ.get("ANTENNE_WANTS", "/etc/systemd/system/multi-user.target.wants")
NOMS_SECURITE = {"wpa2": "WPA2", "wpa2-wpa3": "WPA2/WPA3", "wpa3": "WPA3", "ouvert": "ouvert"}


class ErreurCommande(RuntimeError):
    pass


ERREURS = (ErreurProfil, ErreurMateriel, ErreurReseau, ErreurLancement, ErreurCommande)


# --- Outils ------------------------------------------------------------------------------------

def exiger_root() -> None:
    if os.geteuid() == 0:
        return
    if os.path.realpath(sys.argv[0]) == EXE and shutil.which("pkexec"):
        sys.stdout.flush()
        os.execvp("pkexec", ["pkexec", EXE, *sys.argv[1:]])
    raise ErreurCommande("cette commande demande les droits root (sudo ou pkexec)")


def unite(id_: str) -> str:
    profils._chemin(id_)  # valide l'identifiant avant de le passer à systemctl
    return f"antenne@{id_}.service"


def systemctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["systemctl", *args], capture_output=True, text=True)


def ids_actifs() -> list[str]:
    sortie = systemctl("list-units", "--plain", "--no-legend", "--all",
                       "--state=active,activating,reloading", "antenne@*.service").stdout
    ids = []
    for ligne in sortie.splitlines():
        nom = ligne.split()[0] if ligne.split() else ""
        if nom.startswith("antenne@") and nom.endswith(".service"):
            ids.append(nom[len("antenne@"):-len(".service")])
    return ids


def au_demarrage(id_: str) -> bool:
    return os.path.exists(os.path.join(WANTS, f"antenne@{id_}.service"))


def reglages_cle_valeur(textes: list[str]) -> dict:
    valeurs = {}
    for texte in textes:
        if "=" not in texte:
            raise ErreurCommande(f"« {texte} » : réglage attendu sous la forme cle=valeur")
        cle, valeur = texte.split("=", 1)
        if cle.strip().replace("-", "_") in ("mot_de_passe", "mdp"):
            raise ErreurCommande("le mot de passe ne passe pas sur la ligne de commande : "
                                 "« antenne mot-de-passe <partage> »")
        valeurs[cle.strip()] = valeur
    return valeurs


def lire_mot_de_passe() -> str:
    if sys.stdin.isatty():
        premier = getpass.getpass("Nouveau mot de passe : ")
        if getpass.getpass("Encore une fois : ") != premier:
            raise ErreurCommande("les deux mots de passe diffèrent")
        return premier
    return sys.stdin.readline().rstrip("\n")


def choisir_id(id_: str | None) -> str:
    """Partage visé : celui donné, sinon l'actif, sinon le dernier utilisé, sinon le seul."""
    if id_:
        if not profils.existe(id_):
            raise ErreurProfil(f"partage inconnu : {id_}")
        return id_
    actifs = ids_actifs()
    if actifs:
        return actifs[0]
    dernier = profils.lire_dernier()
    if dernier and profils.existe(dernier):
        return dernier
    tous = profils.lister()
    if len(tous) == 1:
        return tous[0].id
    if not tous:
        raise ErreurCommande("aucun partage : créez-en un avec « antenne creer <nom> »")
    raise ErreurCommande("précisez le partage : " + ", ".join(p.id for p in tous))


def description(p: Partage) -> dict:
    return dict(p.en_dict(), actif=p.id in ids_actifs(), demarrage=au_demarrage(p.id))


def resume(p: Partage) -> str:
    canal = f"canal {p.canal}" if p.canal else "canal auto"
    bande = {"auto": "", "2.4": ", 2,4 GHz", "5": ", 5 GHz"}[p.bande]
    return f"{NOMS_SECURITE[p.securite]}{bande}, {canal}"


def relancer_si_actif(id_: str) -> None:
    if id_ in ids_actifs():
        print("Partage actif : relance pour appliquer les réglages…", file=sys.stderr)
        _demarrer_unite(id_, "restart")


def _demarrer_unite(id_: str, verbe: str = "start") -> None:
    resultat = systemctl(verbe, unite(id_))
    if resultat.returncode != 0:
        message = lanceur.lire_erreur() or (
            f"le service n'a pas démarré (journalctl -u antenne@{id_} pour le détail)")
        systemctl("reset-failed", unite(id_))
        raise ErreurLancement(message)


# --- Commandes ---------------------------------------------------------------------------------

def cmd_liste(a) -> int:
    if a.secrets:
        exiger_root()
    partages, actifs = profils.lister(), ids_actifs()
    if a.json:
        sortie = []
        for p in partages:
            d = dict(p.en_dict(), actif=p.id in actifs, demarrage=au_demarrage(p.id))
            if a.secrets:
                d["mot_de_passe"] = profils.charger_secret(p.id)
            sortie.append(d)
        print(json.dumps({"partages": sortie, "actif": actifs[0] if actifs else None,
                          "dernier": profils.lire_dernier()}, ensure_ascii=False))
        return 0
    if not partages:
        print("Aucun partage. Créez-en un : antenne creer <nom>")
    for p in partages:
        marques = (" — actif" if p.id in actifs else "") + (
            " — au démarrage" if au_demarrage(p.id) else "")
        print(f"{'●' if p.id in actifs else '○'} {p.nom}  [{p.id}]  {resume(p)}{marques}")
    return 0


def cmd_afficher(a) -> int:
    if a.secrets:
        exiger_root()
    id_ = choisir_id(a.partage)
    p = profils.charger(id_)
    d = description(p)
    if a.secrets:
        d["mot_de_passe"] = profils.charger_secret(id_)
    if a.json:
        print(json.dumps(d, ensure_ascii=False))
        return 0
    noms = {"nom": "Nom du réseau", "securite": "Sécurité", "masque": "Réseau masqué",
            "bande": "Bande", "canal": "Canal", "max_appareils": "Appareils au plus",
            "isolation": "Appareils isolés", "adresse": "Adresse du PC", "dns": "DNS",
            "arret_auto": "Arrêt sans appareil", "actif": "Actif", "demarrage": "Au démarrage",
            "mot_de_passe": "Mot de passe"}
    for cle, nom in noms.items():
        if cle not in d:
            continue
        v = d[cle]
        if isinstance(v, bool):
            v = "oui" if v else "non"
        elif cle == "canal":
            v = v or "automatique"
        elif cle == "max_appareils":
            v = v or "pas de limite"
        elif cle == "dns":
            v = ", ".join(v) or "automatiques"
        elif cle == "arret_auto":
            v = f"{v} min" if v else "jamais"
        elif cle == "bande":
            v = {"auto": "automatique", "2.4": "2,4 GHz", "5": "5 GHz"}[v]
        elif cle == "securite":
            v = NOMS_SECURITE[v]
        print(f"{nom:<22} {v}")
    return 0


def cmd_creer(a) -> int:
    exiger_root()
    p = Partage(id=profils.nouvel_id(a.nom), nom=a.nom)
    profils.appliquer(p, reglages_cle_valeur(a.reglages))
    if a.mot_de_passe_stdin:
        mdp = lire_mot_de_passe()
    else:
        mdp = "" if p.securite == "ouvert" else profils.generer_mot_de_passe()
    profils.enregistrer(p, mdp)
    print(f"Partage « {p.nom} » créé (identifiant : {p.id}).")
    if mdp and not a.mot_de_passe_stdin:
        print(f"Mot de passe : {mdp}")
    return 0


def cmd_modifier(a) -> int:
    exiger_root()
    p = profils.charger(choisir_id(a.partage))
    profils.appliquer(p, reglages_cle_valeur(a.reglages))
    try:
        profils.enregistrer(p)
    except ErreurProfil as e:
        raise ErreurProfil(f"{e} (« antenne mot-de-passe {p.id} » pour le définir)") from None
    print(f"Partage « {p.nom} » modifié.")
    relancer_si_actif(p.id)
    return 0


def cmd_mot_de_passe(a) -> int:
    exiger_root()
    p = profils.charger(choisir_id(a.partage))
    mdp = profils.generer_mot_de_passe() if a.generer else lire_mot_de_passe()
    profils.enregistrer(p, mdp)
    print(f"Mot de passe de « {p.nom} » changé." + (f" Nouveau : {mdp}" if a.generer else ""))
    relancer_si_actif(p.id)
    return 0


def cmd_enregistrer(a) -> int:
    """Pour l'extension : réglages en JSON sur l'entrée standard, partage enregistré en sortie."""
    exiger_root()
    try:
        donnees = json.loads(sys.stdin.read() or "{}")
    except ValueError as e:
        raise ErreurCommande(f"JSON invalide : {e}") from None
    if not isinstance(donnees, dict):
        raise ErreurCommande("un objet JSON est attendu")
    mdp = donnees.pop("mot_de_passe", None)
    demarrage = donnees.pop("demarrage", None)
    for cle in ("id", "actif"):
        donnees.pop(cle, None)
    if a.partage:
        p = profils.charger(a.partage)
    else:
        nom = profils.valider_nom(donnees.get("nom", ""))
        p = Partage(id=profils.nouvel_id(nom), nom=nom)
    profils.appliquer(p, donnees)
    if mdp is None and not profils.existe(p.id) and p.securite != "ouvert":
        mdp = profils.generer_mot_de_passe()
    if mdp is not None and not isinstance(mdp, str):
        raise ErreurCommande("mot_de_passe : texte attendu")
    profils.enregistrer(p, mdp)
    if demarrage is not None:
        _regler_demarrage(p.id, bool(demarrage))
    relancer_si_actif(p.id)
    print(json.dumps(description(p), ensure_ascii=False))
    return 0


def cmd_supprimer(a) -> int:
    exiger_root()
    id_ = a.partage
    p = profils.charger(id_)
    systemctl("disable", "--now", unite(id_))
    profils.supprimer(id_)
    print(f"Partage « {p.nom} » supprimé.")
    return 0


def cmd_demarrer(a) -> int:
    exiger_root()
    dernier = profils.lire_dernier()
    if a.partage or not (dernier and profils.existe(dernier)):
        id_ = choisir_id(a.partage)
    else:
        id_ = dernier
    p = profils.charger(id_)
    for autre in ids_actifs():
        if autre != id_:
            systemctl("stop", unite(autre))
    profils.ecrire_dernier(id_)
    _demarrer_unite(id_)
    etat = lanceur.lire_etat() or {}
    print(f"Partage « {p.nom} » actif sur le canal {etat.get('canal', '?')} "
          f"({etat.get('frequence', '?')} MHz).")
    return 0


def cmd_arreter(a) -> int:
    exiger_root()
    cibles = [a.partage] if a.partage else ids_actifs()
    for id_ in cibles:
        systemctl("stop", unite(id_))
    print("Partage arrêté." if cibles else "Aucun partage actif.")
    return 0


def cmd_etat(a) -> int:
    etat = lanceur.lire_etat()
    actifs = ids_actifs()
    if a.json:
        print(json.dumps({"actif": actifs[0] if actifs else None, "etat": etat,
                          "erreur": lanceur.lire_erreur() or None}, ensure_ascii=False))
        return 0
    if not etat:
        erreur = lanceur.lire_erreur()
        print("Aucun partage actif." + (f"\nDernière erreur : {erreur}" if erreur else ""))
        return 0
    n = len(etat["appareils"])
    bande = "2,4 GHz" if etat["bande"] == "2.4" else "5 GHz"
    print(f"« {etat['nom']} » actif : canal {etat['canal']} ({bande}), adresse {etat['adresse']}, "
          f"partage la connexion {etat['connexion']}, {n} appareil{'s' if n > 1 else ''}.")
    if etat.get("deplacement"):
        d = etat["deplacement"]
        print(f"Le PC est passé de {d['de']} à {d['vers']} MHz sur son réseau le temps du partage "
              "(la carte ne pouvait pas émettre sur son canal) ; il y revient à l'arrêt.")
    return 0


def cmd_appareils(a) -> int:
    etat = lanceur.lire_etat()
    liste = etat["appareils"] if etat else []
    if a.json:
        print(json.dumps(liste, ensure_ascii=False))
        return 0
    if not etat:
        print("Aucun partage actif.")
    elif not liste:
        print("Aucun appareil connecté.")
    for ap in liste:
        print(f"{ap['nom'] or '(sans nom)':<24} {ap['ip'] or '-':<15} {ap['mac']}")
    return 0


def cmd_exclure(a) -> int:
    exiger_root()
    try:
        lanceur.exclure(a.mac)
    except ValueError as e:
        raise ErreurCommande(str(e)) from None
    print(f"{a.mac} déconnecté et refusé jusqu'à l'arrêt du partage.")
    return 0


def _regler_demarrage(id_: str, oui: bool) -> None:
    if oui:
        for p in profils.lister():
            if p.id != id_ and au_demarrage(p.id):
                systemctl("disable", unite(p.id))
        r = systemctl("enable", unite(id_))
    else:
        r = systemctl("disable", unite(id_))
    if r.returncode != 0:
        raise ErreurCommande(r.stderr.strip() or "systemctl a échoué")


def cmd_demarrage(a) -> int:
    exiger_root()
    profils.charger(a.partage)
    oui = profils._booleen(a.choix)
    _regler_demarrage(a.partage, oui)
    print("Lancé au démarrage du PC." if oui else "Plus lancé au démarrage du PC.")
    return 0


def cmd_qr(a) -> int:
    exiger_root()
    id_ = choisir_id(a.partage)
    p = profils.charger(id_)
    chaine = hostapd.chaine_qr(p, profils.charger_secret(id_))
    if not shutil.which("qrencode"):
        raise ErreurCommande("qrencode est absent (paquet qrencode)")
    if a.png:
        r = subprocess.run(["qrencode", "-t", "PNG", "-s", "10", "-m", "2", "-o", "-"],
                           input=chaine.encode(), capture_output=True)
        sys.stdout.buffer.write(r.stdout)
        return r.returncode
    r = subprocess.run(["qrencode", "-t", "ANSIUTF8", "-m", "2"], input=chaine.encode(),
                       capture_output=True)
    sys.stdout.write(r.stdout.decode())
    print(f"Réseau : {p.nom}")
    if p.securite != "ouvert":
        print(f"Mot de passe : {profils.charger_secret(id_)}")
    return r.returncode


def cmd_canaux(a) -> int:
    carte = materiel.detecter(ignorer=reseau.INTERFACE)
    station = carte.station
    canal_station = next((c.numero for c in carte.canaux
                          if station and c.frequence == station.frequence), None)
    permis = materiel.canaux_permis(carte)
    if a.json:
        print(json.dumps({
            "phy": carte.phy, "simultane": carte.simultane, "canaux_max": carte.canaux_max,
            "station": {"interface": station.nom, "ssid": station.ssid,
                        "frequence": station.frequence, "canal": canal_station},
            "canaux": [{"numero": c.numero, "frequence": c.frequence, "bande": c.bande}
                       for c in permis],
        }, ensure_ascii=False))
        return 0
    print(f"Carte {carte.phy} : point d'accès en même temps que la connexion : "
          f"{'oui' if carte.simultane else 'non'} ({carte.canaux_max} canal/canaux à la fois)")
    print(f"Connexion du PC : {station.nom} "
          + (f"sur « {station.ssid} », canal {canal_station}" if station.ssid else "(aucune)"))
    for bande, nom in (("2.4", "2,4 GHz"), ("5", "5 GHz")):
        liste = [str(c.numero) for c in permis if c.bande == bande]
        print(f"Canaux permis en {nom} : {', '.join(liste) or 'aucun'}")
    return 0


def cmd_verifier(a) -> int:
    ok = True
    for prog in ("hostapd", "hostapd_cli", "dnsmasq", "iw", "iptables", "qrencode", "stdbuf"):
        present = shutil.which(prog) or os.path.exists(f"/usr/sbin/{prog}")
        ok &= bool(present)
        print(f"{'✓' if present else '✗'} {prog}")
    try:
        carte = materiel.detecter(ignorer=reseau.INTERFACE)
        permis = materiel.canaux_permis(carte)
        print(f"✓ carte {carte.phy} : point d'accès simultané, {len(permis)} canaux permis")
    except ErreurMateriel as e:
        ok = False
        print(f"✗ carte : {e}")
    conf = "/usr/lib/NetworkManager/conf.d/90-antenne.conf"
    print(f"{'✓' if os.path.exists(conf) else '✗'} NetworkManager ignore {reseau.INTERFACE}")
    print(f"{len(profils.lister())} partage(s) enregistré(s)")
    return 0 if ok else 1


def cmd_lancer(a) -> int:
    if "PKEXEC_UID" in os.environ or os.geteuid() != 0:
        raise ErreurCommande("« lancer » est réservé au service : « antenne demarrer »")
    return lanceur.Lanceur(a.partage).executer()


# --- Analyse des arguments ---------------------------------------------------------------------

def analyseur() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="antenne",
        description="Partage la connexion du PC par un point d'accès Wi-Fi, sans couper son Wi-Fi.")
    ap.add_argument("--version", action="version", version=f"antenne {VERSION}")
    sous = ap.add_subparsers(dest="commande", metavar="commande")

    def cmd(nom, fonction, aide, *, partage=None):
        s = sous.add_parser(nom, help=aide, description=aide)
        s.set_defaults(fonction=fonction)
        if partage == "optionnel":
            s.add_argument("partage", nargs="?", help="identifiant du partage")
        elif partage == "requis":
            s.add_argument("partage", help="identifiant du partage")
        return s

    s = cmd("liste", cmd_liste, "liste les partages")
    s.add_argument("--json", action="store_true")
    s.add_argument("--secrets", action="store_true", help="avec les mots de passe (root)")
    s = cmd("afficher", cmd_afficher, "affiche les réglages d'un partage", partage="optionnel")
    s.add_argument("--json", action="store_true")
    s.add_argument("--secrets", action="store_true", help="avec le mot de passe (root)")
    s = cmd("creer", cmd_creer, "crée un partage (mot de passe tiré au hasard)")
    s.add_argument("nom", help="nom du réseau Wi-Fi")
    s.add_argument("reglages", nargs="*", metavar="cle=valeur")
    s.add_argument("--mot-de-passe-stdin", action="store_true",
                   help="lire le mot de passe (entrée standard ou saisie cachée)")
    s = cmd("modifier", cmd_modifier, "modifie des réglages (cle=valeur)", partage="requis")
    s.add_argument("reglages", nargs="+", metavar="cle=valeur")
    s = cmd("mot-de-passe", cmd_mot_de_passe, "change le mot de passe", partage="requis")
    s.add_argument("--generer", action="store_true", help="en tirer un au hasard")
    s = cmd("enregistrer", cmd_enregistrer, "enregistre un partage décrit en JSON sur l'entrée "
            "standard (utilisé par l'extension)", partage="optionnel")
    cmd("supprimer", cmd_supprimer, "supprime un partage", partage="requis")
    cmd("demarrer", cmd_demarrer, "allume un partage (le dernier utilisé par défaut)",
        partage="optionnel")
    cmd("arreter", cmd_arreter, "éteint le partage actif", partage="optionnel")
    s = cmd("etat", cmd_etat, "état du partage actif")
    s.add_argument("--json", action="store_true")
    s = cmd("appareils", cmd_appareils, "appareils connectés")
    s.add_argument("--json", action="store_true")
    s = cmd("exclure", cmd_exclure, "déconnecte un appareil et le refuse jusqu'à l'arrêt")
    s.add_argument("mac", help="adresse MAC de l'appareil")
    s = cmd("demarrage", cmd_demarrage, "lance (ou non) un partage au démarrage du PC",
            partage="requis")
    s.add_argument("choix", choices=["oui", "non"])
    s = cmd("qr", cmd_qr, "QR code pour se connecter (terminal, ou PNG avec --png)",
            partage="optionnel")
    s.add_argument("--png", action="store_true")
    s = cmd("canaux", cmd_canaux, "canaux sur lesquels la carte peut émettre")
    s.add_argument("--json", action="store_true")
    cmd("verifier", cmd_verifier, "vérifie que tout est en place")
    cmd("lancer", cmd_lancer, "réservé au service antenne@<partage>", partage="requis")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = analyseur()
    a = ap.parse_args(argv)
    if not getattr(a, "fonction", None):
        a = ap.parse_args(["liste"])
    try:
        return a.fonction(a)
    except ERREURS as e:
        print(f"antenne : {e}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 1
