import contextlib
import io
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import ia
import ofertas
import registro

MODELO = {"name": "prueba:latest", "size": 500, "details": {"format": "gguf"}}
AVISO = {"url": "https://example.org/oferta", "puesto": "Backend Developer",
         "empresa": "Ejemplo", "modalidad": "Remoto", "tecnologias": "SQL",
         "contacto": "privado@example.org", "notas": "nota reservada", "cv": "nombre_privado.pdf",
         "estado": "nueva", "coincidencias": "tecnología personal"}
GUIA = {"resumen": "Puesto backend remoto.", "preguntas": ["¿Cómo validarías una consulta SQL?"],
        "por_confirmar": ["¿Qué países admite la vacante?"]}


class IALocal(unittest.TestCase):
    def setUp(self):
        self.peticiones = []
        self.modelos = [MODELO]
        self.respuesta = {"done": True, "message": {"content": json.dumps(GUIA)}}
        self.codigo = 200
        prueba = self

        class OllamaSimulado(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def responder(self, obj, codigo=200):
                cuerpo = json.dumps(obj).encode()
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

            def do_GET(self):
                prueba.peticiones.append((self.path, None))
                self.responder({"models": prueba.modelos}, prueba.codigo)

            def do_POST(self):
                cuerpo = self.rfile.read(int(self.headers["Content-Length"]))
                prueba.peticiones.append((self.path, json.loads(cuerpo)))
                self.responder(prueba.respuesta)

        servidor = HTTPServer(("127.0.0.1", 0), OllamaSimulado)
        self.puerto = servidor.server_port
        hilo = threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval":0.01}, daemon=True)
        hilo.start()
        self.addCleanup(hilo.join)
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)

    def test_api_real_en_loopback_con_servidor_ficticio(self):
        self.assertEqual(ia.preparar(AVISO, "prueba", self.puerto), GUIA)
        self.assertEqual([ruta for ruta, _ in self.peticiones], ["/api/tags", "/api/chat"])
        carga = self.peticiones[-1][1]
        self.assertEqual(carga["model"], "prueba:latest")
        self.assertFalse(carga["stream"])
        self.assertEqual(carga["format"], ia.FORMATO)
        self.assertNotIn("tools", carga)
        datos = json.loads(carga["messages"][-1]["content"])
        self.assertEqual(datos, {"puesto": "Backend Developer", "empresa": "Ejemplo",
                                  "modalidad": "Remoto", "tecnologias": "SQL"})
        self.assertNotIn("privado", repr(carga))

    def test_rechaza_etiquetas_cloud_antes_de_conectar(self):
        with self.assertRaisesRegex(registro.ErrorRegistro, "nube"):
            ia.preparar(AVISO, "prueba:cloud", self.puerto)
        self.assertEqual(self.peticiones, [])

    def test_rechaza_modelo_no_instalado_o_remoto_y_no_manda_datos(self):
        for modelos in ([], [{**MODELO, "remote_host": "https://example.org"}], [{**MODELO, "size":0}]):
            with self.subTest(modelos=modelos):
                self.modelos = modelos
                self.peticiones.clear()
                with self.assertRaisesRegex(registro.ErrorRegistro, "no está instalado"):
                    ia.preparar(AVISO, "prueba", self.puerto)
                self.assertEqual(self.peticiones, [("/api/tags", None)])

    def test_no_hay_servidor_alternativo_en_respuesta_de_redireccion(self):
        self.codigo = 307
        with self.assertRaisesRegex(registro.ErrorRegistro, "HTTP 307"):
            ia.preparar(AVISO, "prueba", self.puerto)
        self.assertEqual(self.peticiones, [("/api/tags", None)])

    def test_salida_incompleta_o_ajena_al_esquema_no_se_presenta(self):
        for respuesta in ({"done": False}, {"done":True,"message":{"content":"no es JSON"}},
                         {"done":True,"message":{"content":json.dumps({**GUIA, "campo_extra": "otro"})}}):
            with self.subTest(respuesta=respuesta):
                self.respuesta = respuesta
                with self.assertRaisesRegex(registro.ErrorRegistro, "guía válida"):
                    ia.preparar(AVISO, "prueba", self.puerto)

    def test_previsualizacion_no_llama_al_modelo_ni_modifica_archivos(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp, "datos.csv")
            ofertas.escribir(ruta, [AVISO])
            original = ruta.read_bytes()
            salida = io.StringIO()
            with contextlib.redirect_stdout(salida), patch.object(ia, "pedir", side_effect=AssertionError("sin red")), \
                    patch.object(sys, "argv", ["ia.py", "--csv", str(ruta), AVISO["url"], "--ver-datos"]):
                self.assertEqual(ia.main(), 0)
            self.assertEqual(ruta.read_bytes(), original)
            self.assertIn("SQL", salida.getvalue())
            self.assertNotIn("privado", salida.getvalue())


if __name__ == "__main__":
    unittest.main()
