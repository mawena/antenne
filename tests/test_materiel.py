import os
import unittest

from antenne import materiel
from antenne.materiel import Carte, ErreurMateriel, Interface

DONNEES = os.path.join(os.path.dirname(__file__), "donnees")


def lire(nom):
    with open(os.path.join(DONNEES, nom)) as f:
        return f.read()


class MaterielTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        info = lire("iw_phy_info.txt")
        cls.canaux = materiel.analyser_canaux(info)
        cls.combinaisons = materiel.analyser_combinaisons(info)
        cls.modes = materiel.analyser_modes(info)

    def carte(self, frequence=5180, canaux_max=2):
        return Carte("phy0", True, True, canaux_max, self.canaux,
                     [Interface("wlp0s20f3", "managed", frequence, "RESEAU-PC")])

    def canal(self, frequence):
        return next(c for c in self.canaux if c.frequence == frequence)

    def test_analyse_phy(self):
        self.assertIn("AP", self.modes)
        self.assertIn("managed", self.modes)
        self.assertEqual(materiel.simultane(self.combinaisons), (True, 2))
        self.assertTrue(self.canal(2437).emission)
        self.assertFalse(self.canal(2484).emission)  # disabled
        self.assertFalse(self.canal(5180).emission)  # no IR
        self.assertFalse(self.canal(5260).emission)  # radar
        self.assertTrue(self.canal(5745).emission)
        self.assertEqual(self.canal(6015).bande, "6")
        self.assertNotIn("6", {c.bande for c in materiel.canaux_permis(self.carte())})

    def test_combinaisons_sans_point_acces(self):
        texte = ("\tvalid interface combinations:\n"
                 "\t\t * #{ managed } <= 1, #{ P2P-device } <= 1,\n\t\t   total <= 2, #channels <= 1\n"
                 "\tHT Capability overrides:\n")
        self.assertEqual(materiel.simultane(materiel.analyser_combinaisons(texte)), (False, 0))

    def test_iw_dev(self):
        par_phy = materiel.analyser_iw_dev(lire("iw_dev.txt"))
        noms = [(i.nom, i.type, i.frequence) for i in par_phy["phy0"]]
        self.assertEqual(noms, [("ap0", "AP", 2437), ("wlp0s20f3", "managed", 5180)])

    def test_choix_automatique(self):
        # Connexion du PC sur le canal 36 (réception seule) : 2,4 GHz, canal 6 si rien n'est chargé
        self.assertEqual(materiel.choisir_canal(self.carte()).numero, 6)
        occupes = {2437: 5, 2412: 0, 2462: 2}
        self.assertEqual(materiel.choisir_canal(self.carte(), occupes=occupes).numero, 1)
        self.assertEqual(materiel.choisir_canal(self.carte(), "5").numero, 149)
        # Connexion du PC sur un canal permis : même canal
        self.assertEqual(materiel.choisir_canal(self.carte(2462)).numero, 11)
        self.assertEqual(materiel.choisir_canal(self.carte(5745), "auto").numero, 149)
        # …mais pas si la bande demandée est autre
        self.assertEqual(materiel.choisir_canal(self.carte(5745), "2.4").numero, 6)

    def test_canal_impose(self):
        self.assertEqual(materiel.choisir_canal(self.carte(), canal=11).numero, 11)
        self.assertEqual(materiel.choisir_canal(self.carte(), "5", 157).frequence, 5785)
        for bande, canal in (("auto", 36), ("auto", 14), ("2.4", 149)):
            with self.subTest(canal=canal), self.assertRaises(ErreurMateriel):
                materiel.choisir_canal(self.carte(), bande, canal)

    def test_un_seul_canal(self):
        with self.assertRaises(ErreurMateriel):
            materiel.choisir_canal(self.carte(5180, canaux_max=1))
        self.assertEqual(materiel.choisir_canal(self.carte(2412, canaux_max=1)).numero, 1)
        with self.assertRaises(ErreurMateriel):
            materiel.choisir_canal(self.carte(2412, canaux_max=1), canal=6)
