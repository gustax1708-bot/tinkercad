// Service worker do CUIDA+
// Estratégia: rede primeiro, cache como reserva (assim você sempre vê a versão nova quando está online).
const CACHE = "cuida-v10";
const CACHE_PREFIX = "cuida-";

// Arquivos guardados na instalação, para o app abrir mesmo sem internet.
const ARQUIVOS = [
  "./",
  "./pages/index.html",
  "./pages/medications.html",
  "./pages/hardware.html",
  "./pages/firmware.html",
  "./pages/docs.html",
  "./pages/workbench.html",
  "./pages/login.html",
  "./pages/profile.html",
  "./pages/privacy.html",
  "./pages/terms.html",
  "./404.html",
  "./favicon.svg",
  "./manifest.json",
  "./assets/css/home.css",
  "./assets/css/hardware.css",
  "./assets/css/firmware.css",
  "./assets/css/fonts.css",
  "./assets/css/pwa.css",
  "./assets/fonts/space-grotesk-latin-400-normal.woff2",
  "./assets/fonts/space-grotesk-latin-500-normal.woff2",
  "./assets/fonts/space-grotesk-latin-600-normal.woff2",
  "./assets/fonts/space-grotesk-latin-700-normal.woff2",
  "./assets/fonts/dm-mono-latin-400-normal.woff2",
  "./assets/images/apple-touch-icon.png",
  "./assets/js/api.js",
  "./assets/js/home.js",
  "./assets/js/care-features.js",
  "./assets/js/hardware.js",
  "./assets/js/firmware.js",
  "./assets/js/pwa.js",
  "./assets/js/lucide.min.js",
  "./assets/images/icon-192.png",
  "./assets/images/icon-512.png",
  "./assets/images/icon-maskable-512.png",
];
const CACHEABLE_PATHS = new Set(
  ARQUIVOS.map((arquivo) => new URL(arquivo, self.registration.scope).pathname)
);
const ADMIN_PATH = new URL("./admin/", self.registration.scope).pathname;

function responseCanBeCached(response, requestUrl) {
  const cacheControl = response.headers.get("Cache-Control") || "";
  const hasVaryWildcard = (response.headers.get("Vary") || "")
    .split(",")
    .some((value) => value.trim() === "*");
  const responseUrl = new URL(response.url || requestUrl);
  return (
    response.ok &&
    response.type !== "opaque" &&
    responseUrl.origin === self.location.origin &&
    !/\b(?:private|no-store)\b/i.test(cacheControl) &&
    !hasVaryWildcard
  );
}

async function cachePublicFile(cache, arquivo) {
  const url = new URL(arquivo, self.registration.scope);
  try {
    const response = await fetch(new Request(url.href, { cache: "no-cache" }));
    if (responseCanBeCached(response, url.href)) {
      await cache.put(url.href, response.clone());
    }
  } catch (error) {
    console.warn("PWA: recurso não armazenado", arquivo, error);
  }
}

self.addEventListener("install", (evento) => {
  evento.waitUntil(
    caches
      .open(CACHE)
      .then(async (cache) => {
        await Promise.all(ARQUIVOS.map((arquivo) => cachePublicFile(cache, arquivo)));
      })
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (evento) => {
  // apaga caches de versões antigas
  evento.waitUntil(
    caches
      .keys()
      .then((nomes) =>
        Promise.all(
          nomes
            .filter((nome) => nome.startsWith(CACHE_PREFIX) && nome !== CACHE)
            .map((nome) => caches.delete(nome))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (evento) => {
  const req = evento.request;
  const url = new URL(req.url);

  // Só mexe em GET do próprio site. API (Render), fontes e outros sites passam direto.
  if (req.method !== "GET" || url.origin !== self.location.origin) return;
  if (
    url.pathname.includes("/api/") ||
    url.pathname.startsWith(ADMIN_PATH) ||
    !CACHEABLE_PATHS.has(url.pathname)
  ) {
    return;
  }

  evento.respondWith(
    fetch(req).then((resposta) => {
      if (responseCanBeCached(resposta, req.url)) {
        evento.waitUntil(
          caches.open(CACHE).then((cache) => cache.put(req, resposta.clone()))
        );
      }
      return resposta;
    }).catch(() =>
      caches.open(CACHE).then((cache) =>
        cache.match(req, { ignoreSearch: true }).then(
          (guardado) =>
            guardado ||
            (req.mode === "navigate"
              ? cache.match(
                  new URL("./pages/index.html", self.registration.scope).href
                )
              : undefined)
        )
      )
    )
  );
});