import ipaddress
import unittest

from antenne import reseau
from antenne.reseau import ErreurReseau


class ReseauTest(unittest.TestCase):
    def test_mac_derivee(self):
        self.assertEqual(reseau.mac_derivee("8c:e9:ee:9f:81:25"), "8e:e9:ee:9f:81:24")
        self.assertEqual(reseau.mac_derivee("02:00:00:00:00:00"), "02:00:00:00:00:01")
        self.assertEqual(reseau.mac_derivee("01:00:00:00:00:00"), "02:00:00:00:00:01")

    def test_plage_dhcp(self):
        self.assertEqual(reseau.plage_dhcp("10.77.0.1/24"),
                         ("10.77.0.10", "10.77.0.254", "255.255.255.0"))
        self.assertEqual(reseau.plage_dhcp("10.77.0.254/24")[:2], ("10.77.0.10", "10.77.0.253"))
        self.assertEqual(reseau.plage_dhcp("192.168.9.1/28")[:2], ("192.168.9.2", "192.168.9.14"))
        self.assertEqual(reseau.plage_dhcp("10.0.0.200/24")[:2], ("10.0.0.10", "10.0.0.199"))

    def test_conflit(self):
        occupes = [("wlp0s20f3", ipaddress.ip_network("10.228.2.0/25")),
                   ("docker0", ipaddress.ip_network("172.17.0.0/16"))]
        reseau.verifier_conflit("10.77.0.1/24", occupes)
        with self.assertRaises(ErreurReseau):
            reseau.verifier_conflit("172.17.5.1/24", occupes)
        with self.assertRaises(ErreurReseau):
            reseau.verifier_conflit("10.228.0.1/16", occupes)

    def test_dns(self):
        self.assertEqual(reseau.dns_automatiques(["10.228.50.12"]), ["1.1.1.1", "10.228.50.12"])
        self.assertEqual(reseau.dns_automatiques(["1.1.1.1", "a", "b", "c"])[:1], ["1.1.1.1"])
        self.assertEqual(len(reseau.dns_automatiques(["9.9.9.9", "8.8.8.8", "8.8.4.4"])), 3)

    def test_regles(self):
        r = reseau.regles("10.77.0.1/24")
        self.assertEqual(r[0][:4], ["-t", "nat", "-I", "POSTROUTING"])
        self.assertIn("10.77.0.0/24", r[0])
        self.assertTrue(all("antenne" in regle for regle in r))
        sortie = ("-P FORWARD DROP\n"
                  "-A FORWARD -i antenne0 -m comment --comment antenne -j ACCEPT\n"
                  "-A FORWARD -j DOCKER-USER\n"
                  "-A FORWARD -i x -m comment --comment antenne-autre -j ACCEPT\n"
                  "-A INPUT -i antenne0 -p udp -m udp --dport 67 -m comment --comment antenne -j ACCEPT\n")
        self.assertEqual(reseau.regles_a_retirer(sortie, "filter"), [
            ["-D", "FORWARD", "-i", "antenne0", "-m", "comment", "--comment", "antenne", "-j",
             "ACCEPT"],
            ["-D", "INPUT", "-i", "antenne0", "-p", "udp", "-m", "udp", "--dport", "67", "-m",
             "comment", "--comment", "antenne", "-j", "ACCEPT"]])
        nat = "-A POSTROUTING -s 10.77.0.0/24 ! -o antenne0 -m comment --comment antenne -j MASQUERADE\n"
        self.assertEqual(reseau.regles_a_retirer(nat, "nat")[0][:3], ["-t", "nat", "-D"])
