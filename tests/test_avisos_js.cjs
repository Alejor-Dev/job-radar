"use strict";

const {readFileSync} = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const assert = require("node:assert/strict");

const fuente = readFileSync(path.join(__dirname, "../scripts/avisos.js"), "utf8");
const datos = {fecha:"2027-02-01", seguimientos:["uno:2027-01-29"], nuevas:["dos"]};

async function probar() {
  const storage = new Map();
  const avisos = [];
  let peticiones = 0, preguntas = 0, pendiente;
  const boton = {
    textContent:"",
    setAttribute(nombre, valor) { this[nombre]=valor; },
    addEventListener(_nombre, fn) { this.click=fn; },
  };
  const estado = {textContent:""};
  class Notification {
    static permission = "default";
    static async requestPermission() { preguntas++; this.permission = "granted"; return this.permission; }
    constructor(titulo, opciones) { avisos.push({titulo, ...opciones}); }
  }
  vm.runInNewContext(fuente, {
    document:{querySelector: s => s==="#activar-avisos" ? boton : estado},
    window:{Notification}, Notification,
    localStorage:{getItem: k => storage.get(k) ?? null, setItem: (k,v) => storage.set(k,v)},
    async fetch(url) {
      assert.equal(url, "/api/avisos");
      peticiones++;
      return {ok:true, async json() {return datos;}};
    },
    setTimeout(fn, ms) { assert.equal(ms,60000); pendiente=fn; return 1; },
    clearTimeout() { pendiente=undefined; },
  });
  const refrescar = () => new Promise(resolve => setImmediate(resolve));
  assert.equal(peticiones, 0);
  assert.equal(preguntas, 0);
  await boton.click();
  await refrescar();
  assert.equal(preguntas, 1);
  assert.equal(peticiones, 1);
  assert.equal(avisos.length, 1);
  assert.match(estado.textContent, /1 seguimiento pendiente.*1 oferta guardada/);
  assert.doesNotMatch(avisos[0].body, /uno|dos/);
  await pendiente();
  assert.equal(avisos.length, 1);
  datos.nuevas.push("tres");
  await pendiente();
  assert.equal(avisos.length, 2);
  assert.match(avisos[1].body, /^1 oferta nueva para revisar\.$/);
  await boton.click();
  assert.equal(pendiente,undefined);
  assert.equal(boton["aria-pressed"],"false");
  assert.equal(estado.textContent,"Avisos pausados.");
  console.log("Avisos: consentimiento, privacidad, sin repetición y pausa verificados.");
}
probar().catch(e => {console.error(e);process.exitCode=1;});
