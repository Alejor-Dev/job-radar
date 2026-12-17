# Job Radar International 4.0 · en desarrollo

El perfil de Argentina busca trabajar sin mudarse. Para activarlo, usá `"pais": "Argentina"` y el bloque
`mercados` de `config.example.json`. Sin ese bloque se mantiene el filtro clásico.

- **Remoto internacional desde Argentina** agrupa puestos remotos globales, regionales o con Argentina
  entre los países admitidos. La ubicación del aviso no garantiza que la empresa tenga sede extranjera.
- **Argentina** incluye puestos remotos, híbridos y presenciales. Cuando falta la modalidad, se indica.
- **Por confirmar** separa los puestos remotos sin alcance geográfico. No generan borradores ni entran en
  `agente.py --cola`. El total de candidatos de la búsqueda incluye los avisos por confirmar.
- Se excluyen los trabajos exclusivamente presenciales o híbridos fuera de Argentina y los remotos
  limitados a otros países. Los filtros son heurísticos. Confirmá las condiciones antes de postularte.
- El reporte y el agente vuelven a filtrar los pendientes antiguos usando el texto disponible en el CSV.
  No se borran filas. En modo internacional, incluso con `--enviar`, solo se generan borradores.

- Ejecutá `python scripts/buscar.py --detalle` para generar `candidatos.json` o
  `python scripts/diario.py` para registrar y armar el reporte local.
- Himalayas consulta tanto el país de residencia como páginas internacionales. Get on Board conserva los destinos del anuncio.
  La cobertura depende de las fuentes y de las páginas consultadas.
- Mantené los datos personales en archivos locales. El flujo original de búsqueda diaria en Actions sube
  el CSV y las postulaciones al repositorio. No lo uses con registros personales.
- Pruebas sin red: `python -m unittest discover -s tests`.

## Panel web local (3.0)

~~~bash
python scripts/panel.py --db ofertas.sqlite3
~~~

Abrí **http://127.0.0.1:8765/** en la misma computadora. El panel permite buscar por
empresa, puesto o ubicación, filtrar por alcance y estado, y abrir el detalle con
puntaje, brechas y el historial guardado. Para iniciar con un CSV, pasá `--csv ofertas.csv`.
Si empezás con SQLite desde cero, inicializá la base antes con
`python scripts/ofertas.py --db ofertas.sqlite3 resumen`.

El panel es de solo lectura. No se publica, no descarga vacantes y no muestra tu CV ni
las notas libres o correos del registro. Usá los comandos de seguimiento para registrar
cambios; al recargar el panel se reflejan los datos locales. Cerralo con Ctrl+C.

## Estadísticas y mapa (3.1)

Abrí **Estadísticas** en el panel para ver los mercados mencionados, modalidades,
fuentes y estados del registro local. Una oferta con varios destinos suma una vez
en cada uno; el total de ofertas no es la suma de los mercados. Global y las regiones
no se asignan arbitrariamente a países. Los marcadores no indican la sede del empleador
ni confirman los permisos de trabajo.

No se consulta ningún servicio cartográfico. La silueta equirectangular se generó
simplificando la capa de tierras
[1:110m de Natural Earth](https://github.com/nvkelso/natural-earth-vector/blob/ca96624a56bd078437bca8184e78163e5039ad19/geojson/ne_110m_land.geojson),
[de dominio público](https://www.naturalearthdata.com/about/terms-of-use/).

## Avisos locales del navegador (3.2)

En el panel, elegí **Activar avisos** y, si querés el aviso de escritorio, aceptá el
permiso de tu navegador. Con el panel abierto se revisa cada minuto si hay
seguimientos vencidos o vacantes nuevas guardadas hoy. Una vacante por confirmar
no dispara un aviso de nueva oferta. El aviso de escritorio solo muestra cantidades,
sin nombres, correos ni enlaces. La preferencia queda en ese navegador y se puede pausar.

Si no das permiso o el navegador no soporta avisos de escritorio, el panel muestra
las cantidades al lado del botón. No hay correo, Telegram, servicio externo ni
notificaciones mientras el panel está cerrado. Los avisos no ejecutan una búsqueda
ni cambian el estado de una postulación.

## Preparación con IA local (4.0)

La IA es opcional y no interviene en la búsqueda, el puntaje ni el seguimiento.
Con una oferta guardada podés revisar primero qué datos se usarán:

~~~bash
python scripts/ia.py --db ofertas.sqlite3 https://example.org/oferta --ver-datos
python scripts/ia.py --db ofertas.sqlite3 https://example.org/oferta --modelo qwen2.5:3b
~~~

Reemplazá la URL y el modelo de ejemplo por una oferta guardada y por el nombre de un modelo
GGUF ya instalado en tu [Ollama local](https://docs.ollama.com/). El primer comando solo
muestra campos del aviso. El segundo pide un resumen, preguntas para practicar entrevista y
cosas para confirmar. No abre el CV ni incluye el perfil personal, las notas o los contactos en la consulta. No guarda
la guía y no modifica el registro. Confirmá los requisitos en el aviso original.

La conexión va solo a `127.0.0.1:11434` (podés cambiar el puerto, no la dirección).
No descarga modelos, no sigue redirecciones ni ofrece servicios en la nube. Para reforzar
el modo local, iniciá Ollama con `OLLAMA_NO_CLOUD=1` según su
[configuración oficial](https://docs.ollama.com/faq). No necesitás Ollama para las demás funciones.

## Registro local SQLite

Los comandos siguen usando el CSV por defecto. Para migrar una copia del registro existente sin
alterar el CSV original y probar la nueva base, ejecutá:

```bash
python scripts/ofertas.py --db ofertas.sqlite3 migrar-csv ofertas.csv
python scripts/ofertas.py --db ofertas.sqlite3 list
python scripts/diario.py --db ofertas.sqlite3 --sin-buscar
```

Si empezás desde cero, omití la migración. Para usar siempre SQLite, incluida la tarea
local de Windows, agregá `"registro": "sqlite"` a tu `config.json`. Eso selecciona
`ofertas.sqlite3` junto al proyecto; `--db RUTA` y `--csv RUTA` tienen prioridad.
Usá solo uno de los dos: no se sincronizan entre sí.

La migración conserva los campos y estados existentes y no agrega duplicados ni reemplaza
registros ya presentes. Si encuentra una fila inválida, se detiene sin migrar ninguna.
Las operaciones de SQLite se guardan en transacciones y no pisan cambios simultáneos.
La base y sus archivos auxiliares no se versionan; mantené una copia de seguridad local
con los procesos del radar cerrados.

## Seguimiento manual en 2.4

Después de postularte por tu cuenta, registrá el estado y, si te sirve, cuándo hacer el próximo contacto:

~~~bash
python scripts/ofertas.py --db ofertas.sqlite3 set https://example.org/oferta estado=aplicada seguimiento_el=2027-01-10 "proximo_paso=Consultar por la entrevista"
python scripts/ofertas.py --db ofertas.sqlite3 historial https://example.org/oferta
python scripts/ofertas.py --db ofertas.sqlite3 seguimientos --hasta 2027-01-10
~~~

Sin `--hasta`, muestra los seguimientos pendientes hasta hoy. Para quitar una fecha, asigná
`seguimiento_el=`; las ofertas rechazadas o descartadas no aparecen en la lista.
El historial distingue el registro inicial, la migración desde CSV y los cambios de estado.
También guarda los cambios manuales de fecha o próximo paso. Los estados anteriores a la
migración no se inventan: se conserva solamente el último estado conocido. Ninguno de
estos comandos envía mensajes ni marca el estado por abrir un enlace.

## Ranking y Top 10 de la versión 2.3

Ejecutá `python scripts/diario.py` y abrí `postulaciones/diario-FECHA.md`.
El Top 10 usa la cola pendiente completa, con una entrada por empresa y título.
Las demás variantes permanecen en sus secciones. Los avisos por confirmar no compiten.
El agente y el reporte usan el mismo orden, aunque el agente puede incluir variantes y
omite postulaciones ya preparadas salvo que uses `--rehacer`.

Cada criterio sin datos aporta la mitad de su peso. La cobertura suma los pesos de los
criterios evaluados. Por ejemplo, 74/100 con cobertura del 50% significa que la mitad
del peso dependió de datos disponibles y la otra mitad aportó 25 puntos neutrales.
El puntaje no predice la probabilidad de contratación.

| Criterio | Máximo | Regla |
|---|---:|---|
| Tecnología | 30 | 21 por la proporción de coincidencias y 3 por tecnología coincidente hasta tres |
| Experiencia | 20 | Se descuentan 5 por año faltante hasta llegar a cero |
| Ubicación | 15 | Remoto internacional 15, remoto local 12, híbrido o presencial local 10 |
| Salario | 15 | Con mínimo comparable se asignan 15 si lo alcanza el extremo inferior, 10 si solo lo alcanza el superior y 0 si queda por debajo |
| Inglés | 10 | 10 si alcanza el nivel explícito o si no se requiere inglés, 0 si el nivel es insuficiente |
| Horario | 5 | Proporcional a las horas compartidas hasta ocho |
| Antigüedad | 5 | Hasta 3 días suma 5, hasta 7 suma 4, hasta 30 suma 2 y luego 0 |

En el archivo local `config.json`, completá `ranking.experiencia` en años, `ranking.ingles`
con A1–C2 y `ranking.minimos_mensuales` por moneda. Dejá en `null` lo que no se conozca.
El perfil de ejemplo no supone valores personales. El catálogo amplía las tecnologías
reconocibles. Solo las de `agente.stack` cuentan como propias. Las brechas son menciones
para revisar y pueden corresponder a requisitos opcionales.

Se comparan importes de la misma moneda. Para una banda anual se multiplica el piso mensual
por 12. Sin piso comparable, USD y EUR suman 10 y ARS suma 5 por preferencia de moneda.
No se extrapolan tarifas por hora ni se usa el símbolo $ aislado para deducir una divisa.
Las cifras, niveles y años son estimaciones extraídas del anuncio. Verificá el original.

Con `python scripts/diario.py --sin-buscar` se recalculan los pendientes a partir de los datos
guardados sin consultar las bolsas. Las filas antiguas pueden tener solo un extracto.
Un cambio de catálogo no recupera menciones ausentes de los datos guardados.

## Trabajo desde Argentina en 2.2

Instalá las dependencias con `python -m pip install -r requirements.txt`. En Windows se incluye
`tzdata` para interpretar cambios de horario. Si ya tenés `config.json`, podés copiar las tres claves
siguientes dentro de ese archivo. El ejemplo de La Plata es opcional y el filtro local viene desactivado.

```json
{
  "zona_local": {"provincia": "Buenos Aires", "ciudad": "La Plata", "radio_km": 25},
  "horario_ar": ["09:00", "18:00"],
  "empresas_exterior": ["Sezzle", "GitLab"]
}
```

- Con `radio_km` en `null`, se filtra por provincia o ciudad según los campos que completes.
  Con un radio, la ciudad y la provincia identifican el origen y se admiten destinos de otras provincias
  dentro de ese radio. Solo se aplica a puestos híbridos y presenciales. Las oficinas sin ubicación
  precisa se separan para confirmar. Un filtro activo descarga una vez el catálogo público de
  [GeoRef](https://apis.datos.gob.ar/georef/api/localidades?max=5000&campos=nombre,provincia,centroide)
  en `.localidades.json`. Las distancias son en línea recta entre centros de localidades.
  El cálculo se hace localmente. Para actualizar el catálogo, eliminá ese archivo y repetí la búsqueda.
- `horario_ar` es una ventana diurna de referencia en hora argentina. Por ejemplo, para
  `9 am - 5 pm ET` se muestra la conversión y la cantidad de horas en común en la fecha de consulta.
  ET y PT cambian según la estación. UTC con desplazamiento entero y abreviaturas como EST son fijas.
  No se excluye una oferta por su horario.
- `empresas_exterior` es una lista editable de nombres exactos, sin distinguir mayúsculas.
  Si una empresa de esa lista publica un puesto remoto ubicado en Argentina, se prioriza como internacional.
  Una etiqueta regional indica dónde se admite trabajar y no garantiza el país de la empresa ni la moneda.
- En el CSV y el reporte se muestran señales de contratación, moneda salarial USD o EUR, inglés y horario.
  Una mención de inglés puede no ser obligatoria. El signo $ solo no determina la moneda.
  A igual prioridad y ajuste, se ordena primero por moneda detectada y luego por modalidad contractor.
  Los avisos anteriores conservan los datos originales y pueden tener campos vacíos.
- Nuevas fuentes: [Empleos IT](https://www.empleosit.com.ar/rss/) por RSS,
  [Desde Acá](https://desdeaca.com/trabajos/programador-remoto-argentina) y
  [Zeo Consulting en HiringRoom](https://zeoconsulting.hiringroom.com/jobs) por sus listados públicos,
  además del tablero de Sezzle en Greenhouse. Desde Acá y HiringRoom usan resúmenes de la primera página.
  Los meses de antigüedad se estiman en 30 días y se excluyen al alcanzar el límite configurado.
  Verificá el texto completo en el enlace original.

## Cobertura y seguimiento

La configuración incluye 16 integraciones y 142 entradas entre empresas, búsquedas y portales.
En 2.1 se incorporaron 36 tableros, entre ellos LatamCent, Apply Digital, trivago, HelloFresh, MongoDB y OpenAI.
Una empresa puede ofrecer relocalización para algunos puestos y exigir residencia local en otros.

| Integración nueva | Entrada en fuentes.json | Alcance por ejecución |
|---|---|---|
| [Arbeitnow](https://www.arbeitnow.com/) | `"arbeitnow": [5]` | Hasta cinco páginas configuradas, con un máximo de diez |
| [Jobicy](https://jobicy.com/jobs-rss-feed) | `"jobicy": ["global"]` | Primera página, enlace original y caché local de una hora |
| [Recruitee](https://docs.recruitee.com/reference/offers) | `"recruitee": ["bunq"]` | Ofertas públicas con sus ubicaciones |
| [SmartRecruiters](https://developers.smartrecruiters.com/reference/v1listpostings) | `"smartrecruiters": ["DeliveryHero", "Wise", "BoschGroup"]` | Hasta 500 resúmenes por empresa |

En SmartRecruiters el listado trae título y ubicación. El ajuste queda sin evaluar y las búsquedas por palabras solo ven el título. Abrí la oferta para revisar los requisitos. Para Jobicy, programá como máximo una sincronización por hora fuera del minuto 00 y conservá la atribución y el enlace original.

### Cómo leer el reporte

Después de ejecutar `python scripts/diario.py`, abrí `postulaciones/diario-FECHA.md`.
El informe separa avisos revisados, URLs únicas normalizadas antes de filtrar y vacantes nuevas por portal.
La primera fuente que aporta una candidata aceptada recibe el crédito. Una vacante con varios países aparece en cada destino.
Una URL distinta puede apuntar a la misma vacante. El registro además verifica empresa, título y ubicación.

El archivo local `estado-fuentes.json` conserva los resultados de la última corrida y los contadores consecutivos.
Una fuente vacía respondió sin avisos. Una parcial entregó algunos antes de fallar. Un error sin resultados queda separado.
La siguiente corrida con avisos y sin errores marca la recuperación. Las rachas requieren conservar el archivo entre ejecuciones.
No se activan alertas externas. Si fallan todas las consultas, el proceso devuelve un error.

### Prueba histórica de 2.1 con el filtro anterior, del 16 de diciembre de 2026

Se descargaron respuestas públicas y se reprodujeron localmente con la configuración de ejemplo y el CSV inicialmente vacío.
Se procesaron 17.758 avisos, 17.074 URLs únicas y 947 candidatas para revisión.
Al repetir con las mismas respuestas hubo cero altas nuevas. Los totales dependen de la fecha, las fuentes y los filtros.

## Documentación del proyecto original (modo clásico)

[![Tests](https://github.com/Fabrizio9898/job-radar/actions/workflows/test.yml/badge.svg)](https://github.com/Fabrizio9898/job-radar/actions/workflows/test.yml)

**Tu búsqueda laboral en piloto automático, en tu PC.** Todos los días, a la hora que elijas, una
tarea programada de Windows revisa ~6.000 ofertas de las empresas y bolsas de empleo que vos
definas, descarta las que no son para vos, las registra sin duplicados en un CSV y te deja un
reporte con la cola del día y postulaciones redactadas, listas para revisar.

Sin cuentas, sin login, sin servidores pagos, sin tocar LinkedIn. Python + APIs públicas + el
Programador de tareas de Windows (o GitHub Actions si tu PC está apagada).

**Todo se configura editando dos archivos de texto, sin tocar código:**

| Qué | Dónde |
| --- | --- |
| Hora de la corrida | `instalar.ps1 -Hora 07:30` (o el cron del workflow) |
| Empresas y portales | `fuentes.json`: agregás el nombre de la empresa en Greenhouse, Lever, Ashby o Workable, o una búsqueda en las bolsas |
| Qué puestos sí y cuáles no | `config.json` → `filtros` (seniority, lenguajes, roles) |
| País y región | `config.json` → `pais`, `lugar_si`, `lugar_no` |
| Años de experiencia (mín. y máx.), antigüedad del aviso y palabras clave | `config.json` → `filtros`, o al correr: `--palabras backend --dias 7` |
| Tu stack, tus proyectos, tus textos | `config.json` → `ajuste`, `agente`, `mail` |

![Corrida en la terminal](docs/capturas/01-terminal.png)

## En números

Medido el 8 de diciembre de 2026 en una notebook con Windows 11, corrida completa con la config de ejemplo:

| | |
| --- | --- |
| Ofertas revisadas por corrida | **6.438** de 101 fuentes |
| Candidatas en la primera corrida | 170 (41 con ajuste alto) |
| Segunda corrida | 0 nuevas: 247 reconocidas como ya registradas |
| Duración | **4 min 39 s** (incluye 1 s de pausa entre pedidos) |
| RAM pico | **26 MB** |
| Código | **~1.000 líneas** de Python en 5 archivos (sin contar comentarios ni líneas en blanco) |
| Dependencias | **1** (`scrapling`); el resto es la biblioteca estándar |
| Repo | 16 archivos de código y config, 78 KB |
| LLM / API key | **Ninguna**. Costo: $0 |

### ¿Y career-ops o ai-job-search?

Son excelentes, pero resuelven otra parte del problema. Los dos corren *dentro* de un agente de IA
(Claude Code, Codex...) y se usan de forma interactiva: abrís la sesión y le pedís que busque, evalúe
o arme el CV. job-radar es la capa de abajo: un proceso desatendido, sin LLM, que corre solo todos
los días y te deja la cola lista. Se pueden combinar: job-radar llena `ofertas.csv` y usás tu agente
favorito sobre esa lista.

| | job-radar | career-ops | ai-job-search |
| --- | --- | --- | --- |
| Corre solo todos los días | ✅ Tarea de Windows / Actions | A mano (se puede automatizar) | A mano |
| Necesita IA | ❌ No | ✅ Un CLI de IA | ✅ Claude Pro/Max o API |
| Stack | Python + 1 dependencia | Node.js (+ Playwright, Go opcional) | Claude Code + Python + Bun + LaTeX |
| Fuentes | APIs públicas de ATS + 5 bolsas | Escáner de portales (180+ empresas) | Skills de portales de la comunidad |
| CV a medida / prep. de entrevista | ❌ | ✅ | ✅ |

---

## Qué hace, paso a paso

```
              09:00  Programador de tareas de Windows  (o cron de GitHub Actions)
                                    │
                                    ▼
                             run-diario.bat
                                    │
                                    ▼
┌──────────────────────── scripts/diario.py ─────────────────────────┐
│                                                                    │
│  1. scripts/buscar.py ── descarga ──▶ Greenhouse · Lever · Ashby   │
│                                       Workable · Get on Board      │
│                                       Himalayas · Remotive         │
│                                       Remote OK · Remote Rocketship│
│                                                                    │
│  2. filtra por puesto, seniority, stack, ubicación, antigüedad     │
│     y años pedidos (regex de config.json)                          │
│                                                                    │
│  3. scripts/ofertas.py ── deduplica contra ofertas.csv             │
│     (URL normalizada sin utm/gh_src, o empresa + puesto + ubicación)           │
│                                                                    │
│  4. puntúa el ajuste (alto/medio/bajo) contando tu stack en el aviso│
│                                                                    │
│  5. si el aviso trae un mail humano: arma un .eml con el CV        │
│     adjunto en el idioma del aviso (opcional: lo envía por Gmail)  │
│                                                                    │
│  6. escribe postulaciones/diario-FECHA.md con toda la cola         │
└────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
              scripts/agente.py --cola 5   (cuando vos quieras)
      lee cada aviso, detecta qué pide, qué tenés y qué te falta, elige
      tu proyecto más relevante y redacta el párrafo para el formulario y
      un mensaje de ≤200 caracteres para la invitación de LinkedIn.
```

### Detalles técnicos

- **Sin scraping frágil donde no hace falta.** Greenhouse, Lever, Ashby y Workable exponen las
  ofertas de cada empresa como JSON público (`boards-api.greenhouse.io/v1/boards/{empresa}/jobs`,
  `api.lever.co/v0/postings/{empresa}`, etc.). Agregar una empresa es agregar su slug a
  `fuentes.json`. Solo Remote Rocketship se lee como HTML, con [Scrapling](https://github.com/D4Vinci/Scrapling).
- **Tolerante a fallos.** Cada fuente va en su propio `try`; si un sitio bloquea o cae, se anota en
  "Fuentes sin datos" y la corrida sigue. Pausa de 1 s entre pedidos.
- **Filtros explicables.** Cada oferta descartada suma a un motivo (`puesto`, `seniority o stack`,
  `ubicacion`, `antigua`, `pide mas anos`, `ya registrada`), así ves por qué no te llegó algo y
  afinás las regex.
- **Años pedidos.** El filtro, el ranking y el agente usan el mismo criterio. En rangos como
  «2–6 años», «2 a 6 años» o «2 to 6 years» toman el mínimo (2). Si hay varios requisitos,
  usan el mayor de los mínimos, sin sumarlos. Ignoran expresiones típicas de antigüedad de la
  empresa, como «12 años de trayectoria». Es una estimación: revisá el aviso original.
  No se reescribe la experiencia ya calculada en el CSV a partir de extractos incompletos.
- **CSV como base de datos.** `ofertas.csv` es la fuente de verdad: estado (`nueva → aplicada →
  respondida → entrevista → oferta/rechazada/descartada`), ajuste, verificación, contacto, fechas.
  Escritura atómica (archivo temporal + `replace`) para no corromperlo si se corta la luz.
- **Idioma automático.** Cuenta palabras frecuentes en español e inglés para elegir el CV, el mail
  y el texto en el idioma del aviso.
- **Mails solo a humanos.** Ignora `no-reply@`, `privacy@`, y los mails de soporte de los propios
  agregadores y ATS.
- **Nada se envía por defecto.** Sin `--enviar` solo quedan borradores `.eml` (doble clic, se abren
  en tu cliente de correo con el CV adjunto).
- **Autocomprobación.** `diario.py --test` y `agente.py --test` validan reglas clave antes de cada
  corrida en Actions.

---

## Instalación (Windows, 3 minutos)

Requisitos: Python 3.11+ y Git.

```powershell
git clone https://github.com/TU-USUARIO/job-radar.git
cd job-radar
powershell -ExecutionPolicy Bypass -File instalar.ps1            # a las 09:00
# powershell -ExecutionPolicy Bypass -File instalar.ps1 -Hora 08:30
```

El instalador:
1. crea `.venv` e instala dependencias,
2. copia `config.example.json` a `config.json`,
3. corre la autocomprobación,
4. registra la tarea **JobRadarDiario** en el Programador de tareas (diaria, y si la PC estaba
   apagada a esa hora corre apenas se prende).

Después:

1. **Completá `config.json`** (ver abajo).
2. **Poné tus CV** en `cv/CV_ES.pdf` y `cv/CV_EN.pdf` (o cambiá las rutas en la config).
3. **Ajustá `fuentes.json`** con las empresas que te interesan.
4. Probá: `.\run-diario.bat` y abrí `postulaciones\diario-FECHA.md`.

> En macOS/Linux funciona igual: `python -m venv .venv && .venv/bin/pip install -r requirements.txt`
> y un `cron` que ejecute `.venv/bin/python scripts/diario.py`.

---

## Configuración

### `config.json`

| Clave | Qué controla |
| --- | --- |
| `perfil` | Nombre, mail, portfolio y GitHub que usan los mails y mensajes |
| `cv` | Ruta del CV en español y en inglés |
| `pais` | País para filtrar Get on Board y Himalayas |
| `filtros.puesto_si` / `puesto_no` | Regex sobre el título: qué roles sí y cuáles no (seniority, lenguajes que no usás) |
| `filtros.lugar_si` / `lugar_global` / `lugar_no` | Regex de ubicación: tu región, "worldwide", y exclusiones tipo "US only" |
| `filtros.anos_minimos` / `anos_maximos` | Descarta avisos que piden menos o más años de experiencia (si el aviso no dice años, pasa) |
| `filtros.antiguedad_maxima_dias` | Descarta avisos viejos |
| `filtros.palabras_si` | Lista de regex sobre título + descripción: tienen que aparecer todas. Ej.: `["backend\|api", "node"]` |
| `filtros.palabras_no` | Regex sobre título + descripción: si aparece, se descarta. Ej.: `"wordpress\|php"` |

#### Filtros al correr

Los mismos filtros se pueden pasar en la línea de comandos, a `diario.py` o a `buscar.py`. Se suman a
los de `config.json` y pisan sus valores solo en esa corrida, así probás combinaciones sin editar nada:

```powershell
.venv\Scripts\python scripts\diario.py --palabras backend --dias 7
.venv\Scripts\python scripts\buscar.py --palabras "node,nestjs" --palabras api --sin-palabras "php,wordpress" --anos-min 2 --anos-max 4
```

| Opción | Qué hace |
| --- | --- |
| `--palabras a,b` | Título o descripción con `a` o `b`. Repetida, tiene que cumplir cada una (Y) |
| `--sin-palabras a,b` | Descarta si aparece `a` o `b` |
| `--dias N` | Solo avisos de los últimos N días |
| `--anos-min N` / `--anos-max N` | Rango de años de experiencia pedidos |

Las palabras se buscan al principio de una palabra y sin importar mayúsculas: `api` encuentra "API" y
"APIs", pero `sql` no encuentra "PostgreSQL". Cada descarte suma a su motivo en el resumen
(`sin palabras clave`, `palabra excluida`, `pide menos anos`...), así ves cuánto recorta cada filtro.
| `ajuste.stack` | Regex de tu stack; cuántas coincidencias dan ajuste `alto` / `medio` |
| `agente.stack` / `brecha` | Lo que sabés y lo que no, para el análisis de cada aviso |
| `agente.proyectos` | Tus proyectos y qué palabras del aviso los vuelven relevantes |
| `agente.pitch_*` / `mensaje_*` | Plantillas de texto (`{puesto}`, `{empresa}`, `{stack}`, `{proyecto}`, `{corto}`...) |
| `mail` | Asunto y cuerpo de los mails, en español e inglés |

### `fuentes.json`

```json
{
  "greenhouse": ["gitlab", "vercel"],        // boards.greenhouse.io/<slug>
  "lever":      ["toptal"],                  // jobs.lever.co/<slug>
  "ashby":      ["supabase", "n8n"],         // jobs.ashbyhq.com/<slug>
  "workable":   ["bairesdev"],               // apply.workable.com/<slug>
  "getonbrd":   ["react", "node"],           // búsquedas
  "himalayas":  ["typescript"],
  "remotive":   ["react"],
  "remoteok":   ["node"],
  "remote_rocketship": ["country/argentina/jobs/fullstack-developer/"]
}
```

El slug sale de la URL de la página de empleos de cada empresa.

### Mails automáticos (opcional)

Copiá `.env.example` a `.env`, poné tu Gmail y una
[clave de aplicación](https://myaccount.google.com/apppasswords), y agregá `--enviar --max 8` a
`run-diario.bat` (`"scripts\diario.py" --enviar --max 8`). Solo envía a ofertas con ajuste alto o
medio y nunca más de `--max` por día. Recomendado: dejarlo apagado y revisar los borradores.

---

## Uso diario

```powershell
.\run-diario.bat                                   # corrida completa (lo mismo que la tarea)
.venv\Scripts\python scripts\diario.py --sin-buscar   # rearma el reporte en 2 s

.venv\Scripts\python scripts\agente.py --cola 5       # redacta las 5 mejores pendientes
.venv\Scripts\python scripts\agente.py https://...    # una oferta puntual

.venv\Scripts\python scripts\ofertas.py resumen
.venv\Scripts\python scripts\ofertas.py list --estado nueva --ajuste alto
.venv\Scripts\python scripts\ofertas.py set URL estado=aplicada
.venv\Scripts\python scripts\ofertas.py set URL estado=descartada motivo_descarte="Pide 8 años"
.venv\Scripts\python scripts\ofertas.py add url=... empresa=... puesto=... ajuste=alto
.venv\Scripts\python scripts\ofertas.py validate
```

| Reporte del día | Postulación redactada por el agente |
| --- | --- |
| ![Reporte](docs/capturas/02-reporte.png) | ![Agente](docs/capturas/04-agente.png) |

![ofertas.csv](docs/capturas/05-ofertas-csv.png)

### Qué queda en disco

| Archivo | Contenido |
| --- | --- |
| `ofertas.csv` | Todas las ofertas y su estado. Abrilo en Excel o Sheets |
| `postulaciones/diario-FECHA.md` | La cola del día: enviadas, con mail para revisar, y para aplicar en el link |
| `postulaciones/FECHA/*.eml` | Borradores de mail con el CV adjunto |
| `postulaciones/FECHA/*.md` | Postulaciones redactadas por `agente.py` |
| `postulaciones/historial-diario.log` | Una entrada por corrida |
| `candidatos.json` | Salida cruda de la última búsqueda |

---

## Si la PC está apagada: GitHub Actions

`.github/workflows/buscar.yml` corre la misma búsqueda todos los días en un runner de GitHub (gratis)
y commitea `ofertas.csv` y el reporte del día. Activalo en la pestaña **Actions** y forzá una corrida
con **Run workflow**.

> **Usá un repo privado** para tu búsqueda real (botón *Use this template* → *Private*): el bot
> commitea tus ofertas y tu config.

Algunas bolsas (Remote OK, Himalayas, Remote Rocketship) bloquean IPs de datacenters, así que en
Actions pueden quedar en "Fuentes sin datos". Las APIs de los ATS funcionan siempre.

---

## Reglas que respeta

- Solo páginas y APIs públicas, sin iniciar sesión y sin evadir protecciones. Pausa entre pedidos.
- No automatiza LinkedIn, Indeed ni Computrabajo (riesgo de baneo y contra sus términos).
- Registra cada oferta **antes** de postular y nunca repite una.
- No envía nada sin `--enviar`. Los textos del agente usan solo lo que pusiste en tu config:
  no inventa experiencia.

## Licencia

MIT. Usalo, forkealo, mejoralo. Si conseguís laburo con esto, contalo.
