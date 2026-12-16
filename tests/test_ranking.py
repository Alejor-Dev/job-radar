import datetime as dt
import json
from pathlib import Path
import sys
import unittest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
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
