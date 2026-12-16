/// <reference lib="webworker" />
import {
  precacheAndRoute,
  cleanupOutdatedCaches,
  matchPrecache,
} from "workbox-precaching";
declare const self: ServiceWorkerGlobalScope & {
  __WB_MANIFEST: Array<{
    url: string;
    revision: string | null;
  }>;
};
cleanupOutdatedCaches();
// Only the build's explicit static asset list is cached. There are no runtime cache routes.
precacheAndRoute(self.__WB_MANIFEST);
self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (
    event.request.mode === "navigate" &&
    url.origin === self.location.origin &&
    !url.pathname.startsWith("/api/")
  ) {
    event.respondWith(
      fetch(event.request).catch(async () => {
        return (
          (await matchPrecache("/index.html")) ??
          new Response("Нет подключения", { status: 503 })
        );
      }),
    );
  }
});
