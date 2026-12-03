/**
 * Service worker for explicitly public, same-origin resources.
 *
 * The route serving this file replaces the configuration placeholders below.
 */

const CACHE_VERSION = __NABICAT_CACHE_VERSION__;
const CACHE_PREFIX = __NABICAT_CACHE_PREFIX__;
const CACHE_NAME = `${CACHE_PREFIX}${CACHE_VERSION}`;
const VERSIONED_STATIC_PATH_PREFIXES = __NABICAT_STATIC_PATH_PREFIXES__;
const PUBLIC_MEDIA_PATH_PREFIXES = __NABICAT_PUBLIC_MEDIA_PATH_PREFIXES__;
const OFFLINE_AUDIO_PATH_PREFIXES = __NABICAT_OFFLINE_AUDIO_PATH_PREFIXES__;

function isVersionedStaticAsset(url) {
    return VERSIONED_STATIC_PATH_PREFIXES.some(
        (prefix) => url.pathname.startsWith(prefix)
    )
        && Boolean(url.searchParams.get('v'));
}

function matchesMediaPath(url, prefixes) {
    return prefixes.some((prefix) => {
        if (!url.pathname.startsWith(prefix)) return false;
        return /^\d+$/.test(url.pathname.slice(prefix.length));
    });
}

function isIntentionallyPublicMedia(url) {
    return matchesMediaPath(url, PUBLIC_MEDIA_PATH_PREFIXES);
}

function isOfflineAudio(url) {
    return url.origin === self.location.origin
        && matchesMediaPath(url, OFFLINE_AUDIO_PATH_PREFIXES)
        && !url.search;
}

function isCacheableResponse(response, requirePublic) {
    if (!response || !response.ok || response.status !== 200) {
        return false;
    }

    const cacheControl = (response.headers.get('cache-control') || '').toLowerCase();
    if (cacheControl.includes('private') || cacheControl.includes('no-store')) {
        return false;
    }
    if (response.headers.has('set-cookie')) {
        return false;
    }
    return !requirePublic || cacheControl.includes('public');
}

async function clearCaches({ keepCurrent = false } = {}) {
    const names = await caches.keys();
    await Promise.all(
        names
            .filter((name) => (
                name.startsWith(CACHE_PREFIX)
                && (!keepCurrent || name !== CACHE_NAME)
            ))
            .map((name) => caches.delete(name))
    );
}

self.addEventListener('install', (event) => {
    event.waitUntil(self.skipWaiting());
});

self.addEventListener('activate', (event) => {
    event.waitUntil(
        clearCaches({ keepCurrent: true }).then(() => self.clients.claim())
    );
});

self.addEventListener('fetch', (event) => {
    const { request } = event;
    const url = new URL(request.url);

    if (url.origin !== self.location.origin || request.method !== 'GET') {
        return;
    }

    if (isOfflineAudio(url)) {
        event.respondWith(serveOfflineAudio(request));
        return;
    }

    if (request.headers.has('Range')) {
        return;
    }

    if (isVersionedStaticAsset(url)) {
        event.respondWith(networkFirst(request, false));
        return;
    }

    if (isIntentionallyPublicMedia(url)) {
        event.respondWith(cacheWithUpdate(request, true, event));
    }
});

async function networkFirst(request, requirePublic) {
    const cache = await caches.open(CACHE_NAME);
    try {
        const response = await fetch(request);
        if (isCacheableResponse(response, requirePublic)) {
            await cache.put(request, response.clone());
        } else {
            await cache.delete(request);
        }
        return response;
    } catch (error) {
        const cached = await cache.match(request);
        if (cached) {
            return cached;
        }
        throw error;
    }
}

async function cacheWithUpdate(request, requirePublic, event) {
    const cache = await caches.open(CACHE_NAME);
    const cached = await cache.match(request);
    const networkResponse = fetch(request).then(async (response) => {
        if (isCacheableResponse(response, requirePublic)) {
            await cache.put(request, response.clone());
        } else {
            await cache.delete(request);
        }
        return response;
    });

    if (cached) {
        event.waitUntil(networkResponse.catch(() => undefined));
        return cached;
    }
    return networkResponse;
}

/**
 * Serve saved audio, including the ranged requests media elements send.
 * Unsaved audio passes straight through to the network and is not cached:
 * audio enters the cache only through the budgeted saveAudio message.
 */
async function serveOfflineAudio(request) {
    const cache = await caches.open(CACHE_NAME);
    const cached = await cache.match(request.url);
    if (!cached) {
        return fetch(request);
    }

    const range = request.headers.get('Range');
    if (!range) {
        return cached;
    }

    const blob = await cached.blob();
    const bounds = parseByteRange(range, blob.size);
    if (!bounds) {
        return new Response(null, {
            status: 416,
            headers: { 'Content-Range': `bytes */${blob.size}` },
        });
    }
    const [start, end] = bounds;
    return new Response(blob.slice(start, end + 1), {
        status: 206,
        headers: {
            'Accept-Ranges': 'bytes',
            'Content-Length': String(end - start + 1),
            'Content-Range': `bytes ${start}-${end}/${blob.size}`,
            'Content-Type': cached.headers.get('Content-Type')
                || 'application/octet-stream',
        },
    });
}

/** Parse a single-range "bytes=" header into inclusive [start, end]. */
function parseByteRange(header, size) {
    const match = /^bytes=(\d*)-(\d*)$/.exec(header.trim());
    if (!match || (!match[1] && !match[2]) || size === 0) {
        return null;
    }
    if (!match[1]) {
        const length = Math.min(Number(match[2]), size);
        return length > 0 ? [size - length, size - 1] : null;
    }
    const start = Number(match[1]);
    const end = match[2] ? Math.min(Number(match[2]), size - 1) : size - 1;
    return start <= end ? [start, end] : null;
}

function responseSize(response) {
    const length = Number(response.headers.get('Content-Length'));
    return Number.isFinite(length) && length >= 0 ? length : null;
}

async function cacheUsage(cache, requests = null) {
    let usage = 0;
    for (const request of requests ?? await cache.keys()) {
        const response = await cache.match(request);
        if (!response) continue;
        usage += responseSize(response) ?? (await response.blob()).size;
    }
    return usage;
}

async function storageHeadroom() {
    if (!self.navigator.storage?.estimate) {
        return Infinity;
    }
    const { quota = Infinity, usage = 0 } = await self.navigator.storage.estimate();
    return quota - usage;
}

// Saves run one at a time so concurrent plays cannot both pass the budget check.
let saveQueue = Promise.resolve();

function enqueueSave(url, maxBytes) {
    const run = saveQueue.then(() => saveAudio(url, maxBytes));
    saveQueue = run.catch(() => undefined);
    return run;
}

async function saveAudio(url, maxBytes) {
    const target = new URL(url, self.location.origin);
    if (!isOfflineAudio(target)) {
        return { saved: false, reason: 'invalid_url' };
    }
    const cache = await caches.open(CACHE_NAME);
    if (await cache.match(target.href)) {
        return { saved: true, reason: 'already_saved' };
    }

    let response;
    try {
        // Bypass the HTTP cache: it may answer with the media element's
        // partial (206) entry instead of the whole file.
        response = await fetch(target.href, {
            cache: 'no-store',
            credentials: 'same-origin',
        });
    } catch (error) {
        return { saved: false, reason: 'network' };
    }
    if (!isCacheableResponse(response, true)) {
        await response.body?.cancel();
        return { saved: false, reason: 'not_cacheable' };
    }
    if (responseSize(response) === null) {
        const blob = await response.blob();
        response = new Response(blob, {
            status: response.status,
            headers: [...response.headers, ['Content-Length', String(blob.size)]],
        });
    }

    const size = responseSize(response);
    const limit = Number(maxBytes);
    if (
        !(limit > 0)
        || (await cacheUsage(cache)) + size > limit
        || size > (await storageHeadroom())
    ) {
        await response.body?.cancel();
        return { saved: false, reason: 'budget' };
    }
    try {
        await cache.put(target.href, response);
    } catch (error) {
        return { saved: false, reason: 'budget' };
    }
    return { saved: true, reason: 'saved' };
}

async function savedAudioKeys(cache) {
    return (await cache.keys()).filter(
        (request) => isOfflineAudio(new URL(request.url))
    );
}

async function listSavedAudio() {
    const cache = await caches.open(CACHE_NAME);
    const keys = await savedAudioKeys(cache);
    return {
        paths: keys.map((request) => new URL(request.url).pathname),
        usage: await cacheUsage(cache, keys),
    };
}

async function clearSavedAudio() {
    const cache = await caches.open(CACHE_NAME);
    const keys = await savedAudioKeys(cache);
    await Promise.all(keys.map((request) => cache.delete(request)));
    return { success: true };
}

self.addEventListener('message', (event) => {
    const data = event.data || {};
    const port = event.ports[0];

    if (data.action === 'clearCache') {
        event.waitUntil(
            clearCaches().then(() => port?.postMessage({ success: true }))
        );
        return;
    }

    if (data.action === 'removeFromCache') {
        event.waitUntil(
            caches.open(CACHE_NAME)
                .then((cache) => cache.delete(data.url))
                .then(() => port?.postMessage({ success: true }))
        );
        return;
    }

    if (data.action === 'saveAudio') {
        event.waitUntil(
            enqueueSave(data.url, data.maxBytes)
                .catch(() => ({ saved: false, reason: 'error' }))
                .then((result) => port?.postMessage(result))
        );
        return;
    }

    if (data.action === 'listSavedAudio') {
        event.waitUntil(
            listSavedAudio().then((result) => port?.postMessage(result))
        );
        return;
    }

    if (data.action === 'clearSavedAudio') {
        event.waitUntil(
            clearSavedAudio().then((result) => port?.postMessage(result))
        );
        return;
    }

    if (data.action === 'getCacheSize') {
        event.waitUntil(
            getCacheSize().then((result) => port?.postMessage(result))
        );
        return;
    }

    port?.postMessage({ error: 'Unknown action' });
});

async function getCacheSize() {
    const usage = await cacheUsage(await caches.open(CACHE_NAME));
    const estimate = await navigator.storage.estimate();
    return { usage, quota: estimate.quota || 0 };
}
