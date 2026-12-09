/**
 * Service worker de Gestión de Obras.
 * - La navegación va a la red (para agarrar cada versión nueva) y, si no hay
 *   red, abre el último index guardado: la app arranca igual sin señal.
 * - Los assets con hash y los íconos salen del caché.
 * - Todo lo que no sea de este origen pasa de largo, sin tocar.
 * - Las respuestas de /api (datos y archivos) nunca se guardan: solo se
 *   cachean /assets/ y archivos por extensión.
 * - El POST de /compartir (menú «Compartir» del teléfono) guarda el archivo y
 *   redirige a /?compartido=1; la app lo levanta desde src/lib/compartir.ts.
 */
const VERSION = 'v14'
const SHELL = `gestion-obras-shell-${VERSION}`
const ASSETS = `gestion-obras-assets-${VERSION}`
/** Archivo compartido desde WhatsApp (misma clave en src/lib/compartir.ts). */
const COMPARTIDO = 'gestion-obras-compartido'
const CLAVE_COMPARTIDO = '/__compartido'
const RUTA_COMPARTIR = '/compartir'
const SHELL_URLS = [
  '/',
  '/index.html',
  '/manifest.webmanifest',
  '/icon-192-rojo.png',
  '/icon-512-rojo.png',
  '/apple-touch-icon-rojo.png',
]

self.addEventListener('install', (e) => {
  e.waitUntil(
    caches
      .open(SHELL)
      .then((c) => c.addAll(SHELL_URLS))
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (e) => {
  e.waitUntil(
    (async () => {
      const keys = await caches.keys()
      await Promise.all(
        keys.filter((k) => k !== COMPARTIDO && !k.endsWith(VERSION)).map((k) => caches.delete(k)),
      )
      await self.clients.claim()
    })(),
  )
})

/** Guarda el archivo que llega del menú Compartir y abre la app en Archivos. */
async function recibirCompartido(req) {
  try {
    const datos = await req.formData()
    let archivo = datos.get('documento')
    if (!(archivo instanceof File) || !archivo.size) {
      // Si el sistema lo manda con otro nombre de campo, sirve igual.
      archivo = null
      for (const valor of datos.values()) {
        if (valor instanceof File && valor.size) {
          archivo = valor
          break
        }
      }
    }
    if (archivo) {
      const cache = await caches.open(COMPARTIDO)
      await cache.put(
        CLAVE_COMPARTIDO,
        new Response(archivo, {
          headers: {
            'content-type': archivo.type || 'application/pdf',
            'x-nombre': encodeURIComponent(archivo.name || 'documento.pdf'),
          },
        }),
      )
    }
  } catch {
    /* si algo falla, la app abre igual y queda el botón «Elegir PDF» */
  }
  return new Response(null, { status: 303, headers: { location: '/?compartido=1' } })
}

self.addEventListener('fetch', (e) => {
  const req = e.request

  const url = new URL(req.url)
  if (url.origin !== self.location.origin) return

  if (req.method === 'POST' && url.pathname === RUTA_COMPARTIR) {
    e.respondWith(recibirCompartido(req))
    return
  }

  if (req.method !== 'GET') return

  if (req.mode === 'navigate') {
    e.respondWith(
      (async () => {
        try {
          const r = await fetch(req)
          const c = await caches.open(SHELL)
          void c.put('/index.html', r.clone())
          return r
        } catch {
          return (await caches.match('/index.html')) ?? (await caches.match('/')) ?? Response.error()
        }
      })(),
    )
    return
  }

  e.respondWith(
    (async () => {
      const cache = await caches.open(ASSETS)
      const hit = await cache.match(req)
      if (hit) return hit
      const r = await fetch(req)
      if (r.ok && (url.pathname.startsWith('/assets/') || /\.(png|svg|css|js|mjs|woff2?)$/.test(url.pathname))) {
        void cache.put(req, r.clone())
      }
      return r
    })(),
  )
})
