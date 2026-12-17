import http.client
from pathlib import Path
import sys
import tempfile
import threading
import unittest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import ofertas
import panel
import registro


def muestra(i, **datos):
    fila = dict(empresa=f"Compañía {i}", puesto=f"Backend Developer {i}", url=f"https://example.org/oferta/{i}",
                ubicacion="Remoto LATAM", modalidad="Remoto", grupo="internacional", estado="nueva", puntaje="79")
    return {**fila, **datos}


class HTMLPanel(unittest.TestCase):
    def test_filtra_acentos_estado_y_ubicacion(self):
        filas = [muestra(1, empresa="Ñandú", estado="entrevista"), muestra(2), muestra(3, grupo="argentina")]
        contenido = panel.portada(filas, {"q": ["nandu"], "estado": ["entrevista"], "grupo": ["internacional"]})
        self.assertIn("Backend Developer 1", contenido)
        self.assertNotIn("Backend Developer 2", contenido)
        self.assertIn("1 resultado</span>", contenido)

    def test_siguiente_pagina_conserva_filtros(self):
        filas = [muestra(i) for i in range(1, 30)]
        primera = panel.portada(filas, {"estado": ["nueva"], "q": ["Backend"]})
        segunda = panel.portada(filas, {"estado": ["nueva"], "pagina": ["2"]})
        self.assertIn("Página 1 de 2", primera)
        self.assertIn("estado=nueva&amp;grupo=&amp;pagina=2", primera)
        self.assertIn("Página 2 de 2", segunda)
        self.assertNotIn(">Backend Developer 1<", segunda)

    def test_texto_externo_visible_como_texto_y_sin_campos_privados(self):
        f = muestra(1, empresa="<em>Empresa importada</em>", notas="nota-privada",
                    contacto="privado@example.org", url="ftp://example.org/archivo")
        html = panel.ficha(f)
        self.assertIn("&lt;em&gt;Empresa importada&lt;/em&gt;", html)
        self.assertNotIn("<em>Empresa importada</em>", html)
        self.assertNotIn("nota-privada", html)
        self.assertNotIn("privado@example.org", html)
        self.assertNotIn('href="ftp:', html)


class HTTPPanel(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name, "test.sqlite3")
        self.registro = registro.RegistroSQLite(self.db)
        filas = self.registro.leer()
        filas.append(muestra(1, estado="entrevista"))
        self.registro.escribir(filas)
        self.servidor = panel.crear_servidor(self.registro, puerto=0)
        hilo = threading.Thread(target=self.servidor.serve_forever, kwargs={"poll_interval":0.01}, daemon=True)
        hilo.start()
        self.addCleanup(hilo.join)
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)

    def pedir(self, ruta, metodo="GET", **headers):
        cliente = http.client.HTTPConnection(*self.servidor.server_address, timeout=3)
        try:
            cliente.request(metodo, ruta, headers=headers)
            r = cliente.getresponse()
            return r.status, dict(r.getheaders()), r.read().decode("utf-8")
        finally:
            cliente.close()

    def test_http_muestra_vista_detalle_e_historial_local(self):
        self.assertEqual(self.servidor.server_address[0], "127.0.0.1")
        estado, headers, contenido = self.pedir("/")
        self.assertEqual(estado, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertIn("Backend Developer 1", contenido)
        self.assertIn('class="resumen-movil"', contenido)
        self.assertIn("Encaje: 79/100", contenido)
        enlace = "/oferta?id=" + ofertas.id_aviso(muestra(1)["url"])
        estado, _, detalle = self.pedir(enlace)
        self.assertEqual(estado, 200)
        self.assertIn("Historial de esta oferta", detalle)
        self.assertIn("entrevista", detalle)
        self.assertIsNotNone(self.pedir("/panel.css")[1].get("Content-Type"))

    def test_http_publica_estadisticas_y_mapa_local(self):
        estado, headers, html = self.pedir("/estadisticas")
        self.assertEqual(estado, 200)
        self.assertIn("Estadísticas del radar", html)
        self.assertIn("img-src 'self'", headers["Content-Security-Policy"])
        estado, headers, svg = self.pedir("/mapa-mundo.svg")
        self.assertEqual(estado, 200)
        self.assertEqual(headers["Content-Type"], "image/svg+xml")
        self.assertIn('viewBox="0 0 900 450"', svg)

    def test_http_no_acepta_host_externo_ni_modifica(self):
        original = self.db.read_bytes()
        self.assertEqual(self.pedir("/", Host="example.org")[0], 400)
        self.assertEqual(self.pedir("/", metodo="POST")[0], 405)
        self.assertEqual(self.pedir("/oferta?id=irrelevante")[0], 404)
        self.assertEqual(self.pedir("/ruta-no-publicada")[0], 404)
        self.assertEqual(self.db.read_bytes(), original)

    def test_base_ausente_no_se_crea(self):
        inexistente = self.db.with_name("inexistente.sqlite3")
        with self.assertRaises(registro.ErrorRegistro):
            panel.crear_servidor(registro.RegistroSQLite(inexistente), puerto=0)
        self.assertFalse(inexistente.exists())


if __name__ == "__main__":
    unittest.main()
