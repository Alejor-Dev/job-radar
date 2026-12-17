"use strict";

(() => {
  const boton = document.querySelector("#activar-avisos");
  const estado = document.querySelector("#estado-avisos");
  if (!boton || !estado) return;

  const clave = "job-radar-avisos-v1";
  const claveVistos = "job-radar-avisos-vistos-v1";
  const permiso = () => "Notification" in window && Notification.permission === "granted";
  const guardar = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };
  const cargar = (k, def) => {
    try { return JSON.parse(localStorage.getItem(k)) ?? def; } catch { return def; }
  };
  let activo = Boolean(cargar(clave, false));
  let vistos = cargar(claveVistos, {});
  let timer;
  let ciclo = 0;

  const cantidad = (n, singular, plural) => n + " " + (n === 1 ? singular : plural);

  function actualizarBoton() {
    boton.textContent = activo ? "Pausar avisos" : "Activar avisos";
    boton.setAttribute("aria-pressed", String(activo));
  }

  async function revisar() {
    const actual = ciclo;
    try {
      const resultado = await fetch("/api/avisos", {cache: "no-store"});
      if (!resultado.ok) throw new Error("registro no disponible");
      const datos = await resultado.json();
      if (!activo || actual !== ciclo) return;
      const anterior = cargar(claveVistos, vistos);
      const seguimientos = new Set(Array.isArray(anterior.seguimientos) ? anterior.seguimientos : []);
      const nuevas = new Set(anterior.fecha === datos.fecha && Array.isArray(anterior.nuevas) ? anterior.nuevas : []);
      const nuevosSeguimientos = datos.seguimientos.filter(id => !seguimientos.has(id)).length;
      const nuevosAvisos = datos.nuevas.filter(id => !nuevas.has(id)).length;
      vistos = {
        fecha: datos.fecha,
        seguimientos: datos.seguimientos,
        nuevas: [...new Set([...nuevas, ...datos.nuevas])],
      };
      guardar(claveVistos, vistos);
      const monto = datos.seguimientos.length;
      const ofertas = datos.nuevas.length;
      estado.textContent = cantidad(monto, "seguimiento pendiente", "seguimientos pendientes") + " · "
        + cantidad(ofertas, "oferta guardada hoy", "ofertas guardadas hoy")
        + (permiso() ? "" : " · avisos solo en el panel");
      if ((nuevosSeguimientos || nuevosAvisos) && permiso()) {
        try {
          const partes = [];
          if (nuevosSeguimientos) partes.push(cantidad(nuevosSeguimientos, "seguimiento pendiente", "seguimientos pendientes"));
          if (nuevosAvisos) partes.push(cantidad(nuevosAvisos, "oferta nueva", "ofertas nuevas"));
          const aviso = new Notification("Job Radar", {
            body: partes.join(" y ") + " para revisar.", tag: "job-radar-local",
          });
          aviso.onclick = () => { window.focus(); aviso.close(); };
        } catch {
          estado.textContent += " · este navegador no mostró el aviso de escritorio";
        }
      }
    } catch {
      if (activo && actual === ciclo) estado.textContent = "No pude leer los avisos. Se volverá a intentar.";
    } finally {
      if (activo && actual === ciclo) timer = setTimeout(revisar, 60000);
    }
  }

  boton.addEventListener("click", async () => {
    activo = !activo;
    ciclo++;
    const actual = ciclo;
    guardar(clave, activo);
    clearTimeout(timer);
    actualizarBoton();
    if (!activo) {
      estado.textContent = "Avisos pausados.";
      return;
    }
    if ("Notification" in window && Notification.permission === "default") {
      try { await Notification.requestPermission(); } catch {}
    }
    if (activo && actual === ciclo) revisar();
  });

  actualizarBoton();
  if (activo) revisar();
})();
