import os
import stat
import tempfile
import unittest

from antenne import profils
from antenne.profils import ErreurProfil, Partage


class ProfilsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.anciens = profils.ETC, profils.VAR
        profils.ETC = os.path.join(self.tmp.name, "etc")
        profils.VAR = os.path.join(self.tmp.name, "var")

    def tearDown(self):
        profils.ETC, profils.VAR = self.anciens
        self.tmp.cleanup()

    def test_aller_retour_et_droits(self):
        p = profils.appliquer(Partage(id="mawena-land", nom="Mawena Land ;#%"), {
            "securite": "WPA2-WPA3", "masque": "oui", "bande": "2,4", "canal": "6",
            "max_appareils": "5", "isolation": "non", "adresse": "192.168.50.1/24",
            "dns": "9.9.9.9, 1.1.1.1", "arret_auto": "30"})
        profils.enregistrer(p, "motdepasse123")
        relu = profils.charger("mawena-land")
        self.assertEqual(relu, p)
        self.assertEqual(profils.charger_secret("mawena-land"), "motdepasse123")
        secret = os.path.join(profils.ETC, "secrets", "mawena-land")
        self.assertEqual(stat.S_IMODE(os.stat(secret).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(secret)).st_mode), 0o700)
        with open(os.path.join(profils.ETC, "partages", "mawena-land.conf")) as f:
            self.assertNotIn("motdepasse123", f.read())

    def test_mot_de_passe_garde_si_absent(self):
        p = Partage(id="a", nom="A")
        profils.enregistrer(p, "premier-mdp")
        p.canal = 11
        profils.enregistrer(p)
        self.assertEqual(profils.charger_secret("a"), "premier-mdp")

    def test_refus(self):
        mauvais = [
            {"nom": "x" * 33}, {"nom": " espace"}, {"nom": "a\nb"}, {"securite": "wep"},
            {"bande": "6"}, {"canal": "300"}, {"bande": "5", "canal": "6"},
            {"adresse": "8.8.8.1/24"}, {"adresse": "10.0.0.0/24"}, {"adresse": "10.0.0.1/30"},
            {"dns": "127.0.0.1"}, {"dns": "1.1.1.1 2.2.2.2 3.3.3.3 4.4.4.4"},
            {"masque": "peut-etre"}, {"inconnu": "1"}, {"arret_auto": "-1"},
        ]
        for valeurs in mauvais:
            with self.subTest(valeurs=valeurs), self.assertRaises(ErreurProfil):
                profils.appliquer(Partage(id="a", nom="A"), valeurs)
        for mdp in ("court", "x" * 64, "accentué-é-motdepasse", " espace-devant", "a\nbcdefghi"):
            with self.subTest(mdp=mdp), self.assertRaises(ErreurProfil):
                profils.valider_mot_de_passe(mdp, "wpa2")
        self.assertEqual(profils.valider_mot_de_passe("", "ouvert"), "")
        with self.assertRaises(ErreurProfil):
            profils.charger("../etc/passwd")

    def test_ids_et_mot_de_passe_genere(self):
        self.assertEqual(profils.nouvel_id("Mawena Land", set()), "mawena-land")
        self.assertEqual(profils.nouvel_id("Mawena Land", {"mawena-land"}), "mawena-land-2")
        self.assertEqual(profils.nouvel_id("Café Élysée !", set()), "cafe-elysee")
        self.assertEqual(profils.nouvel_id("🙂", set()), "partage")
        mdp = profils.generer_mot_de_passe()
        self.assertEqual(len(mdp), 12)
        profils.valider_mot_de_passe(mdp, "wpa2")

    def test_liste_suppression_dernier(self):
        for nom in ("Zèbre", "abeille"):
            profils.enregistrer(Partage(id=profils.nouvel_id(nom), nom=nom), "motdepasse1")
        self.assertEqual([p.nom for p in profils.lister()], ["abeille", "Zèbre"])
        profils.ecrire_dernier("zebre")
        self.assertEqual(profils.lire_dernier(), "zebre")
        profils.supprimer("zebre")
        self.assertIsNone(profils.lire_dernier())
        self.assertEqual([p.id for p in profils.lister()], ["abeille"])
        with self.assertRaises(ErreurProfil):
            profils.supprimer("zebre")
