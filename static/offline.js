"use strict";
// Armazena só os arquivos públicos necessários para reabrir o formulário.
const NOME = "anotar-publico-v209";
const PAGINA = "/";
const RAPIDO = "/registro-rapido";
const ARQUIVOS = [
  ["/designacao-piloto.js", "/designacao-piloto.js?v=48"],
  ["/territorio-quadras.js", "/territorio-quadras.js?v=1"],
  ["/designacao-piloto.css", "/designacao-piloto.css?v=18"],
  ["/instalar-anotar.js", "/instalar-anotar.js?v=3"],
  ["/campo-visivel.js", "/campo-visivel.js?v=4"],
  ["/disponibilidade.js", "/disponibilidade.js?v=4"],
  ["/registro-rapido.js", "/registro-rapido.js?v=25"],
  ["/nao-em-casa.js", "/nao-em-casa.js?v=53"],
  ["/nc-piloto.css", "/nc-piloto.css?v=20"],
  ["/treinamento.js", "/treinamento.js?v=1"],
  ["/qrcode.js", "/qrcode.js"], ["/agenda.js", "/agenda.js?v=campanha-retornos-21"],
  ["/registros-v2.js", "/registros-v2.js?v=37"], ["/registros-v2.css", "/registros-v2.css?v=24"],
  ["/manifest.webmanifest", "/manifest.webmanifest"],
  ...["icone-192.png","icone-512.png","berguinha.webp","chiminha.webp","chiminha_e_berguinha.webp"].map(x => ["/img/"+x,"/img/"+x])
];
const estaticos = new Set(ARQUIVOS.map(([,url]) => url));
function porRede(url) {
  return fetch(url,{cache:"reload",credentials:"omit",redirect:"error"});
}
self.addEventListener("install", e => e.waitUntil((async () => {
  const c = await caches.open(NOME);
  for (const [k,url] of [[PAGINA,PAGINA],[RAPIDO,RAPIDO],...ARQUIVOS]) {
    const r = await porRede(url);
    if (!r.ok) throw Error("Arquivo offline indisponível");
    await c.put(url,r);
  }
  await self.skipWaiting();
})()));
self.addEventListener("activate", e => e.waitUntil((async () => {
  for (const k of await caches.keys())
    if (k.startsWith("anotar-publico-") && k !== NOME) await caches.delete(k);
  await self.clients.claim();
})()));
self.addEventListener("fetch", e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET" || u.origin !== self.location.origin) return;
  // Convites, senhas, pesquisa, mídia privada e todas as APIs sempre vão à rede.
  const nav = r.mode === "navigate" && (u.pathname === "/" || u.pathname === "/index.html" || u.pathname === RAPIDO) && !u.search;
  if (!nav && !estaticos.has(u.pathname+u.search)) return;
  e.respondWith((async () => {
    try { return await fetch(r,{cache:"no-cache"}); }
    catch (err) {
      const c = await caches.open(NOME), salvo = await c.match(nav && u.pathname !== RAPIDO ? PAGINA : u.pathname+u.search);
      if (salvo) return salvo;
      throw err;
    }
  })());
});
