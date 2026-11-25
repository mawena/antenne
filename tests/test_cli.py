import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from antenne import cli, profils
from antenne.cli import ErreurCommande


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.anciens = profils.ETC, profils.VAR
        profils.ETC = os.path.join(self.tmp.name, "etc")
        profils.VAR = os.path.join(self.tmp.name, "var")
        self.patchs = [mock.patch.object(cli, "ids_actifs", return_value=[]),
                       mock.patch.object(cli, "exiger_root"),
                       mock.patch.object(cli, "systemctl")]
        for p in self.patchs:
            p.start()

    def tearDown(self):
        for p in self.patchs:
            p.stop()
        profils.ETC, profils.VAR = self.anciens
        self.tmp.cleanup()

    def lancer(self, *args, entree=""):
        sortie = io.StringIO()
        with redirect_stdout(sortie), mock.patch("sys.stdin", io.StringIO(entree)):
            code = cli.main(list(args))
        return code, sortie.getvalue()

    def test_mot_de_passe_jamais_en_argument(self):
        with self.assertRaises(ErreurCommande):
            cli.reglages_cle_valeur(["mot_de_passe=secret123"])
        self.assertEqual(cli.reglages_cle_valeur(["canal=6", "dns=a=b"]),
                         {"canal": "6", "dns": "a=b"})

    def test_creer_modifier_liste(self):
        code, sortie = self.lancer("creer", "Mawena Land", "canal=11")
        self.assertEqual(code, 0)
        self.assertIn("mawena-land", sortie)
        self.assertEqual(self.lancer("modifier", "mawena-land", "masque=oui")[0], 0)
        _, sortie = self.lancer("liste", "--json")
        donnees = json.loads(sortie)
        self.assertEqual(donnees["partages"][0]["canal"], 11)
        self.assertTrue(donnees["partages"][0]["masque"])
        self.assertNotIn("mot_de_passe", donnees["partages"][0])
        _, sortie = self.lancer("liste", "--json", "--secrets")
        self.assertEqual(len(json.loads(sortie)["partages"][0]["mot_de_passe"]), 12)

    def test_enregistrer_json(self):
        code, sortie = self.lancer("enregistrer", entree=json.dumps(
            {"nom": "Invités", "mot_de_passe": "bienvenue!", "isolation": True, "canal": 0}))
        self.assertEqual(code, 0)
        p = json.loads(sortie)
        self.assertEqual((p["id"], p["isolation"]), ("invites", True))
        self.assertEqual(profils.charger_secret("invites"), "bienvenue!")
        code, _ = self.lancer("enregistrer", "invites", entree=json.dumps({"bande": "5"}))
        self.assertEqual(code, 0)
        self.assertEqual(profils.charger_secret("invites"), "bienvenue!")
        code, _ = self.lancer("enregistrer", "invites", entree=json.dumps({"mot_de_passe": "court"}))
        self.assertEqual(code, 1)
