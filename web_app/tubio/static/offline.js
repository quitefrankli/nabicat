(() => {
    'use strict';

    // Saved-track state for offline playback. Audio is stored by the shared
    // service worker; this module mirrors which sources are saved so the
    // player can skip unsaved tracks offline and the library can mark them.
    const Tubio = window.Tubio = window.Tubio || {};
    const state = {
        available: false,
        savedSources: new Set(),
        usage: 0,
        saving: new Set(),
        budgetNoticeShown: false,
    };

    const manager = () => window.cacheManager;
    const notify = (message, type = 'info') => Tubio.ui?.notify?.(message, type);
    const reportError = (scope, error, context = {}) => {
        Tubio.api?.reportError?.(scope, error, context);
    };

    function isOffline() {
        return navigator.onLine === false;
    }

    function isSaved(item) {
        return state.savedSources.has(item?.dataset.audioSrc);
    }

    function isPlayable(item) {
        return !state.available || !isOffline() || isSaved(item);
    }

    function render() {
        document.body.classList.toggle('tubio-offline-supported', state.available);
        document.querySelectorAll('.playlist-track[data-audio-src]').forEach(item => {
            item.classList.toggle('track-offline', isSaved(item));
        });
        const usage = document.getElementById('tubio-offline-usage');
        if (usage) {
            const format = manager()?.constructor.formatSize || String;
            usage.textContent = `${format(state.usage)} of ${format(manager()?.MAX_CACHE_SIZE || 0)}`;
        }
    }

    async function refresh() {
        state.available = Boolean(manager()?.isAvailable());
        if (state.available) {
            try {
                const { paths, usage } = await manager().savedAudio();
                state.savedSources = new Set(paths);
                state.usage = usage;
            } catch (error) {
                state.available = false;
                reportError('offline-refresh', error);
            }
        }
        render();
    }

    async function save(item) {
        const source = item?.dataset.audioSrc;
        if (!state.available || isOffline() || !source) return false;
        if (state.savedSources.has(source) || state.saving.has(source)) return false;
        state.saving.add(source);
        try {
            const result = await manager().saveAudio(source);
            if (result.saved) {
                await refresh();
            } else if (result.reason === 'budget' && !state.budgetNoticeShown) {
                state.budgetNoticeShown = true;
                notify('Offline storage is full, so new tracks are not being saved.', 'info');
            }
            return result.saved;
        } catch (error) {
            reportError('offline-save', error, { crc: item.dataset.audioCrc });
            return false;
        } finally {
            state.saving.delete(source);
        }
    }

    async function forget(source) {
        if (!state.available || !source) return;
        try {
            await manager().removeFromCache(source);
        } catch (error) {
            reportError('offline-forget', error, { source });
        }
        await refresh();
    }

    async function clearAll() {
        if (!state.available) return;
        try {
            await manager().clearSavedAudio();
            state.budgetNoticeShown = false;
            notify('Saved tracks removed from this device', 'success');
        } catch (error) {
            reportError('offline-clear', error);
            notify('Could not remove saved tracks', 'error');
        }
        await refresh();
    }

    Tubio.offline = { clearAll, forget, isPlayable, isSaved, refresh, render, save };

    window.addEventListener('cacheManagerReady', refresh);
})();
