from pathlib import Path
import sys
import unittest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import avisos

HOY = "2027-02-04"


def aviso(i, **datos):
    return {**dict(url=f"https://example.org/{i}", empresa="Compañía", contacto="a@example.org",
                   estado="nueva", grupo="internacional", fecha=HOY), **datos}


class Avisos(unittest.TestCase):
    def test_solo_los_abiertos_y_elegibles_llegan_al_aviso(self):
        filas = [aviso(1, estado="entrevista", seguimiento_el="2027-02-01"),
                 aviso(2, estado="rechazada", seguimiento_el=HOY),
                 aviso(3, estado="aplicada", seguimiento_el="2027-02-05"),
                 aviso(4), aviso(5, grupo="revisar"), aviso(6, fecha="2027-01-01")]
        eventos = avisos.hoy(filas, HOY)
        self.assertEqual(eventos["fecha"], HOY)
        self.assertEqual(len(eventos["seguimientos"]), 1)
        self.assertEqual(len(eventos["nuevas"]), 1)
        self.assertNotIn("example.org", repr(eventos))
        self.assertNotIn("Compañía", repr(eventos))

    def test_estado_y_mismo_id_no_duplicados_fecha_valida(self):
        filas = [aviso(1, seguimiento_el=HOY),
                 aviso(1, url="https://www.example.org/1/apply?utm_campaign=ficticia", seguimiento_el=HOY),
                 aviso(2, estado="aplicada", seguimiento_el="2027-01-99")]
        self.assertEqual(len(avisos.hoy(filas, HOY)["seguimientos"]), 1)
        self.assertEqual(len(avisos.hoy(filas, HOY)["nuevas"]), 1)
        self.assertEqual(avisos.hoy(filas, "2027-02-03")["seguimientos"], [])


if __name__ == "__main__":
    unittest.main()
