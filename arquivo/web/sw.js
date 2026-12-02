/* Service worker do PWA /arquivo.
 * - Guarda a "casca" do app para abrir mesmo sem rede (rede primeiro, cache como reserva).
 * - Nunca intercepta a API: os envios vão direto ao servidor.
 * - Recebe arquivos compartilhados pelo Android (share_target) e entrega à página via IndexedDB.
 */
'use strict';

const VERSAO = '1.0.0';
const CACHE = `arquivo-casca-${VERSAO}`;
const CASCA = [
  './',
  'index.html',
  'app.js',
  'styles.css',
  'manifest.webmanifest',
  'icons/icon-192.png',
  'icons/icon-512.png',
  'icons/apple-touch-icon.png',
];

const DB_NOME = 'arquivo-compartilhados';
const DB_STORE = 'arquivos';

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE)
      .then((cache) => cache.addAll(CASCA.map((p) => new Request(p, { cache: 'reload' }))))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const nomes = await caches.keys();
    await Promise.all(nomes.filter((n) => n.startsWith('arquivo-casca-') && n !== CACHE).map((n) => caches.delete(n)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  const escopo = new URL(self.registration.scope).pathname;
  if (!url.pathname.startsWith(escopo)) return;
  const rel = url.pathname.slice(escopo.length);

  if (req.method === 'POST' && rel === 'compartilhar') {
    event.respondWith(receberCompartilhamento(req));
    return;
  }
  if (req.method !== 'GET' || rel.startsWith('api/')) return;
  event.respondWith(redePrimeiro(req));
});

async function redePrimeiro(req) {
  const cache = await caches.open(CACHE);
  try {
    // Sem RequestInit: navegações não aceitam init. O servidor manda no-cache + ETag.
    const resp = await fetch(req);
    if (resp.ok && resp.type === 'basic') cache.put(req, resp.clone());
    return resp;
  } catch (erro) {
    const guardado = await cache.match(req, { ignoreSearch: true });
    if (guardado) return guardado;
    if (req.mode === 'navigate') {
      const casca = await cache.match('./');
      if (casca) return casca;
    }
    throw erro;
  }
}

function abrirDb() {
  return new Promise((resolve, reject) => {
    const pedido = indexedDB.open(DB_NOME, 1);
    pedido.onupgradeneeded = () => pedido.result.createObjectStore(DB_STORE, { autoIncrement: true });
    pedido.onsuccess = () => resolve(pedido.result);
    pedido.onerror = () => reject(pedido.error);
  });
}

async function receberCompartilhamento(req) {
  try {
    const form = await req.formData();
    const arquivos = form.getAll('arquivos').filter((f) => f && typeof f === 'object' && 'size' in f);
    if (arquivos.length) {
      const db = await abrirDb();
      await new Promise((resolve, reject) => {
        const tx = db.transaction(DB_STORE, 'readwrite');
        const store = tx.objectStore(DB_STORE);
        for (const arquivo of arquivos) store.add(arquivo);
        tx.oncomplete = resolve;
        tx.onerror = () => reject(tx.error);
        tx.onabort = () => reject(tx.error);
      });
      db.close();
    }
    return Response.redirect(new URL('./?compartilhado=1', self.registration.scope).href, 303);
  } catch (erro) {
    return Response.redirect(new URL('./?compartilhado=erro', self.registration.scope).href, 303);
  }
}
