import xml.etree.ElementTree as ET
from pathlib import Path
import sys
import unittest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import estadisticas


class Estadisticas(unittest.TestCase):
    def test_un_registro_se_cuenta_una_vez_por_destino_y_solo_en_los_explicitos(self):
        filas = [dict(mercado="Argentina, Canadá, Canadá", estado="nueva", modalidad="Remoto", fuente="Portal A"),
                 dict(mercado="Global", estado="aplicada", modalidad="Remoto", fuente="Portal B"),
                 dict(mercado="Latinoamérica", estado="nueva"), {}]
        resultado = estadisticas.agrupar(filas)
        self.assertEqual(resultado["total"], 4)
        self.assertEqual(resultado["mercados"], {"Argentina": 1, "Canadá": 1, "Global": 1,
                                                  "Latinoamérica": 1, "Sin clasificar": 1})
        self.assertEqual(resultado["modalidades"]["Remoto"], 2)
        self.assertEqual(resultado["estados"]["nueva"], 2)
        mapa = estadisticas.mapa(resultado["mercados"])
        self.assertIn("Argentina: 1", mapa)
        self.assertIn("Canadá: 1", mapa)
        self.assertNotIn("Global: 1", mapa)
        self.assertNotIn("Latinoamérica: 1", mapa)

    def test_mapa_vectorial_no_tiene_dependencias_en_red(self):
        svg = ET.parse(estadisticas.MAPA).getroot()
        self.assertEqual(svg.attrib["viewBox"], "0 0 900 450")
        self.assertGreater(len(svg), 30)
        self.assertTrue(all(p.tag == "{http://www.w3.org/2000/svg}path" for p in svg))
        self.assertIn('href="/mapa-mundo.svg"', estadisticas.mapa({"Argentina": 2}))

    def test_vacio_y_etiquetas_externas_se_muestran_como_texto(self):
        self.assertIn("Todavía no hay ofertas", estadisticas.contenido([]))
        html = estadisticas.contenido([{"mercado": "Global", "fuente": "<em>Portal</em>"}])
        self.assertIn("&lt;em&gt;Portal&lt;/em&gt;", html)
        self.assertNotIn("<em>Portal</em>", html)


if __name__ == "__main__":
    unittest.main()
