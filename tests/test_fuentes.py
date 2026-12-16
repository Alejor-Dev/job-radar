import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from monitoreo import Monitor, resumen
from portales import lectores_internacionales


class Fuentes(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.raiz = Path(carpeta.name)
        self.leer = Mock()
        self.lectores = lectores_internacionales(self.leer, str, self.raiz)

    def test_arbeitnow_paginado(self):
        fila = dict(company_name="A", title="Dev", location="Berlin", created_at=1735689600,
                    url="https://example.org/a", remote=True)
        self.leer.side_effect = [{"data": [fila], "links": {"next": "siguiente"}}, {"data": []}]
        resultado = list(self.lectores["arbeitnow"](5, []))
        self.assertEqual(resultado[0]["fecha"], "2025-01-01")
        self.assertEqual(self.leer.call_count, 2)

    def test_jobicy_credito_y_cache(self):
        url = "https://jobicy.com/jobs/123"
        self.leer.return_value = {"jobs": [dict(companyName="A", jobTitle="Dev", url=url)]}
        for _ in range(2):
            aviso = next(self.lectores["jobicy"]("global", []))
            self.assertEqual((aviso["fuente"], aviso["url"]), ("Jobicy", url))
        self.assertEqual(self.leer.call_count, 1)

    def test_recruitee_multilocal(self):
        self.leer.return_value = {"offers": [dict(title="Dev", hybrid=True, careers_url="https://example.org",
            locations=[dict(city="Berlin", country="Germany"), dict(city="Madrid", country="Spain")])]}
        aviso = next(self.lectores["recruitee"]("empresa", []))
        self.assertEqual(aviso["ubicacion"], "Berlin, Germany; Madrid, Spain")
        self.assertEqual(aviso["modalidad"], "Híbrido")

    def test_smartrecruiters_resumen(self):
        self.leer.return_value = dict(content=[{"id": 31, "name": "Dev"}], totalFound=1)
        aviso, = self.lectores["smartrecruiters"]("Wise", [])
        self.assertTrue(aviso["solo_resumen"])
        self.assertEqual(aviso["url"], "https://jobs.smartrecruiters.com/Wise/31")

    def test_error_parcial_y_recuperacion(self):
        def parcial(nombre, errores):
            yield dict(url="https://example.org")
            raise KeyError("dato")
        for i in [1, 2]:
            monitor = Monitor(self.raiz)
            list(monitor.consultar("portal", "a", parcial, []))
            monitor.guardar()
            datos = monitor.fuentes["portal/a"]
            self.assertEqual(datos["estado"], "parcial")
            self.assertEqual(datos["fallos_seguidos"], i)
        monitor = Monitor(self.raiz)
        list(monitor.consultar("portal", "a", lambda *_: [dict(url="https://example.org")], []))
        monitor.guardar()
        self.assertIn("recuperada", " ".join(resumen(self.raiz)))

    def test_vacia_y_formato_invalido(self):
        monitor = Monitor(self.raiz)
        self.leer.side_effect = [{"offers": []}, {"error": "unexpected"}]
        for empresa in ["a", "b"]:
            list(monitor.consultar("recruitee", empresa, self.lectores["recruitee"], []))
        self.assertEqual(monitor.fuentes["recruitee/a"]["estado"], "vacía")
        self.assertEqual(monitor.fuentes["recruitee/b"]["estado"], "error")

    def test_urls_y_mercados(self):
        monitor = Monitor(self.raiz)
        filas = [dict(url="https://example.org/a" + sufijo) for sufijo in ["", "?utm_source=x"]]
        list(monitor.consultar("portal", "a", lambda *_: filas, []))
        monitor.nueva("portal", "a", dict(mercado="España, Alemania"))
        monitor.guardar()
        datos = json.loads(monitor.ruta.read_text(encoding="utf-8"))
        self.assertEqual(datos["urls_unicas"], 1)
        self.assertEqual(datos["mercados"], {"España": 1, "Alemania": 1})
        self.assertEqual(datos["portales"]["portal"], {"revisadas": 2, "nuevas": 1})
