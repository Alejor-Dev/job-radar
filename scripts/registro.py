#!/usr/bin/env python3
"""Registro compartido: CSV clásico o SQLite local, sin servicios externos."""
from contextlib import closing, contextmanager
import datetime as dt
import json
from pathlib import Path
import sqlite3

import ofertas
from config import CONFIG

DB_DEFECTO = ofertas.CSV_DEFECTO.with_suffix(".sqlite3")
APLICACION = 0x4A524144  # JRAD; no inicializar una base que pertenece a otra aplicación.
VERSION = 2
CAMPOS = ", ".join(f'"{c}"' for c in ofertas.CAMPOS)
COLUMNAS = ", ".join(f'''"{c}" TEXT NOT NULL DEFAULT '' ''' for c in ofertas.CAMPOS)
PARAMETROS = ", ".join("?" for _ in ofertas.CAMPOS)
ASIGNACIONES = ", ".join(f'"{c}" = ?' for c in ofertas.CAMPOS)


class ErrorRegistro(Exception):
    """No se pudo leer o guardar el registro sin perder datos."""


class RegistroCSV:
    argumento = "--csv"

    def __init__(self, ruta):
        self.ruta = Path(ruta)

    def leer(self):
        return ofertas.leer(self.ruta)

    def escribir(self, filas, *, origen="alta", manual=False):
        ofertas.escribir(self.ruta, filas)


class RegistroSQLite:
    argumento = "--db"

    def __init__(self, ruta, *, solo_lectura=False):
        self.ruta = Path(ruta)
        self.solo_lectura = solo_lectura
        self._previas = None

    @contextmanager
    def _conexion(self):
        try:
            ruta = self.ruta.resolve().as_uri() + "?mode=ro" if self.solo_lectura else self.ruta
            with closing(sqlite3.connect(ruta, timeout=5, uri=self.solo_lectura)) as con:
                con.row_factory = sqlite3.Row
                con.execute("PRAGMA foreign_keys = ON")
                app, version = self._identidad(con)
                if (app, version) != (APLICACION, VERSION):
                    if self.solo_lectura:
                        raise ErrorRegistro("La base no está inicializada o actualizada. Abrila primero con ofertas.py.")
                    con.execute("BEGIN IMMEDIATE")
                    with con:
                        self._migrar_esquema(con)
                yield con
        except sqlite3.IntegrityError as exc:
            raise ErrorRegistro("Hay una oferta duplicada; no se guardaron cambios. Volvé a leer el registro.") from exc
        except sqlite3.Error as exc:
            raise ErrorRegistro(f"No se pudo abrir o actualizar la base SQLite: {exc}.") from exc

    @staticmethod
    def _identidad(con):
        return (con.execute("PRAGMA application_id").fetchone()[0],
                con.execute("PRAGMA user_version").fetchone()[0])

    def _migrar_esquema(self, con):
        app, version = self._identidad(con)
        if (app, version) == (0, 0) and not con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
            con.execute(f"""CREATE TABLE ofertas (
                id INTEGER PRIMARY KEY,
                url_clave TEXT NOT NULL UNIQUE,
                oferta_clave TEXT NOT NULL UNIQUE,
                revision INTEGER NOT NULL DEFAULT 1,
                {COLUMNAS}
            )""")
            con.execute(f"PRAGMA application_id = {APLICACION}")
        elif app != APLICACION:
            raise ErrorRegistro("El archivo SQLite no es un registro de Job Radar.")
        elif version == 1:
            con.execute("ALTER TABLE ofertas ADD COLUMN seguimiento_el TEXT NOT NULL DEFAULT ''")
        elif version == VERSION:
            return
        else:
            raise ErrorRegistro("Versión de la base incompatible. Actualizá Job Radar o elegí otra base.")
        con.execute("""CREATE TABLE historial (
            id INTEGER PRIMARY KEY,
            oferta_id INTEGER NOT NULL REFERENCES ofertas(id),
            registrado_en TEXT NOT NULL,
            tipo TEXT NOT NULL,
            estado_anterior TEXT NOT NULL DEFAULT '',
            estado TEXT NOT NULL,
            proximo_paso TEXT NOT NULL DEFAULT '',
            seguimiento_el TEXT NOT NULL DEFAULT '',
            motivo_descarte TEXT NOT NULL DEFAULT ''
        )""")
        con.execute("CREATE INDEX historial_oferta ON historial (oferta_id, id)")
        con.execute("CREATE INDEX ofertas_seguimiento ON ofertas (seguimiento_el) WHERE seguimiento_el <> ''")
        if version == 1:
            # Evento de incorporación al historial, no fechas ni transiciones inventadas.
            con.execute("""INSERT INTO historial (oferta_id, registrado_en, tipo, estado, proximo_paso, motivo_descarte)
                            SELECT id, ?, 'registro_previo', estado, proximo_paso, motivo_descarte FROM ofertas""",
                        (ahora(),))
        con.execute(f"PRAGMA user_version = {VERSION}")

    @staticmethod
    def _anotar(con, url, fila, tipo, estado_anterior=""):
        con.execute("""INSERT INTO historial
                    (oferta_id, registrado_en, tipo, estado_anterior, estado, proximo_paso, seguimiento_el, motivo_descarte)
                    SELECT id, ?, ?, ?, ?, ?, ?, ? FROM ofertas WHERE url_clave = ?""",
                    (ahora(), tipo, estado_anterior, fila["estado"], fila["proximo_paso"],
                     fila["seguimiento_el"], fila["motivo_descarte"], url))

    def historial(self, url):
        with self._conexion() as con:
            filas = con.execute("""SELECT h.* FROM historial AS h JOIN ofertas AS o ON h.oferta_id = o.id
                                   WHERE o.url_clave = ? ORDER BY h.id""", (ofertas.normalizar_url(url),))
            return [dict(f) for f in filas]

    def seguimientos(self, hasta):
        with self._conexion() as con:
            filas = con.execute(f"""SELECT {CAMPOS} FROM ofertas WHERE seguimiento_el <> ''
                                   AND seguimiento_el <= ? AND estado NOT IN ('rechazada', 'descartada')
                                   ORDER BY seguimiento_el, id""", (hasta,))
            return [dict(f) for f in filas]

    def leer(self):
        with self._conexion() as con:
            filas = con.execute(f"SELECT url_clave, revision, {CAMPOS} FROM ofertas ORDER BY id").fetchall()
        self._previas = {f["url_clave"]: (f["revision"], {c: f[c] for c in ofertas.CAMPOS}) for f in filas}
        return [dict(f) for _, f in self._previas.values()]

    def escribir(self, filas, *, origen="alta", manual=False):
        """Guarda solo altas y cambios; no pisa ediciones simultáneas ni elimina filas."""
        if self.solo_lectura:
            raise ErrorRegistro("El registro es de solo lectura.")
        if self._previas is None:
            raise ErrorRegistro("Leé la base antes de editarla.")
        cambios, vistas = {}, set()
        for datos in filas:
            fila = {c: "" if datos.get(c) is None else str(datos[c]) for c in ofertas.CAMPOS}
            errores = ofertas.errores_de(fila)
            if errores:
                raise ErrorRegistro("Oferta inválida: " + "; ".join(errores))
            url = ofertas.normalizar_url(fila["url"])
            if url in vistas:
                raise ErrorRegistro("La misma URL aparece más de una vez; no se guardaron cambios.")
            vistas.add(url)
            anterior = self._previas.get(url)
            if not anterior or anterior[1] != fila:
                cambios[url] = fila
        if self._previas.keys() - vistas:
            raise ErrorRegistro("No se puede borrar una oferta ni cambiar su URL de identificación.")
        if not cambios:
            return
        nuevas = {}
        with self._conexion() as con:
            con.execute("BEGIN IMMEDIATE")
            with con:
                for url, fila in cambios.items():
                    # Usamos las mismas reglas del buscador para colisiones entre portales.
                    clave = json.dumps(ofertas.clave_oferta(fila) or (url,), ensure_ascii=False)
                    valores = tuple(fila[c] for c in ofertas.CAMPOS)
                    if url in self._previas:
                        revision, previa = self._previas[url]
                        resultado = con.execute(
                            f"""UPDATE ofertas SET oferta_clave = ?, revision = revision + 1, {ASIGNACIONES}
                            WHERE url_clave = ? AND revision = ?""",
                            (clave, *valores, url, revision),
                        )
                        if resultado.rowcount != 1:
                            raise ErrorRegistro("Otra ejecución ya cambió una oferta. Volvé a leer el registro.")
                        if previa["estado"] != fila["estado"]:
                            self._anotar(con, url, fila, "estado", previa["estado"])
                        elif manual and any(previa[c] != fila[c] for c in ("seguimiento_el", "proximo_paso", "motivo_descarte")):
                            self._anotar(con, url, fila, "seguimiento")
                        nuevas[url] = (revision + 1, fila)
                    else:
                        con.execute(f"INSERT INTO ofertas (url_clave, oferta_clave, {CAMPOS}) VALUES (?, ?, {PARAMETROS})",
                                    (url, clave, *valores))
                        self._anotar(con, url, fila, origen)
                        nuevas[url] = (1, fila)
        self._previas.update(nuevas)


def ahora():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def argumentos(parser):
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument("--db", type=Path, metavar="RUTA", help="usar un registro SQLite local")
    grupo.add_argument("--csv", type=Path, metavar="RUTA", help="usar un registro CSV")


def elegir(args, config=None):
    if args.db is not None:
        return RegistroSQLite(args.db)
    if args.csv is not None:
        return RegistroCSV(args.csv)
    modo = (CONFIG if config is None else config).get("registro", "csv")
    if modo == "sqlite":
        return RegistroSQLite(DB_DEFECTO)
    if modo == "csv":
        return RegistroCSV(ofertas.CSV_DEFECTO)
    raise ErrorRegistro('En config.json, "registro" debe ser "csv" o "sqlite".')


def sin_traza(main):
    """Los errores de base que el usuario puede resolver no requieren una traza de Python."""
    try:
        return main()
    except (ErrorRegistro, OSError) as exc:
        print(f"ERROR: {exc}")
        return 1


def migrar_csv(ruta, destino):
    if not isinstance(destino, RegistroSQLite):
        raise ErrorRegistro("Elegí una base con --db o con el modo sqlite en config.json.")
    ruta = Path(ruta)
    if not ruta.is_file():
        raise ErrorRegistro(f"No existe el CSV de origen: {ruta}")
    origen = ofertas.leer(ruta)
    for n, fila in enumerate(origen, start=2):
        errores = ofertas.errores_de(fila)
        if errores:
            raise ErrorRegistro(f"CSV, línea {n}: {'; '.join(errores)}. No se migró ninguna oferta.")

    filas = destino.leer()
    urls = {ofertas.normalizar_url(f["url"]) for f in filas}
    claves = {ofertas.clave_oferta(f) for f in filas} - {None}
    agregadas, duplicadas = 0, 0
    for fila in origen:
        url, clave = ofertas.normalizar_url(fila["url"]), ofertas.clave_oferta(fila)
        if url in urls or clave in claves:
            duplicadas += 1
            continue
        urls.add(url)
        if clave is not None:
            claves.add(clave)
        filas.append(fila)
        agregadas += 1
    destino.escribir(filas, origen="migrada_csv")
    return agregadas, duplicadas
