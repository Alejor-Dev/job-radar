import datetime as dt
import json
from pathlib import Path
import sys
import unittest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import agente
import buscar
import ofertas
import ranking
from condiciones import condiciones

HOY = dt.date(2026, 12, 16)


class Salarios(unittest.TestCase):
    def test_formatos(self):
        for texto, esperado in [
            ("USD 3000–4500 por mes", ("USD", "3000", "4500", "mes")),
            ("Salary $2,800 - $4,500 per month (Gross in USD)", ("USD", "2800", "4500", "mes")),
            ("€50k–€70k annual", ("EUR", "50000", "70000", "año")),
            ("Salario 2.500 a 3.400 EUR mensuales", ("EUR", "2500", "3400", "mes")),
            ("ARS 1.200.000 por mes", ("ARS", "1200000", "1200000", "mes")),
            ("USD 20-30/hour", ("USD", "20", "30", "hora")),
            ("USD 3-5k/month", ("USD", "3000", "5000", "mes")),
        ]:
            with self.subTest(texto=texto):
                d = ranking.salario(texto)
                self.assertEqual((d["divisa"], d["salario_min"], d["salario_max"], d["periodo"]), esperado)

    def test_descartar(self):
        for texto in ["Salary $5000 per month", "Budget of USD 2,000 per year",
                      "Compensation for US based candidates lies between 48,000 USD to 70,000 USD",
                      "Salary USD 4500 - EUR 6000", "Salary USD 5000 - 3000"]:
            with self.subTest(texto=texto):
                self.assertFalse(ranking.salario(texto))
        self.assertFalse(condiciones(dict(texto="Learning budget USD 2000 per year"), HOY, {})["moneda"])


class Experiencia(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((RAIZ / "config.example.json").read_text(encoding="utf-8"))
        self.config["ranking"]["experiencia"] = 2

    def comprobar(self, texto, minimo, motivo=None):
        aviso = dict(puesto="Backend Developer", ubicacion="Remote LATAM", texto=texto,
                     url="https://example.org/dev", fecha="")
        filtros = buscar.compilar(self.config["filtros"])
        self.assertEqual(buscar.motivo_de_rechazo(aviso, HOY, filtros), motivo)
        ranking.puntuar(aviso, self.config, HOY)
        self.assertEqual(aviso["experiencia_min"], str(minimo) if minimo is not None else "")
        self.assertEqual(agente.analizar(texto)["anios_pedidos"], minimo or 0)
        return aviso

    def test_rangos(self):
        for texto in ("2-6 años", "2–6 años", "2 — 6 years", "2 a 6 años", "2 to 6 yrs",
                      "entre 2 y 6 años", "between 2 and 6 years", "2+ years"):
            with self.subTest(texto=texto):
                aviso = self.comprobar(texto, 2)
                self.assertIn("Experiencia 20/20", aviso["desglose"])

    def test_antiguedad_de_empresa(self):
        for texto in ("Empresa con 12 años de trayectoria. Pedimos 2 años de experiencia.",
                      "Company founded 10 years ago. 2+ years required.",
                      "We have over 10 years of experience. Requirements: 2 years.",
                      "12 years in business. 2 yr experience required."):
            with self.subTest(texto=texto):
                self.comprobar(texto, 2)

    def test_sin_requisito(self):
        for texto in ("10 años en el mercado", "Hace 8 años abrimos la oficina.",
                      "Sin requisito explícito", "1.5 years", "2026 años", "8–2 años"):
            with self.subTest(texto=texto):
                aviso = self.comprobar(texto, None)
                self.assertIn("Experiencia s/d", aviso["desglose"])

    def test_requisitos_distintos(self):
        texto = "3 años en soporte, 1 año con SQL, 3 años en aplicaciones."
        self.assertEqual(ranking.anios_pedidos(texto), [1, 3])
        aviso = self.comprobar(texto, 3)
        self.assertIn("Experiencia 15/20", aviso["desglose"])

    def test_exigencia_real_sobre_el_limite(self):
        for texto in ("La empresa requiere 7 años de experiencia.", "7 years in business intelligence"):
            with self.subTest(texto=texto):
                self.comprobar(texto, 7, "pide mas anos")


class Ranking(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((RAIZ / "config.example.json").read_text(encoding="utf-8"))

    def test_datos_ausentes(self):
        f = {}
        ranking.puntuar(f, self.config, HOY)
        self.assertEqual((f["puntaje"], f["cobertura"]), (50, 0))
        self.assertEqual(f["desglose"].count("s/d"), 7)

    def test_perfil_y_actualizacion(self):
        f = dict(texto="React TypeScript Node.js. 3+ years. Salary USD 4000/month. 12:00-20:00 UTC",
                 grupo="internacional", modalidad="Remoto", ingles="B2", fecha="2026-12-15")
        ranking.puntuar(f, self.config, HOY)
        self.assertEqual(f["cobertura"], 70)
        self.config["ranking"].update(experiencia=3, ingles="C1", minimos_mensuales={"USD": 3500})
        ranking.puntuar(f, self.config, HOY)
        self.assertEqual((f["puntaje"], f["cobertura"]), (100, 100))
        ranking.puntuar(f, self.config, HOY + dt.timedelta(days=45))
        self.assertEqual(f["puntaje"], 95)

    def test_evidencia(self):
        f = dict(texto="React React Kubernetes Python")
        ranking.puntuar(f, self.config, HOY)
        self.assertEqual(f["coincidencias"], "React")
        self.assertEqual(f["brechas"], "Kubernetes, Python")
        self.assertIn("Tecnología 10/30", f["desglose"])
        self.config["agente"]["stack"].append(["Python", "python"])
        ranking.puntuar(f, self.config, HOY)
        self.assertEqual(f["brechas"], "Kubernetes")

    def test_piso_por_moneda(self):
        self.config["ranking"]["minimos_mensuales"] = {"EUR": 4500}
        for texto, puntos in [("EUR 48k/year", 0), ("EUR 48k-60k/year", 10),
                              ("EUR 60k/year", 15), ("USD 40/hour", 10)]:
            f = dict(texto=texto)
            ranking.puntuar(f, self.config, HOY)
            self.assertIn(f"Salario {puntos}/15", f["desglose"])

    def test_top(self):
        filas = [dict(empresa=str(i), puesto="Dev", grupo="argentina", estado="nueva",
                      puntaje=str(i), cobertura="50") for i in range(14)]
        filas[13]["grupo"] = "revisar"
        filas[12]["grupo"] = "excluida"
        filas[11]["estado"] = "aplicada"
        filas.append(dict(filas[10]))
        destacado = list(ranking.destacados(sorted(filas, key=ofertas.orden_cola)))
        self.assertEqual([int(f["puntaje"]) for f in destacado], list(range(10, 0, -1)))

    def test_fecha_alta_no_es_publicacion(self):
        f = dict(fecha=HOY.isoformat(), fecha_publicacion="", notas="React")
        ranking.puntuar(f, self.config, HOY)
        self.assertIn("Antigüedad s/d", f["desglose"])
