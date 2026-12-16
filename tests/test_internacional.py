import datetime
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import buscar
import ofertas


class Internacional(unittest.TestCase):
    def setUp(self):
        ejemplo = json.loads((RAIZ / "config.example.json").read_text(encoding="utf-8"))
        mercados = buscar.compilar_mercados(ejemplo["mercados"])
        cambio = patch.object(buscar, "MERCADOS", mercados)
        cambio.start()
        self.addCleanup(cambio.stop)

    def evaluar(self, lugar, texto=""):
        aviso = dict(ubicacion=lugar, texto=texto, puesto="Backend Developer", fecha="", url="https://x.org/1")
        motivo = buscar.motivo_de_rechazo(aviso, datetime.date.today(), buscar.compilar(buscar.filtros()))
        return motivo or aviso

    def test_orden(self):
        for lugar, prioridad in [("Remote LATAM", 0), ("Worldwide Remote", 0),
                                 ("Remote Canada, Argentina", 0), ("Argentina", 1), ("Remote", 2)]:
            with self.subTest(lugar=lugar):
                self.assertEqual(self.evaluar(lugar)["prioridad"], prioridad)

    def test_exclusion(self):
        self.assertEqual(self.evaluar("Remote - US only", "LATAM"), "ubicacion")
        self.assertEqual(self.evaluar("Worldwide", "x " * 900 + "Must live in the US"), "ubicacion")

    def test_modalidad_local(self):
        for lugar, modo in [("Presencial Buenos Aires", "Presencial"), ("Híbrido Córdoba", "Híbrido"), ("Híbrido CABA", "Híbrido"),
                            ("Remote Argentina", "Remoto"), ("Argentina", "Sin confirmar")]:
            with self.subTest(lugar=lugar):
                aviso = self.evaluar(lugar)
                self.assertEqual(aviso["modalidad"], modo)
                self.assertEqual(aviso["grupo"], "argentina")

    def test_exterior(self):
        for lugar in ["Madrid", "Híbrido Madrid", "On-site Berlin", "Remote Canada",
                      "São Paulo", "Remote Europe", "US only", "Australia", "Hybrid LATAM", "Córdoba, España"]:
            with self.subTest(lugar=lugar):
                self.assertEqual(self.evaluar(lugar), "ubicacion")

    def test_alcance(self):
        self.assertEqual(self.evaluar("Remote")["grupo"], "revisar")
        for lugar, texto in [("Remote LATAM", ""), ("Remote Worldwide", ""),
                             ("Remote Canada, Argentina", ""), ("Remote", "Work from Argentina"),
                             ("United States", "Fully remote from Latin America")]:
            with self.subTest(lugar=lugar):
                self.assertEqual(self.evaluar(lugar, texto)["grupo"], "internacional")
        for texto in ["This role is hybrid", "Excluding Argentina", "Must reside in Mexico", "US only", "Remote within Canada"]:
            self.assertEqual(self.evaluar("Worldwide remote", texto), "ubicacion")

    def test_historial(self):
        self.assertEqual(buscar.grupo_pendiente(dict(ubicacion="Madrid", modalidad="Híbrido")), "excluida")
        self.assertEqual(buscar.grupo_pendiente(dict(ubicacion="Remote")), "revisar")
        self.assertEqual(buscar.grupo_pendiente(dict(ubicacion="Argentina")), "argentina")

    def test_clasico(self):
        with patch.object(buscar, "MERCADOS", {}):
            self.assertEqual(self.evaluar("Madrid"), "ubicacion")

    def test_registro(self):
        filas = []
        for indice, lugar, esperado in [(1, "Berlin", "agregada"), (2, "Madrid", "agregada"),
                                        (3, "Berlín", "duplicada"), (1, "London", "duplicada")]:
            datos = dict(empresa="ACME", puesto="Developer", ubicacion=lugar, url=f"https://x.org/{indice}")
            self.assertEqual(ofertas.agregar(filas, datos)[0], esperado)
        self.assertNotEqual(ofertas.id_aviso(filas[0]["url"]), ofertas.id_aviso(filas[1]["url"]))

    def test_himalayas(self):
        with patch.object(buscar, "json_de", return_value={"jobs": [{"locationRestrictions": ["Canada"]}]}) as api:
            filas = list(buscar.desde_himalayas("react", []))
            self.assertTrue(all(f["ubicacion"] == "Canada" for f in filas))
            self.assertEqual({"country=" in c.args[0] for c in api.call_args_list}, {True, False})

    def test_getonbrd(self):
        datos = {"data": [{"attributes": {"countries": ["Chile", "Mexico"]}}]}
        with patch.object(buscar, "json_de", return_value=datos):
            self.assertEqual(next(buscar.desde_getonbrd("react", []))["ubicacion"], "Chile, Mexico")
