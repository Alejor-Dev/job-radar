import argparse
import contextlib
import io
import json
from pathlib import Path
import sqlite3
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import agente
import buscar
import diario
import ofertas
import registro


def aviso(i=1, **campos):
    fila = dict(url=f"https://example.org/oferta/{i}", empresa=f"Ejemplo {i}",
                puesto="Backend Developer", ubicacion="Remoto LATAM", estado="nueva")
    fila.update(campos)
    return fila


class SQLite(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.carpeta = Path(self.temporal.name)
        self.db = self.carpeta / "datos.sqlite3"
        self.almacen = registro.RegistroSQLite(self.db)

    def rellenar(self, *filas):
        self.assertEqual(self.almacen.leer(), [])
        self.almacen.escribir(filas)

    def test_reapertura_guarda_estado_y_datos(self):
        fila = aviso(estado="entrevista", postulada_el="2026-04-05",
                     notas="Videollamada, confirmar día", puntaje=67.5)
        self.rellenar(fila)
        leidas = registro.RegistroSQLite(self.db).leer()
        self.assertEqual(len(leidas), 1)
        self.assertEqual(leidas[0]["estado"], "entrevista")
        self.assertEqual(leidas[0]["postulada_el"], "2026-04-05")
        self.assertEqual(leidas[0]["notas"], "Videollamada, confirmar día")
        self.assertEqual(leidas[0]["puntaje"], "67.5")

    def test_migracion_idempotente_no_pisa_cambios(self):
        ruta = self.carpeta / "origen.csv"
        ofertas.escribir(ruta, [aviso(estado="aplicada", postulada_el="2026-04-08",
                                    notas="Datos ficticios", ultima_actualizacion="2026-04-09")])
        original = ruta.read_bytes()
        self.assertEqual(registro.migrar_csv(ruta, self.almacen), (1, 0))
        filas = self.almacen.leer()
        self.assertEqual(filas[0], ofertas.leer(ruta)[0])
        self.assertEqual([e["tipo"] for e in self.almacen.historial(filas[0]["url"])], ["migrada_csv"])
        filas[0]["estado"] = "entrevista"
        self.almacen.escribir(filas)
        self.assertEqual(registro.migrar_csv(ruta, self.almacen), (0, 1))
        self.assertEqual(self.almacen.leer()[0]["estado"], "entrevista")
        self.assertEqual(ruta.read_bytes(), original)

    def test_csv_invalido_no_importa_parcialmente(self):
        ruta = self.carpeta / "origen.csv"
        ofertas.escribir(ruta, [aviso(), aviso(2, estado="desconocido")])
        with self.assertRaisesRegex(registro.ErrorRegistro, "línea 3"):
            registro.migrar_csv(ruta, self.almacen)
        self.assertFalse(self.db.exists())

    def test_duplicado_por_url_o_por_empresa_puesto_y_ubicacion(self):
        self.rellenar(aviso())
        for candidata in (aviso(2, url="https://example.org/oferta/1/apply?utm_source=boletin"),
                           aviso(2, empresa="EJEMPLO 1", ubicacion="  remoto látam ")):
            with self.subTest(candidata=candidata):
                with self.assertRaisesRegex(registro.ErrorRegistro, "más de una vez|duplicada"):
                    self.almacen.escribir([*self.almacen.leer(), candidata])
                self.assertEqual(len(self.almacen.leer()), 1)

    def test_conflicto_revierte_toda_la_operacion(self):
        self.rellenar(aviso(), aviso(2))
        leidas = self.almacen.leer()
        otro = registro.RegistroSQLite(self.db)
        concurrentes = otro.leer()
        concurrentes[1]["estado"] = "aplicada"
        otro.escribir(concurrentes)
        leidas[0]["notas"] = "no debe guardarse"
        leidas[1]["estado"] = "entrevista"
        with self.assertRaisesRegex(registro.ErrorRegistro, "Otra ejecución"):
            self.almacen.escribir(leidas)
        observadas = self.almacen.leer()
        self.assertEqual(observadas[0]["notas"], "")
        self.assertEqual(observadas[1]["estado"], "aplicada")
        self.assertEqual([e["estado"] for e in self.almacen.historial(observadas[1]["url"])], ["nueva", "aplicada"])

    def test_protege_base_ajena(self):
        with contextlib.closing(sqlite3.connect(self.db)) as conn:
            conn.execute("CREATE TABLE ajena (col TEXT)")
            conn.execute("INSERT INTO ajena VALUES ('contenido')")
            conn.commit()
        with self.assertRaisesRegex(registro.ErrorRegistro, "no es un registro"):
            self.almacen.leer()
        with contextlib.closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT col FROM ajena").fetchall(), [("contenido",)])
            self.assertFalse(conn.execute("SELECT 1 FROM sqlite_master WHERE name='ofertas'").fetchone())

    def test_seleccion_explicita_y_compatibilidad(self):
        self.assertIsInstance(registro.elegir(argparse.Namespace(csv=None,db=None),{}), registro.RegistroCSV)
        self.assertIsInstance(registro.elegir(argparse.Namespace(csv=None,db=None),{"registro":"sqlite"}), registro.RegistroSQLite)
        self.assertIsInstance(registro.elegir(argparse.Namespace(csv="uno.csv",db=None),{"registro":"sqlite"}), registro.RegistroCSV)
        self.assertIsInstance(registro.elegir(argparse.Namespace(csv=None,db=self.db),{"registro":"csv"}), registro.RegistroSQLite)

    def test_cli_usa_base_en_ejecuciones_separadas(self):
        cmd = [sys.executable, "-B", str(RAIZ / "scripts/ofertas.py"), "--db", str(self.db)]
        def ejecutar(*args):
            return subprocess.run([*cmd, *args], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(ejecutar("add", "url=https://example.org/dev", "empresa=Ficticia",
                                  "puesto=Backend Developer").returncode, 0)
        self.assertEqual(ejecutar("set", "https://example.org/dev", "estado=aplicada").returncode, 0)
        resultado = ejecutar("list", "--estado", "aplicada")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn("[aplicada/-] Ficticia", resultado.stdout)


    def test_historial_solo_registra_transiciones_y_seguimientos_manuales(self):
        self.rellenar(aviso())
        filas = self.almacen.leer()
        filas[0]["proximo_paso"] = "Se generó un borrador local"
        self.almacen.escribir(filas)
        filas[0].update(estado="aplicada", seguimiento_el="2027-01-10", proximo_paso="Consultar por entrevista")
        self.almacen.escribir(filas, manual=True)
        filas[0].update(seguimiento_el="2027-01-11", proximo_paso="Enviar una consulta manual")
        self.almacen.escribir(filas, manual=True)
        self.almacen.escribir(filas, manual=True)
        eventos = self.almacen.historial("https://www.example.org/oferta/1/apply?utm_source=prueba")
        self.assertEqual([e["tipo"] for e in eventos], ["alta", "estado", "seguimiento"])
        self.assertEqual((eventos[1]["estado_anterior"], eventos[1]["estado"]), ("nueva", "aplicada"))
        self.assertEqual(eventos[2]["seguimiento_el"], "2027-01-11")
        self.assertEqual(eventos[2]["proximo_paso"], "Enviar una consulta manual")
        self.assertTrue(all(e["registrado_en"].endswith("+00:00") for e in eventos))
        self.assertEqual(self.almacen.historial("https://example.org/no-existe"), [])

    def test_seguimientos_hasta_fecha_y_solo_abiertos(self):
        self.rellenar(aviso(1, estado="aplicada", seguimiento_el="2027-01-11"),
                      aviso(2, estado="entrevista", seguimiento_el="2027-01-10"),
                      aviso(3, estado="rechazada", seguimiento_el="2027-01-08"),
                      aviso(4, estado="descartada", motivo_descarte="No encaja", seguimiento_el="2027-01-08"),
                      aviso(5, seguimiento_el="2027-01-12"))
        self.assertEqual([f["empresa"] for f in self.almacen.seguimientos("2027-01-11")],
                         ["Ejemplo 2", "Ejemplo 1"])
        self.assertEqual(self.almacen.seguimientos("2027-01-09"), [])
        filas = self.almacen.leer()
        filas[0]["seguimiento_el"] = "2027-02-30"
        with self.assertRaisesRegex(registro.ErrorRegistro, "fecha"):
            self.almacen.escribir(filas, manual=True)
        self.assertEqual(self.almacen.leer()[0]["seguimiento_el"], "2027-01-11")

    def test_actualiza_base_v1_sin_inventar_historial(self):
        # Esquema del primer commit de SQLite: no tenía seguimiento ni timeline.
        columnas_v1 = registro.COLUMNAS.replace('"seguimiento_el" TEXT NOT NULL DEFAULT \'\' , ', "")
        with contextlib.closing(sqlite3.connect(self.db)) as con:
            con.execute("PRAGMA application_id = {}".format(registro.APLICACION))
            con.execute("PRAGMA user_version = 1")
            con.execute(f"""CREATE TABLE ofertas (id INTEGER PRIMARY KEY, url_clave TEXT UNIQUE,
                        oferta_clave TEXT UNIQUE, revision INTEGER NOT NULL DEFAULT 1, {columnas_v1})""")
            con.execute("""INSERT INTO ofertas (url_clave, oferta_clave, url, empresa, puesto, estado, postulada_el)
                         VALUES ('https://example.org/dev','clave','https://example.org/dev','Prueba',
                                 'Backend Developer','entrevista','2025-04-01')""")
            con.commit()
        filas = self.almacen.leer()
        self.assertEqual(filas[0]["postulada_el"], "2025-04-01")
        self.assertEqual(filas[0]["seguimiento_el"], "")
        historial = self.almacen.historial(filas[0]["url"])
        self.assertEqual(len(historial), 1)
        self.assertEqual(historial[0]["tipo"], "registro_previo")
        self.assertEqual(historial[0]["estado"], "entrevista")
        self.assertEqual(historial[0]["estado_anterior"], "")
        self.assertEqual(self.almacen.historial(filas[0]["url"]), historial)

    def test_busqueda_diaria_y_agente_comparten_la_misma_base(self):
        self.carpeta.joinpath("fuentes.json").write_text('{"greenhouse":["ficticia"]}', encoding="utf-8")
        texto = ("Buscamos Backend Developer con Node.js, PostgreSQL y Docker. "
                 "Requisitos: 2–6 años de experiencia en sistemas de gran escala.")
        local = self.carpeta / "postulaciones"
        item = dict(fuente="Ficticia", empresa="Ejemplo", puesto="Backend Developer", ubicacion="Remote LATAM",
                    fecha="", texto=texto, url="https://example.org/dev")
        lectores = lambda fuente, fallos: iter([dict(item)])
        db_arg = ["--db", str(self.db)]
        with contextlib.redirect_stdout(io.StringIO()), patch.object(socket.socket, "connect", side_effect=AssertionError("sin red")), \
                patch.object(buscar, "RAIZ", self.carpeta), patch.object(buscar, "desde_greenhouse", lectores), \
                patch.object(diario, "RAIZ", self.carpeta), patch.object(diario, "POSTULACIONES", local), \
                patch.object(agente, "RAIZ", self.carpeta), patch.object(agente, "POSTULACIONES", local), \
                patch.object(agente, "CV", {"es": self.carpeta / "cv-es.pdf", "en": self.carpeta / "cv-en.pdf"}), \
                patch.object(diario, "enviar", side_effect=AssertionError("no enviar")):
            # StringIO no es la terminal real que los comandos intentan configurar.
            sys.stdout.reconfigure = lambda **kw: None
            with patch.object(sys, "argv", ["buscar.py", *db_arg]):
                self.assertEqual(buscar.main(), 0)
            candidatas = json.loads((self.carpeta / "candidatos.json").read_text(encoding="utf-8"))
            self.assertEqual(len(candidatas), 1)
            with patch.object(sys, "argv", ["diario.py", *db_arg]), patch.object(diario, "buscar", return_value=candidatas):
                self.assertEqual(diario.main(), 0)
            self.assertEqual(self.almacen.leer()[0]["experiencia_min"], "2")
            with patch.object(sys, "argv", ["buscar.py", *db_arg]):
                self.assertEqual(buscar.main(), 0)
            self.assertEqual(json.loads((self.carpeta / "candidatos.json").read_text(encoding="utf-8")), [])
            with patch.object(sys, "argv", ["agente.py", *db_arg, "--cola", "1", "--sin-bajar"]):
                self.assertEqual(agente.main(), 0)
            registrada = self.almacen.leer()[0]
            self.assertEqual(registrada["estado"], "nueva")
            self.assertTrue(registrada["proximo_paso"].startswith("Postulación lista"))
            self.assertFalse(list(local.rglob("*.eml")))


if __name__ == "__main__":
    unittest.main()
