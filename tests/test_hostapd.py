import unittest

from antenne import hostapd
from antenne.materiel import Canal
from antenne.profils import ErreurProfil, Partage

C6 = Canal(2437, 6, "2.4", True)
C149 = Canal(5745, 149, "5", True)


def conf(partage, mdp="motdepasse1", canal=C6):
    return hostapd.configuration(partage, mdp, canal, "antenne0", "/run/antenne/hostapd")


class HostapdTest(unittest.TestCase):
    def test_wpa2(self):
        texte = conf(Partage(id="a", nom="Café ;="))
        self.assertIn("ssid2=" + "Café ;=".encode().hex() + "\n", texte)
        for ligne in ("hw_mode=g", "channel=6", "wpa=2", "wpa_key_mgmt=WPA-PSK",
                      "wpa_passphrase=motdepasse1", "ignore_broadcast_ssid=0", "ap_isolate=0"):
            self.assertIn(ligne + "\n", texte)
        self.assertNotIn("max_num_sta", texte)

    def test_wpa3_ouvert_options(self):
        p = Partage(id="a", nom="A", securite="wpa3", masque=True, isolation=True, max_appareils=4)
        texte = conf(p, canal=C149)
        for ligne in ("hw_mode=a", "channel=149", "wpa_key_mgmt=SAE", "ieee80211w=2",
                      "sae_password=motdepasse1", "ignore_broadcast_ssid=1", "ap_isolate=1",
                      "max_num_sta=4"):
            self.assertIn(ligne + "\n", texte)
        self.assertNotIn("wpa_passphrase", texte)
        mixte = conf(Partage(id="a", nom="A", securite="wpa2-wpa3"))
        self.assertIn("wpa_key_mgmt=WPA-PSK SAE\n", mixte)
        self.assertIn("ieee80211w=1\n", mixte)
        ouvert = conf(Partage(id="a", nom="A", securite="ouvert"), mdp="")
        self.assertNotIn("wpa", ouvert.replace("wmm_enabled", ""))

    def test_injection_refusee(self):
        with self.assertRaises(ErreurProfil):
            conf(Partage(id="a", nom="A"), mdp="motdepasse1\nctrl_interface=/tmp")

    def test_qr(self):
        p = Partage(id="a", nom='Mon;Ré:seau"')
        self.assertEqual(hostapd.chaine_qr(p, "a,b\\c;d"),
                         r'WIFI:T:WPA;S:Mon\;Ré\:seau\";P:a\,b\\c\;d;;')
        p.securite, p.masque = "ouvert", True
        self.assertEqual(hostapd.chaine_qr(p, ""), r'WIFI:T:nopass;S:Mon\;Ré\:seau\";H:true;;')
        p.securite = "wpa3"
        self.assertTrue(hostapd.chaine_qr(p, "motdepasse").startswith("WIFI:T:SAE;S:"))
