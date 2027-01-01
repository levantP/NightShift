// Network first, so updates show up; the saved copy is used when offline.
const FILES = ["./", "index.html", "manifest.json", "icon-192.png", "icon-512.png"];
self.addEventListener("install", e => e.waitUntil(caches.open("nightshift").then(c => c.addAll(FILES))));
self.addEventListener("fetch", e => {
  if (e.request.method !== "GET") return;
  e.respondWith(fetch(e.request).then(reply => {
    const copy = reply.clone();
    caches.open("nightshift").then(c => c.put(e.request, copy));
    return reply;
  }).catch(() => caches.match(e.request)));
});
