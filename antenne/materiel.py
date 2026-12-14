"""Carte Wi-Fi : interfaces, combinaisons station + point d'accès, canaux permis, choix du canal.

Les fonctions ``analyser_*`` travaillent sur le texte de ``iw`` (testables sans carte) ; seules
``detecter`` et ``occupation`` lancent des commandes.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field


class ErreurMateriel(RuntimeError):
    """La carte ne permet pas ce qui est demandé (message en français, montré tel quel)."""


@dataclass
class Canal:
    frequence: int
    numero: int
    bande: str  # "2.4", "5" ou "6"
    emission: bool  # émission libre : ni désactivé, ni « no IR », ni radar


@dataclass
class Interface:
    nom: str
    type: str
    frequence: int | None = None
    ssid: str | None = None


@dataclass
class Carte:
    phy: str
    point_acces: bool  # la carte sait faire un point d'accès
    simultane: bool  # station + point d'accès en même temps
    canaux_max: int  # nombre de canaux différents utilisables en même temps
    canaux: list[Canal] = field(default_factory=list)
    interfaces: list[Interface] = field(default_factory=list)

    @property
    def station(self) -> Interface | None:
        for itf in self.interfaces:
            if itf.type == "managed":
                return itf
        return None


def bande_de(frequence: int) -> str | None:
    if 2400 <= frequence < 2500:
        return "2.4"
    if 5150 <= frequence < 5925:
        return "5"
    if 5925 <= frequence <= 7125:
        return "6"
    return None


FREQ_RE = re.compile(r"^\s*\* (\d+)(?:\.\d+)? MHz \[(\d+)\](.*)$")


def analyser_canaux(texte: str) -> list[Canal]:
    canaux = []
    for ligne in texte.splitlines():
        m = FREQ_RE.match(ligne)
        if not m:
            continue
        frequence, numero, reste = int(m.group(1)), int(m.group(2)), m.group(3).lower()
        bande = bande_de(frequence)
        if bande is None:
            continue
        libre = not any(mot in reste for mot in ("disabled", "no ir", "radar", "no-ir"))
        canaux.append(Canal(frequence, numero, bande, libre))
    return canaux


def analyser_modes(texte: str) -> set[str]:
    """Modes de « Supported interface modes »."""
    modes, dedans = set(), False
    for ligne in texte.splitlines():
        if "Supported interface modes" in ligne:
            dedans = True
            continue
        if dedans:
            m = re.match(r"^\s+\* (\S+)", ligne)
            if not m:
                break
            modes.add(m.group(1))
    return modes


def analyser_combinaisons(texte: str) -> list[dict]:
    """Combinaisons d'interfaces : [{"groupes": [(set(types), max)], "total": n, "canaux": n}]."""
    lignes = texte.splitlines()
    try:
        debut = next(i for i, l in enumerate(lignes) if "valid interface combinations" in l)
    except StopIteration:
        return []
    bloc = []
    for ligne in lignes[debut + 1:]:
        if re.match(r"^\t?\S", ligne):  # retour au niveau d'une rubrique
            break
        bloc.append(ligne.strip())
    combinaisons = []
    for morceau in " ".join(bloc).split("* ")[1:]:
        groupes = [({t.strip() for t in types.split(",")}, int(n))
                   for types, n in re.findall(r"#\{\s*([^}]*)\}\s*<=\s*(\d+)", morceau)]
        total = re.search(r"total <= (\d+)", morceau)
        nb_canaux = re.search(r"#channels <= (\d+)", morceau)
        combinaisons.append({
            "groupes": groupes,
            "total": int(total.group(1)) if total else 1,
            "canaux": int(nb_canaux.group(1)) if nb_canaux else 1,
        })
    return combinaisons


def simultane(combinaisons: list[dict]) -> tuple[bool, int]:
    """La carte accepte-t-elle une station et un point d'accès ensemble ? (oui/non, nb de canaux)"""
    meilleur = 0
    for combi in combinaisons:
        if combi["total"] < 2:
            continue
        station = [g for g in combi["groupes"] if "managed" in g[0]]
        acces = [g for g in combi["groupes"] if "AP" in g[0]]
        if not station or not acces:
            continue
        if station[0] is acces[0] and station[0][1] < 2:
            continue
        meilleur = max(meilleur, combi["canaux"])
    return meilleur > 0, meilleur


def analyser_iw_dev(texte: str) -> dict[str, list[Interface]]:
    """Interfaces de ``iw dev``, rangées par phy (« phy0 »)."""
    resultat: dict[str, list[Interface]] = {}
    phy, courante = None, None
    for ligne in texte.splitlines():
        m = re.match(r"^phy#(\d+)", ligne)
        if m:
            phy = f"phy{m.group(1)}"
            resultat.setdefault(phy, [])
            courante = None
            continue
        m = re.match(r"^\s+Interface (\S+)", ligne)
        if m and phy:
            courante = Interface(m.group(1), "")
            resultat[phy].append(courante)
            continue
        if re.match(r"^\s+Unnamed", ligne):
            courante = None
            continue
        if courante is None:
            continue
        m = re.match(r"^\s+type (.+)$", ligne)
        if m:
            courante.type = m.group(1).strip()
        m = re.match(r"^\s+channel \d+ \((\d+) MHz\)", ligne)
        if m:
            courante.frequence = int(m.group(1))
        m = re.match(r"^\s+ssid (.+)$", ligne)
        if m:
            courante.ssid = m.group(1)
    return resultat


def _iw(*args: str) -> str:
    try:
        return subprocess.run(["iw", *args], capture_output=True, text=True, check=True).stdout
    except FileNotFoundError:
        raise ErreurMateriel("la commande iw est absente (paquet iw)") from None
    except subprocess.CalledProcessError as e:
        raise ErreurMateriel(f"iw {' '.join(args)} : {e.stderr.strip() or e}") from None


def detecter(ignorer: str | None = None) -> Carte:
    """Carte Wi-Fi capable de point d'accès (``ignorer`` : notre propre interface)."""
    par_phy = analyser_iw_dev(_iw("dev"))
    if not par_phy:
        raise ErreurMateriel("aucune carte Wi-Fi trouvée")
    cartes = []
    for phy, interfaces in par_phy.items():
        info = _iw("phy", phy, "info")
        ok, nb = simultane(analyser_combinaisons(info))
        cartes.append(Carte(
            phy=phy, point_acces="AP" in analyser_modes(info), simultane=ok, canaux_max=nb or 1,
            canaux=analyser_canaux(info),
            interfaces=[i for i in interfaces if i.nom != ignorer],
        ))
    cartes.sort(key=lambda c: (not c.point_acces, not c.simultane))
    carte = cartes[0]
    if not carte.point_acces:
        raise ErreurMateriel("la carte Wi-Fi ne sait pas faire de point d'accès")
    if carte.station is None:
        raise ErreurMateriel(f"aucune interface Wi-Fi utilisable sur {carte.phy}")
    if not carte.simultane:
        raise ErreurMateriel("la carte Wi-Fi ne sait pas émettre un point d'accès tout en restant "
                             "connectée : ce cas n'est pas encore pris en charge")
    return carte


def occupation() -> dict[int, int]:
    """Nombre de réseaux voisins par fréquence (dernier balayage de NetworkManager)."""
    try:
        sortie = subprocess.run(
            ["nmcli", "-t", "-f", "FREQ", "device", "wifi", "list", "--rescan", "no"],
            capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return {}
    compte: dict[int, int] = {}
    for ligne in sortie.splitlines():
        m = re.match(r"(\d+)", ligne.strip())
        if m:
            f = int(m.group(1))
            compte[f] = compte.get(f, 0) + 1
    return compte


def canaux_permis(carte: Carte, bande: str = "auto") -> list[Canal]:
    permis = [c for c in carte.canaux if c.emission and c.bande in ("2.4", "5")]
    if bande != "auto":
        permis = [c for c in permis if c.bande == bande]
    return permis


def _connexion_bloquante(carte: Carte, nom_bande: str) -> str:
    """Message quand la carte (un seul canal) ne peut pas émettre sur le canal de sa connexion
    et qu'Antenne n'a pas trouvé de point d'accès du même réseau sur un canal permis."""
    st = carte.station
    c = next((c for c in carte.canaux if c.frequence == st.frequence), None)
    ou = f"canal {c.numero}" if c else f"{st.frequence} MHz"
    reseau = f"« {st.ssid} »" if st.ssid else "ce réseau"
    if c and c.emission and c.bande in ("2.4", "5"):
        bande_pc = {"2.4": "2,4 GHz", "5": "5 GHz"}[c.bande]
        return (f"la connexion Wi-Fi du PC est en {bande_pc} ({ou}) alors que ce partage doit "
                f"émettre en {nom_bande}, et aucun point d'accès de {reseau} n'y est : "
                "choisissez la bande automatique")
    return (f"la connexion Wi-Fi du PC est sur le {ou}, où la carte n'a pas le droit d'émettre "
            f"(canal radar ou réception seule), et aucun autre point d'accès de {reseau} n'est "
            "sur un canal permis : connectez le PC à ce réseau en 2,4 GHz, ou à un autre réseau")


def choisir_canal(carte: Carte, bande: str = "auto", canal: int = 0,
                  occupes: dict[int, int] | None = None) -> Canal:
    """Canal du point d'accès.

    - canal imposé : vérifié (permis par la carte, compatible avec la connexion du PC) ;
    - sinon le canal de la connexion Wi-Fi du PC s'il permet d'émettre (débit meilleur, la
      carte ne saute pas d'un canal à l'autre) ;
    - sinon, en 2,4 GHz (par défaut, plus compatible et de plus longue portée), le canal 1, 6
      ou 11 le moins chargé ; en 5 GHz, le canal permis le moins chargé.
    """
    occupes = occupes or {}
    permis = canaux_permis(carte, bande)
    station = carte.station.frequence if carte.station else None
    un_seul = carte.canaux_max <= 1 and station is not None
    nom_bande = {"2.4": "2,4 GHz", "5": "5 GHz"}.get(bande, "")

    if canal:
        choix = next((c for c in permis if c.numero == canal), None)
        if choix is None:
            raise ErreurMateriel(f"la carte n'a pas le droit d'émettre sur le canal {canal}"
                                 + (f" en {nom_bande}" if nom_bande else "")
                                 + " (canal interdit, réservé aux radars ou en réception seule)")
        if un_seul and choix.frequence != station:
            raise ErreurMateriel("la carte doit émettre sur le canal de sa connexion Wi-Fi : "
                                 "choisissez le canal automatique")
        return choix

    if station is not None:
        meme = next((c for c in permis if c.frequence == station), None)
        if meme is not None:
            return meme
        if un_seul:
            raise ErreurMateriel(_connexion_bloquante(carte, nom_bande))

    def moins_charge(candidats: list[Canal]) -> Canal | None:
        return min(candidats, key=lambda c: (occupes.get(c.frequence, 0), c.frequence != 2437,
                                             c.frequence), default=None)

    if bande in ("auto", "2.4"):
        en24 = [c for c in permis if c.bande == "2.4"]
        choix = moins_charge([c for c in en24 if c.numero in (1, 6, 11)]) or moins_charge(en24)
        if choix:
            return choix
    if bande in ("auto", "5"):
        choix = moins_charge([c for c in permis if c.bande == "5"])
        if choix:
            return choix
    raise ErreurMateriel("aucun canal permis en émission"
                         + (f" en {nom_bande}" if nom_bande else "") + " sur cette carte")
