#!/usr/bin/env python3
"""Registro compartido: CSV clásico o SQLite local, sin servicios externos."""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3

import ofertas
from config import CONFIG

DB_DEFECTO = ofertas.CSV_DEFECTO.with_suffix(".sqlite3")
APLICACION = 0x4A524144  # JRAD; no inicializar una base que pertenece a otra aplicación.
VERSION = 1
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

    def escribir(self, filas):
        ofertas.escribir(self.ruta, filas)


class RegistroSQLite:
    argumento = "--db"

    def __init__(self, ruta):
        self.ruta = Path(ruta)
        self._previas = None

    @contextmanager
    def _conexion(self):
        try:
            with closing(sqlite3.connect(self.ruta, timeout=5)) as con:
                con.row_factory = sqlite3.Row
                con.execute("PRAGMA foreign_keys = ON")
                if con.execute("PRAGMA application_id").fetchone()[0] != APLICACION:
                    # BEGIN IMMEDIATE vuelve a comprobar bajo bloqueo si dos procesos estrenan la base.
                    con.execute("BEGIN IMMEDIATE")
                    with con:
                        if con.execute("PRAGMA application_id").fetchone()[0] != APLICACION:
                            ajena = (con.execute("PRAGMA application_id").fetchone()[0]
                                     or con.execute("PRAGMA user_version").fetchone()[0]
                                     or con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone())
                            if ajena:
                                raise ErrorRegistro("El archivo SQLite no es un registro de Job Radar.")
                            con.execute(f"""CREATE TABLE ofertas (
                                id INTEGER PRIMARY KEY,
                                url_clave TEXT NOT NULL UNIQUE,
                                oferta_clave TEXT NOT NULL UNIQUE,
                                revision INTEGER NOT NULL DEFAULT 1,
                                {COLUMNAS}
                            )""")
                            con.execute(f"PRAGMA application_id = {APLICACION}")
                            con.execute(f"PRAGMA user_version = {VERSION}")
                if con.execute("PRAGMA user_version").fetchone()[0] != VERSION:
                    raise ErrorRegistro("Versión de la base incompatible. Actualizá Job Radar o elegí otra base.")
                yield con
        except sqlite3.IntegrityError as exc:
            raise ErrorRegistro("Hay una oferta duplicada; no se guardaron cambios. Volvé a leer el registro.") from exc
        except sqlite3.Error as exc:
            raise ErrorRegistro(f"No se pudo abrir o actualizar la base SQLite: {exc}.") from exc

    def leer(self):
        with self._conexion() as con:
            filas = con.execute(f"SELECT url_clave, revision, {CAMPOS} FROM ofertas ORDER BY id").fetchall()
        self._previas = {f["url_clave"]: (f["revision"], {c: f[c] for c in ofertas.CAMPOS}) for f in filas}
        return [dict(f) for _, f in self._previas.values()]

    def escribir(self, filas):
        """Guarda solo altas y cambios; no pisa ediciones simultáneas ni elimina filas."""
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
                        revision = self._previas[url][0]
                        resultado = con.execute(
                            f"""UPDATE ofertas SET oferta_clave = ?, revision = revision + 1, {ASIGNACIONES}
                            WHERE url_clave = ? AND revision = ?""",
                            (clave, *valores, url, revision),
                        )
                        if resultado.rowcount != 1:
                            raise ErrorRegistro("Otra ejecución ya cambió una oferta. Volvé a leer el registro.")
                        nuevas[url] = (revision + 1, fila)
                    else:
                        con.execute(f"INSERT INTO ofertas (url_clave, oferta_clave, {CAMPOS}) VALUES (?, ?, {PARAMETROS})",
                                    (url, clave, *valores))
                        nuevas[url] = (1, fila)
        self._previas.update(nuevas)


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
    destino.escribir(filas)
    return agregadas, duplicadas
