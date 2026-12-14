import json
import os
import tempfile
import unittest

from antenne import materiel, connexion as station
from antenne.materiel import Carte, Interface
from antenne.connexion import Point

from .test_materiel import lire

LISTE = (
    "ZAGO-TECH:78\\:18\\:EC\\:A8\\:4C\\:6D:5680 MHz:97\n"
    "ZAGO-TECH:78\\:18\\:EC\\:A8\\:4C\\:64:2462 MHz:83\n"
    "ZAGO-TECH:78\\:18\\:EC\\:AE\\:7D\\:84:2412 MHz:62\n"
    "ZAGO-TECH:78\\:18\\:EC\\:AE\\:7D\\:8D:5180 MHz:55\n"
    "Voisin\\:2:11\\:22\\:33\\:44\\:55\\:66:2437 MHz:99\n"
    ":AA\\:BB\\:CC\\:DD\\:EE\\:FF:2412 MHz:40\n"
)


class Faux:
    """Remplace nmcli : note les commandes, répond selon le début de la commande."""

    def __init__(self, reponses=None):
        self.commandes = []
        self.reponses = reponses or {}

    def __call__(self, *args):
        self.commandes.append(list(args))
        for debut, sortie in self.reponses.items():
            if " ".join(args).startswith(debut):
                return sortie
        return ""


class StationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.canaux = materiel.analyser_canaux(lire("iw_phy_info.txt"))

    def carte(self, frequence, canaux_max=1):
        return Carte("phy0", True, True, canaux_max, self.canaux,
                     [Interface("wlp0s20f3", "managed", frequence, "ZAGO-TECH")])

    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.memo = os.path.join(dossier.name, "station.json")

    def test_analyse_liste(self):
        points = station.analyser_points(LISTE)
        self.assertEqual(points[0], Point("ZAGO-TECH", "78:18:EC:A8:4C:6D", 5680, 97))
        self.assertEqual(points[4], Point("Voisin:2", "11:22:33:44:55:66", 2437, 99))
        self.assertEqual(points[5].ssid, "")

    def test_a_deplacer(self):
        # Canal 36 : réception seule ; la carte n'a qu'un canal : il faut bouger
        self.assertTrue(station.a_deplacer(self.carte(5180), "auto", 0))
        # Canal permis : rien à faire, sauf si le partage veut une autre bande ou un autre canal
        self.assertFalse(station.a_deplacer(self.carte(2462), "auto", 0))
        self.assertTrue(station.a_deplacer(self.carte(5745), "2.4", 0))
        self.assertTrue(station.a_deplacer(self.carte(2462), "auto", 6))
        # Deux canaux possibles, ou PC sans Wi-Fi : la carte choisit librement
        self.assertFalse(station.a_deplacer(self.carte(5180, canaux_max=2), "auto", 0))
        self.assertFalse(station.a_deplacer(self.carte(None), "auto", 0))

    def test_choix_du_point(self):
        points = station.analyser_points(LISTE)
        permises = station.frequences_permises(self.carte(5680), "auto", 0)
        self.assertEqual(station.choisir_point(points, "ZAGO-TECH", permises).bssid,
                         "78:18:EC:A8:4C:64")  # meilleur signal parmi les canaux permis
        permises = station.frequences_permises(self.carte(5680), "auto", 1)
        self.assertEqual(station.choisir_point(points, "ZAGO-TECH", permises).frequence, 2412)
        permises = station.frequences_permises(self.carte(5680), "5", 0)
        self.assertIsNone(station.choisir_point(points, "ZAGO-TECH", permises))
        self.assertIsNone(station.choisir_point(points, "AUTRE", {2462}))

    def test_deplacer_puis_revenir(self):
        nmcli = Faux({
            "-g GENERAL.CON-UUID": "uuid-zago\n",
            "-g 802-11-wireless.bssid": "\n",
            "-t -f SSID,BSSID,FREQ,SIGNAL": LISTE,
        })
        point = station.deplacer(self.carte(5680), "auto", 0, nmcli=nmcli, memo=self.memo)
        self.assertEqual(point.frequence, 2462)
        self.assertIn(["connection", "modify", "--temporary", "uuid-zago",
                       "802-11-wireless.bssid", "78:18:EC:A8:4C:64"], nmcli.commandes)
        self.assertEqual(nmcli.commandes[-1][-4:], ["up", "uuid-zago", "ifname", "wlp0s20f3"])
        with open(self.memo) as f:
            self.assertEqual(json.load(f), {"interface": "wlp0s20f3", "uuid": "uuid-zago",
                                            "bssid": ""})

        nmcli = Faux({"-g GENERAL.CON-UUID": "uuid-zago\n"})
        self.assertTrue(station.revenir(nmcli=nmcli, memo=self.memo))
        self.assertIn(["connection", "modify", "--temporary", "uuid-zago",
                       "802-11-wireless.bssid", ""], nmcli.commandes)
        self.assertEqual(nmcli.commandes[-1][-4:], ["up", "uuid-zago", "ifname", "wlp0s20f3"])
        self.assertFalse(os.path.exists(self.memo))
        self.assertFalse(station.revenir(nmcli=Faux(), memo=self.memo))  # rien à faire

    def test_revenir_sur_un_autre_reseau(self):
        # Le PC a changé de réseau entre-temps : on rend le réglage sans le reconnecter
        with open(self.memo, "w") as f:
            json.dump({"interface": "wlp0s20f3", "uuid": "uuid-zago", "bssid": ""}, f)
        nmcli = Faux({"-g GENERAL.CON-UUID": "uuid-maison\n"})
        station.revenir(nmcli=nmcli, memo=self.memo)
        self.assertFalse(any("up" in c for c in nmcli.commandes))

    def test_aucun_point_permis(self):
        nmcli = Faux({"-g GENERAL.CON-UUID": "uuid-zago\n",
                      "-t -f SSID,BSSID,FREQ,SIGNAL": LISTE.splitlines()[0] + "\n"})
        self.assertIsNone(station.deplacer(self.carte(5680), "auto", 0, nmcli=nmcli,
                                           memo=self.memo))
        self.assertFalse(any("modify" in c for c in nmcli.commandes))
        self.assertFalse(os.path.exists(self.memo))


class MessageTest(unittest.TestCase):
    def test_message_canal_interdit(self):
        canaux = materiel.analyser_canaux(lire("iw_phy_info.txt"))
        carte = Carte("phy0", True, True, 1, canaux,
                      [Interface("wlp0s20f3", "managed", 5180, "ZAGO-TECH")])
        with self.assertRaisesRegex(materiel.ErreurMateriel, "canal 36.*2,4 GHz"):
            materiel.choisir_canal(carte)
        carte.interfaces[0].frequence = 5745
        with self.assertRaisesRegex(materiel.ErreurMateriel, "en 5 GHz.*bande automatique"):
            materiel.choisir_canal(carte, "2.4")


if __name__ == "__main__":
    unittest.main()
