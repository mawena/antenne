"""Partages enregistrés : lecture, validation stricte, écriture.

Un partage vit dans deux fichiers :
- ``<ETC>/partages/<id>.conf`` : réglages, sans secret, lisible par tous (l'extension le lit) ;
- ``<ETC>/secrets/<id>`` : mot de passe, lisible par root seulement.

Tout ce qui arrive ici peut venir d'un utilisateur non root (par pkexec) : chaque valeur est
validée avant d'être écrite, puis de nouveau avant d'être utilisée dans la configuration de
hostapd.
"""

from __future__ import annotations

import configparser
import ipaddress
import os
import re
import secrets
import tempfile
import unicodedata
from dataclasses import asdict, dataclass, field

ETC = os.environ.get("ANTENNE_ETC", "/etc/antenne")
VAR = os.environ.get("ANTENNE_VAR", "/var/lib/antenne")

SECURITES = ("wpa2", "wpa2-wpa3", "wpa3", "ouvert")
BANDES = ("auto", "2.4", "5")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
ALPHABET_MDP = "abcdefghjkmnpqrstuvwxyz23456789"  # sans l, i, o, 0, 1 : se dicte sans erreur


class ErreurProfil(ValueError):
    """Valeur refusée ou partage introuvable (message en français, montré tel quel)."""


@dataclass
class Partage:
    id: str
    nom: str
    securite: str = "wpa2"
    masque: bool = False
    bande: str = "auto"
    canal: int = 0  # 0 : automatique
    max_appareils: int = 0  # 0 : pas de limite
    isolation: bool = False
    adresse: str = "10.77.0.1/24"
    dns: list[str] = field(default_factory=list)  # vide : automatique
    arret_auto: int = 0  # minutes sans appareil avant l'arrêt ; 0 : jamais

    def valider(self) -> "Partage":
        if not ID_RE.match(self.id):
            raise ErreurProfil(f"identifiant de partage invalide : {self.id!r}")
        valider_nom(self.nom)
        if self.securite not in SECURITES:
            raise ErreurProfil(f"sécurité inconnue : {self.securite!r} ({', '.join(SECURITES)})")
        if self.bande not in BANDES:
            raise ErreurProfil(f"bande inconnue : {self.bande!r} ({', '.join(BANDES)})")
        if not isinstance(self.canal, int) or not 0 <= self.canal <= 196:
            raise ErreurProfil(f"canal invalide : {self.canal!r}")
        if self.canal and self.bande != "auto" and bande_du_canal(self.canal) != self.bande:
            raise ErreurProfil(f"le canal {self.canal} n'est pas dans la bande {self.bande} GHz")
        if not isinstance(self.max_appareils, int) or not 0 <= self.max_appareils <= 2007:
            raise ErreurProfil("nombre maximum d'appareils entre 0 (pas de limite) et 2007")
        if not isinstance(self.arret_auto, int) or not 0 <= self.arret_auto <= 1440:
            raise ErreurProfil("arrêt automatique entre 0 (jamais) et 1440 minutes")
        for nom in ("masque", "isolation"):
            if not isinstance(getattr(self, nom), bool):
                raise ErreurProfil(f"{nom} : oui ou non")
        valider_adresse(self.adresse)
        self.dns = [valider_dns(d) for d in self.dns]
        if len(self.dns) > 3:
            raise ErreurProfil("trois serveurs DNS au plus")
        return self

    def en_dict(self) -> dict:
        return asdict(self)


def bande_du_canal(canal: int) -> str:
    return "2.4" if 1 <= canal <= 14 else "5"


def valider_nom(nom: str) -> str:
    if not isinstance(nom, str) or not nom:
        raise ErreurProfil("le nom du réseau est vide")
    if len(nom.encode("utf-8")) > 32:
        raise ErreurProfil("nom du réseau trop long (32 octets au plus)")
    if nom != nom.strip():
        raise ErreurProfil("le nom du réseau ne doit pas commencer ni finir par une espace")
    if any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in nom):
        raise ErreurProfil("le nom du réseau contient un caractère de contrôle")
    return nom


def valider_mot_de_passe(mdp: str, securite: str) -> str:
    if securite == "ouvert":
        return mdp or ""
    if not isinstance(mdp, str) or not 8 <= len(mdp) <= 63:
        raise ErreurProfil("le mot de passe doit faire de 8 à 63 caractères")
    if any(not 0x20 <= ord(c) <= 0x7E for c in mdp):
        raise ErreurProfil("le mot de passe ne doit contenir que des caractères ASCII imprimables "
                           "(sans accent)")
    if mdp != mdp.strip():
        raise ErreurProfil("le mot de passe ne doit pas commencer ni finir par une espace")
    return mdp


def valider_adresse(adresse: str) -> ipaddress.IPv4Interface:
    try:
        itf = ipaddress.ip_interface(adresse)
    except ValueError:
        raise ErreurProfil(f"adresse invalide : {adresse!r} (exemple : 10.77.0.1/24)") from None
    if not isinstance(itf, ipaddress.IPv4Interface):
        raise ErreurProfil("l'adresse du partage doit être une adresse IPv4")
    if not 16 <= itf.network.prefixlen <= 28:
        raise ErreurProfil("le masque du partage doit aller de /16 à /28")
    if not itf.network.is_private or itf.ip in (itf.network.network_address,
                                                 itf.network.broadcast_address):
        raise ErreurProfil(f"{adresse} n'est pas une adresse privée utilisable "
                           "(10.x, 172.16-31.x ou 192.168.x)")
    return itf


def valider_dns(dns: str) -> str:
    try:
        ip = ipaddress.ip_address(dns.strip())
    except (ValueError, AttributeError):
        raise ErreurProfil(f"serveur DNS invalide : {dns!r}") from None
    if ip.version != 4 or ip.is_loopback or ip.is_unspecified or ip.is_multicast:
        raise ErreurProfil(f"serveur DNS inutilisable par les appareils : {dns}")
    return str(ip)


# --- Conversion depuis du texte (ligne de commande) ou du JSON (extension) ---------------------

def _booleen(valeur) -> bool:
    if isinstance(valeur, bool):
        return valeur
    v = str(valeur).strip().lower()
    if v in ("oui", "o", "yes", "y", "vrai", "true", "1", "on"):
        return True
    if v in ("non", "n", "no", "faux", "false", "0", "off"):
        return False
    raise ErreurProfil(f"oui ou non attendu, pas {valeur!r}")


def _entier(valeur, nom: str) -> int:
    if isinstance(valeur, bool):
        raise ErreurProfil(f"{nom} : nombre entier attendu")
    if isinstance(valeur, int):
        return valeur
    v = str(valeur).strip().lower()
    if nom == "canal" and v in ("auto", "automatique", ""):
        return 0
    try:
        return int(v)
    except ValueError:
        raise ErreurProfil(f"{nom} : nombre entier attendu, pas {valeur!r}") from None


def _liste_dns(valeur) -> list[str]:
    if isinstance(valeur, list):
        return [str(v) for v in valeur]
    v = str(valeur).strip()
    if v.lower() in ("", "auto", "automatique"):
        return []
    return [x for x in re.split(r"[,\s]+", v) if x]


CLES = {
    "nom": str, "securite": str, "masque": _booleen, "bande": str,
    "canal": lambda v: _entier(v, "canal"),
    "max_appareils": lambda v: _entier(v, "max_appareils"),
    "isolation": _booleen, "adresse": str, "dns": _liste_dns,
    "arret_auto": lambda v: _entier(v, "arret_auto"),
}


def appliquer(partage: Partage, valeurs: dict) -> Partage:
    """Applique des valeurs (texte ou JSON) à un partage, puis le valide."""
    for cle, valeur in valeurs.items():
        cle = cle.replace("-", "_")
        if cle not in CLES:
            raise ErreurProfil(f"réglage inconnu : {cle} (connus : {', '.join(CLES)})")
        conv = CLES[cle]
        valeur = conv(valeur)
        if cle in ("securite", "bande"):
            valeur = valeur.strip().lower().replace(",", ".")
        setattr(partage, cle, valeur)
    return partage.valider()


# --- Fichiers ----------------------------------------------------------------------------------

def _dossier_partages() -> str:
    return os.path.join(ETC, "partages")


def _dossier_secrets() -> str:
    return os.path.join(ETC, "secrets")


def _chemin(id_: str) -> str:
    if not ID_RE.match(id_ or ""):
        raise ErreurProfil(f"identifiant de partage invalide : {id_!r}")
    return os.path.join(_dossier_partages(), id_ + ".conf")


def existe(id_: str) -> bool:
    return os.path.exists(_chemin(id_))


def charger(id_: str) -> Partage:
    chemin = _chemin(id_)
    lecteur = configparser.ConfigParser(interpolation=None)
    try:
        with open(chemin, encoding="utf-8") as f:
            lecteur.read_file(f)
    except FileNotFoundError:
        raise ErreurProfil(f"partage inconnu : {id_}") from None
    if not lecteur.has_section("partage"):
        raise ErreurProfil(f"{chemin} : section [partage] absente")
    partage = Partage(id=id_, nom=lecteur.get("partage", "nom", fallback=""))
    valeurs = {k: v for k, v in lecteur.items("partage") if k != "nom"}
    return appliquer(partage, valeurs)


def charger_secret(id_: str) -> str:
    _chemin(id_)  # valide l'identifiant
    try:
        with open(os.path.join(_dossier_secrets(), id_), encoding="utf-8") as f:
            return f.read().rstrip("\n")
    except FileNotFoundError:
        return ""


def lister() -> list[Partage]:
    try:
        noms = sorted(os.listdir(_dossier_partages()))
    except FileNotFoundError:
        return []
    partages = []
    for nom in noms:
        if nom.endswith(".conf") and ID_RE.match(nom[:-5]):
            try:
                partages.append(charger(nom[:-5]))
            except ErreurProfil:
                continue  # un fichier abîmé ne doit pas cacher les autres
    return sorted(partages, key=lambda p: p.nom.lower())


def _ecrire(chemin: str, contenu: str, mode: int) -> None:
    dossier = os.path.dirname(chemin)
    fd, tmp = tempfile.mkstemp(dir=dossier, prefix=".antenne-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(contenu)
        os.chmod(tmp, mode)
        os.replace(tmp, chemin)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def enregistrer(partage: Partage, mot_de_passe: str | None = None) -> None:
    """Écrit le partage ; ``mot_de_passe`` None garde le mot de passe enregistré."""
    partage.valider()
    if mot_de_passe is None:
        mot_de_passe = charger_secret(partage.id) if existe(partage.id) else ""
    valider_mot_de_passe(mot_de_passe, partage.securite)
    os.makedirs(_dossier_partages(), mode=0o755, exist_ok=True)
    os.makedirs(_dossier_secrets(), mode=0o700, exist_ok=True)
    os.chmod(_dossier_secrets(), 0o700)
    oui_non = {True: "oui", False: "non"}
    lignes = [
        "# Partage Antenne. Modifiable par « antenne modifier » ou la fenêtre de réglages.",
        "[partage]",
        f"nom = {partage.nom}",
        f"securite = {partage.securite}",
        f"masque = {oui_non[partage.masque]}",
        f"bande = {partage.bande}",
        f"canal = {partage.canal or 'auto'}",
        f"max_appareils = {partage.max_appareils}",
        f"isolation = {oui_non[partage.isolation]}",
        f"adresse = {partage.adresse}",
        f"dns = {', '.join(partage.dns) or 'auto'}",
        f"arret_auto = {partage.arret_auto}",
    ]
    _ecrire(os.path.join(_dossier_secrets(), partage.id), mot_de_passe + "\n", 0o600)
    _ecrire(_chemin(partage.id), "\n".join(lignes) + "\n", 0o644)


def supprimer(id_: str) -> None:
    chemin = _chemin(id_)
    if not os.path.exists(chemin):
        raise ErreurProfil(f"partage inconnu : {id_}")
    os.unlink(chemin)
    try:
        os.unlink(os.path.join(_dossier_secrets(), id_))
    except FileNotFoundError:
        pass
    if lire_dernier() == id_:
        os.unlink(os.path.join(VAR, "dernier"))


def nouvel_id(nom: str, existants: set[str] | None = None) -> str:
    """Identifiant lisible tiré du nom (« Mawena Land » → « mawena-land »), unique."""
    existants = existants if existants is not None else {p.id for p in lister()}
    ascii_ = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-")[:24].strip("-") or "partage"
    candidat, n = base, 2
    while candidat in existants:
        candidat, n = f"{base}-{n}", n + 1
    return candidat


def generer_mot_de_passe(longueur: int = 12) -> str:
    return "".join(secrets.choice(ALPHABET_MDP) for _ in range(longueur))


def lire_dernier() -> str | None:
    try:
        with open(os.path.join(VAR, "dernier"), encoding="utf-8") as f:
            id_ = f.read().strip()
    except FileNotFoundError:
        return None
    return id_ if ID_RE.match(id_) else None


def ecrire_dernier(id_: str) -> None:
    os.makedirs(VAR, mode=0o755, exist_ok=True)
    _ecrire(os.path.join(VAR, "dernier"), id_ + "\n", 0o644)
