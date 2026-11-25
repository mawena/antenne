import unittest

from antenne import appareils

STATIONS = """Station AA:bb:cc:dd:ee:01 (on antenne0)
	inactive time:	120 ms
	signal:  	-45 [-45, -47] dBm
	connected time:	300 seconds
Station aa:bb:cc:dd:ee:02 (on antenne0)
	connected time:	10 seconds
"""
BAUX = """1795600000 aa:bb:cc:dd:ee:01 10.77.0.23 Pixel-8 01:aa:bb:cc:dd:ee:01
1795600000 aa:bb:cc:dd:ee:03 10.77.0.24 * *
"""


class AppareilsTest(unittest.TestCase):
    def test_fusion_stable(self):
        st = appareils.analyser_stations(STATIONS)
        self.assertEqual(st["aa:bb:cc:dd:ee:01"], {"connecte": 300, "signal": -45})
        baux = appareils.analyser_baux(BAUX)
        self.assertEqual(baux["aa:bb:cc:dd:ee:03"], {"ip": "10.77.0.24", "nom": ""})
        debuts = {}
        liste = appareils.fusionner(st, baux, debuts, maintenant=1000)
        self.assertEqual(liste, [
            {"mac": "aa:bb:cc:dd:ee:01", "ip": "10.77.0.23", "nom": "Pixel-8", "depuis": 700},
            {"mac": "aa:bb:cc:dd:ee:02", "ip": "", "nom": "", "depuis": 990}])
        # Une seconde plus tard, rien ne bouge (l'état n'est pas réécrit pour rien)
        st["aa:bb:cc:dd:ee:01"]["connecte"] = 302
        self.assertEqual(appareils.fusionner(st, baux, debuts, maintenant=1001), liste)
        del st["aa:bb:cc:dd:ee:02"]
        self.assertEqual(len(appareils.fusionner(st, baux, debuts, maintenant=1002)), 1)
        self.assertNotIn("aa:bb:cc:dd:ee:02", debuts)

    def test_mac(self):
        self.assertEqual(appareils.valider_mac("AA-BB-CC-DD-EE-FF"), "aa:bb:cc:dd:ee:ff")
        for mauvaise in ("", "aa:bb", "zz:bb:cc:dd:ee:ff", "aa:bb:cc:dd:ee:ff;reboot"):
            with self.subTest(mac=mauvaise), self.assertRaises(ValueError):
                appareils.valider_mac(mauvaise)
