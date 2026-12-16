import datetime as dt
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import buscar
from cercania import Zona
from condiciones import condiciones, horario, etiquetas
from portales_ar import lectores_argentinos

DIA = dt.date(2026, 12, 16)


class Condiciones(unittest.TestCase):
    def evaluar(self, texto):
        return condiciones({"texto": texto}, DIA, {})

    def test_contrato(self):
        self.assertEqual(self.evaluar("Independent contractor")["contratacion"], "Contractor / freelance")
        self.assertEqual(self.evaluar("No contractors")["contratacion"], "Sin contractor")
        self.assertEqual(self.evaluar("Relación de dependencia")["contratacion"], "Relación de dependencia")

    def test_moneda(self):
        for texto, moneda in [("Salary USD 4,000", "USD"), ("€3.000 / mes", "EUR"),
                              ("USD 5000 / month", "USD"), ("Salary $50,000", ""), ("Revenue USD 3M", "")]:
            with self.subTest(texto=texto):
                self.assertEqual(self.evaluar(texto)["moneda"], moneda)

    def test_ingles(self):
        for texto, valor in [("B2 English", "B2"), ("Inglés avanzado (C1)", "C1"),
                             ("English not required", "No requerido"), ("Inglés C1 (mínimo B2)", "Mínimo B2")]:
            self.assertEqual(self.evaluar(texto)["ingles"], valor)

    def test_horario_estacional(self):
        ventana = ["09:00", "18:00"]
        self.assertEqual(horario("9am to 5pm ET", DIA, ventana), "11:00–19:00 ART · 7 h en común")
        self.assertIn("10:00–18:00", horario("9am to 5pm ET", DIA.replace(month=7), ventana))
        self.assertIn("9 h en común", horario("09:00 a 18:00 UTC-3", DIA, ventana))
        self.assertEqual(horario("9 to 5", DIA, ventana), "")

    def test_restricciones(self):
        for t, esperado in [("Must relocate to Spain", "ubicacion"), ("US residents only", "ubicacion"),
                            ("No relocation required", None), ("Relocation is required", "ubicacion")]:
            o = dict(ubicacion="Remote LATAM", puesto="Software Developer", texto=t, url="https://x.org", fecha="")
            self.assertEqual(buscar.motivo_de_rechazo(o, DIA, buscar.compilar(buscar.filtros())), esperado)

    def test_empresa(self):
        o = dict(ubicacion="Argentina", empresa="Sezzle", puesto="Software Developer", texto="#LI-Remote",
                 url="https://x.org", fecha="")
        from unittest.mock import patch
        with patch.object(buscar, "EXTERIOR", {"sezzle"}):
            self.assertIsNone(buscar.motivo_de_rechazo(o, DIA, buscar.compilar(buscar.filtros())))
            self.assertEqual(o["grupo"], "internacional")


class Distancias(unittest.TestCase):
    def setUp(self):
        self.puntos = [dict(id=str(i), nombre=c, provincia={"nombre": p}, centroide=dict(lat=lat, lon=lon))
                       for i, (c, p, lat, lon) in enumerate([
                           ("Ciudad de Buenos Aires", "CABA", -34.61, -58.37),
                           ("Olivos", "Buenos Aires", -34.51, -58.49),
                           ("La Plata", "Buenos Aires", -34.92, -57.95)])]
        self.zona = Zona(dict(ciudad="CABA", radio_km=25), self.puntos)

    def test_radio(self):
        aviso = dict(ubicacion="Olivos, Buenos Aires", modalidad="Híbrido")
        self.assertTrue(self.zona.evaluar(aviso))
        self.assertIn("km aprox.", etiquetas(aviso))
        self.assertFalse(self.zona.evaluar(dict(ubicacion="La Plata, Buenos Aires", modalidad="Presencial")))
        self.assertTrue(self.zona.evaluar(dict(ubicacion="La Plata, Buenos Aires", modalidad="Remoto")))

    def test_sin_datos(self):
        aviso = dict(ubicacion="Argentina", modalidad="Presencial")
        self.assertTrue(self.zona.evaluar(aviso))
        self.assertEqual(aviso["grupo"], "revisar")
        with self.assertRaises(ValueError):
            Zona({"radio_km": 30}, self.puntos)

    def test_provincia(self):
        z = Zona({"provincia": "Buenos Aires"}, self.puntos)
        self.assertFalse(z.evaluar(dict(ubicacion="Capital Federal, Buenos Aires", modalidad="Híbrido")))
        self.assertTrue(z.evaluar(dict(ubicacion="Olivos, Buenos Aires", modalidad="Presencial")))


class Portales(unittest.TestCase):
    def test_empleosit(self):
        rss = b"""<rss><channel><item><title>Frontend Developer</title>
        <link>https://www.empleosit.com.ar/display-job/1</link>
        <description><![CDATA[Pilar, Buenos Aires
        Acme<br/>
        Modalidad presencial]]></description></item></channel></rss>"""
        lectores = lectores_argentinos(lambda _: SimpleNamespace(status=200, body=rss), buscar.limpiar)
        o, = lectores["empleosit"]("rss", [])
        self.assertEqual(o["empresa"], "Acme")
        self.assertEqual(o["ubicacion"], "Pilar, Buenos Aires")

    def test_desdeaca(self):
        from scrapling.parser import Selector
        pagina = Selector('<a class="job" href="/trabajo/test"><b>Frontend Developer</b>'
                          '<span class="sub">Acme<span class="pill">Remoto · Argentina</span>'
                          'Publicado hace 5 meses</span></a>')
        lectores = lectores_argentinos(lambda _: SimpleNamespace(status=200, css=pagina.css), buscar.limpiar)
        o, = lectores["desdeaca"]("test", [])
        self.assertEqual(buscar.motivo_de_rechazo(o, DIA, buscar.compilar(buscar.filtros())), "antigua")

    def test_hiringroom(self):
        from scrapling.parser import Selector
        pagina = Selector('<a href="/jobs/get_vacancy/123"><h4 class="name__vacancy">Frontend Developer</h4>'
                          '<p class="card-text"><span>Argentina</span></p><span class="tag-vacancy">Híbrido</span></a>')
        lectores = lectores_argentinos(lambda _: SimpleNamespace(status=200, css=pagina.css), buscar.limpiar)
        o, = lectores["hiringroom"]("ejemplo", [])
        self.assertEqual(o["modalidad"], "Híbrido")
