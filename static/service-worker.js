
const CACHE_NAME = 'attendance-system-v4';

const STATIC_FILES = [
    '/static/css/dashboard.css',
    '/static/offline.html',
];

// Install the Service Worker and cache the offline interface.
self.addEventListener('install', (event) => {
    event.waitUntil(
        caches.open(CACHE_NAME)
            .then((cache) => cache.addAll(STATIC_FILES))
            .then(() => self.skipWaiting())
    );
});

// Activate the new Service Worker.
self.addEventListener('activate', (event) => {
    event.waitUntil(
        caches.keys().then((cacheNames) => {
            return Promise.all(
                cacheNames
                    .filter((name) => name !== CACHE_NAME)
                    .map((name) => caches.delete(name))
            );
        }).then(() => self.clients.claim())
    );
});

// Handle attendance lecture-page navigation.
self.addEventListener('fetch', (event) => {
    const request = event.request;
    const url = new URL(request.url);

    // Only handle page navigation requests.
    if (
        request.method !== 'GET' ||
        request.mode !== 'navigate' ||
        url.origin !== self.location.origin
    ) {
        return;
    }

    // Only handle teacher attendance lecture pages.
    const isAttendancePage =
        /^\/attendance\/lecture\/\d+\/?$/.test(url.pathname);

    if (!isAttendancePage) {
        return;
    }

    event.respondWith(
        fetch(request).catch(async () => {
            const cache = await caches.open(CACHE_NAME);
            const offlinePage = await cache.match('/static/offline.html');

            if (offlinePage) {
                return offlinePage;
            }

            return new Response(
                'You are offline and the offline attendance page is unavailable.',
                {
                    status: 503,
                    headers: {
                        'Content-Type': 'text/plain'
                    }
                }
            );
        })
    );
});
