document.addEventListener("DOMContentLoaded", function() {
    document.querySelectorAll("form[data-confirm]").forEach(form => {
        form.addEventListener("submit", event => {
            if (!window.confirm(form.dataset.confirm)) event.preventDefault();
        });
    });

    const galleryForms = document.querySelectorAll("[data-gallery-upload-form]");
    galleryForms.forEach(function(galleryForm) {
        const progressWrap = galleryForm.querySelector("[data-gallery-upload-progress]")
            || document.querySelector("[data-gallery-upload-progress]");
        if (!progressWrap) return;
        const progressBar = progressWrap.querySelector("[data-gallery-upload-bar]");
        const progressTrack = progressWrap.querySelector(".loft-upload-progress-track");
        const progressStatus = progressWrap.querySelector("[data-gallery-upload-status]");
        const submitButton = galleryForm.querySelector('[type="submit"]')
            || (galleryForm.id ? document.querySelector(`[type="submit"][form="${galleryForm.id}"]`) : null);
        const setProgress = value => {
            progressBar.style.width = value + "%";
            progressTrack.setAttribute("aria-valuenow", String(value));
        };

        galleryForm.addEventListener("submit", function(e) {
            e.preventDefault();
            progressWrap.hidden = false;
            setProgress(0);
            progressStatus.textContent = "Uploading...";
            if (submitButton) {
                submitButton.disabled = true;
                submitButton.dataset.originalText = submitButton.textContent;
                submitButton.textContent = "Uploading...";
            }

            const xhr = new XMLHttpRequest();
            xhr.open("POST", galleryForm.action);
            xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");
            xhr.upload.addEventListener("progress", function(event) {
                if (!event.lengthComputable) return;
                setProgress(Math.round((event.loaded / event.total) * 100));
                if (event.loaded === event.total) {
                    progressStatus.textContent = "Processing media...";
                    if (submitButton) submitButton.textContent = "Processing...";
                }
            });
            xhr.addEventListener("load", function() {
                let data = {};
                try {
                    data = JSON.parse(xhr.responseText);
                } catch (err) {
                    data = {};
                }
                if (xhr.status >= 200 && xhr.status < 300 && data.redirect_url) {
                    setProgress(100);
                    progressStatus.textContent = "Saved.";
                    window.location.assign(data.redirect_url);
                    return;
                }
                progressStatus.textContent = data.error || "Upload failed.";
                if (submitButton) {
                    submitButton.disabled = false;
                    submitButton.textContent = submitButton.dataset.originalText || "Update post";
                }
            });
            xhr.addEventListener("error", function() {
                progressStatus.textContent = "Upload failed.";
                if (submitButton) {
                    submitButton.disabled = false;
                    submitButton.textContent = submitButton.dataset.originalText || "Update post";
                }
            });
            xhr.send(new FormData(galleryForm));
        });
    });

    const setupGalleryImages = function() {
        const gallery = document.querySelector("[data-gallery-loader]");
        const galleryImages = Array.from(document.querySelectorAll("img[data-gallery-src]"));
        if (!gallery || galleryImages.length === 0) return;

        // Shimmer until the real image (not the placeholder) has loaded.
        galleryImages.forEach(img => {
            const holder = img.closest("figure, .loft-piece-photo");
            holder.classList.add("is-loading");
            img.addEventListener("load", () => {
                if (!img.src.startsWith("data:")) holder.classList.remove("is-loading");
            });
        });

        const concurrency = Number(gallery.dataset.galleryConcurrency);
        const staggerMs = Number(gallery.dataset.galleryStaggerMs);
        const maxRetries = Number(gallery.dataset.galleryMaxRetries);
        const retryDelayMs = Number(gallery.dataset.galleryRetryDelayMs);
        if ([concurrency, staggerMs, maxRetries, retryDelayMs].some(Number.isNaN)) return;
        const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

        const loadImageAttempt = (img, url) => new Promise((resolve, reject) => {
            const onLoad = () => {
                img.removeEventListener("load", onLoad);
                img.removeEventListener("error", onError);
                resolve();
            };
            const onError = () => {
                img.removeEventListener("load", onLoad);
                img.removeEventListener("error", onError);
                reject(new Error("gallery image load failed"));
            };

            img.addEventListener("load", onLoad);
            img.addEventListener("error", onError);
            img.src = url;
        });

        const loadWithRetries = async (img, gallerySrc) => {
            for (let attempt = 0; attempt <= maxRetries; attempt++) {
                const suffix = attempt > 0
                    ? `${gallerySrc.includes("?") ? "&" : "?"}retry=${attempt}&_ts=${Date.now()}`
                    : "";
                try {
                    await loadImageAttempt(img, `${gallerySrc}${suffix}`);
                    return;
                } catch (_) {
                    if (attempt >= maxRetries) return;
                    await sleep(retryDelayMs * (attempt + 1));
                }
            }
        };

        // A few loaders share one queue, so images arrive side by side without
        // flooding the server.
        const queue = [];
        const pending = new Set(galleryImages);
        let activeLoaders = 0;

        const runLoader = async () => {
            activeLoaders++;
            while (queue.length > 0) {
                const img = queue.shift();
                await loadWithRetries(img, img.dataset.gallerySrc);
                await sleep(staggerMs);
            }
            activeLoaders--;
        };

        const enqueueImage = img => {
            if (!pending.has(img)) return;
            pending.delete(img);
            queue.push(img);
            if (activeLoaders < concurrency) runLoader();
        };

        if ("IntersectionObserver" in window) {
            const observer = new IntersectionObserver(entries => {
                for (const entry of entries) {
                    if (!entry.isIntersecting) continue;
                    observer.unobserve(entry.target);
                    enqueueImage(entry.target);
                }
            }, { root: null, rootMargin: "200px 0px", threshold: 0.01 });
            galleryImages.forEach(img => observer.observe(img));
        } else {
            galleryImages.forEach(img => enqueueImage(img));
        }
    };
    setupGalleryImages();

    // Scrapbook pages: nudge every piece a little so each visit looks hand-pinned,
    // and keep the contents card open on screens wide enough to show it beside the board.
    const scrapbook = document.querySelector("[data-scrapbook]");
    if (scrapbook) {
        const maxTilt = Number(scrapbook.dataset.scrapbookMaxTiltDeg);
        const maxOffset = Number(scrapbook.dataset.scrapbookMaxOffsetPx);
        const jitter = max => (Math.random() * 2 - 1) * max;
        if (!Number.isNaN(maxTilt) && !Number.isNaN(maxOffset)) {
            scrapbook.querySelectorAll(".loft-piece").forEach(piece => {
                piece.style.setProperty("--jitter-x", `${jitter(maxOffset)}px`);
                piece.style.setProperty("--jitter-y", `${jitter(maxOffset)}px`);
                piece.style.setProperty("--jitter-r", `${jitter(maxTilt)}deg`);
                piece.style.setProperty("--tape-r", `${jitter(maxTilt * 2)}deg`);
            });
        }

        const contents = scrapbook.querySelector("[data-loft-contents]");
        const wideScreen = window.matchMedia("(min-width: 769px)");
        const syncContents = () => { contents.open = wideScreen.matches; };
        syncContents();
        wideScreen.addEventListener("change", syncContents);
    }

    const videos = Array.from(document.querySelectorAll("[data-loft-video]"));
    const syncSoundButton = video => {
        const container = video.closest(".loft-gallery-video, .loft-edit-tile");
        const button = container && container.querySelector("[data-video-sound]");
        if (!button) return;
        const icon = button.querySelector("i");
        button.setAttribute("aria-pressed", String(!video.muted));
        button.setAttribute("aria-label", video.muted ? "Unmute video" : "Mute video");
        icon.classList.toggle("bi-volume-mute-fill", video.muted);
        icon.classList.toggle("bi-volume-up-fill", !video.muted);
    };

    videos.forEach(video => {
        video.muted = true;
        syncSoundButton(video);
        const container = video.closest(".loft-gallery-video, .loft-edit-tile");
        const button = container && container.querySelector("[data-video-sound]");
        if (button) {
            button.addEventListener("click", () => {
                const shouldUnmute = video.muted;
                videos.forEach(other => {
                    other.muted = true;
                    syncSoundButton(other);
                });
                if (shouldUnmute) {
                    video.muted = false;
                    video.play().catch(() => {});
                }
                syncSoundButton(video);
            });
        }
    });

    const reorderGrid = document.querySelector("[data-reorder-grid]");
    const mediaOrderInput = document.querySelector("[data-media-order]");
    if (reorderGrid && mediaOrderInput) {
        const tiles = () => Array.from(reorderGrid.querySelectorAll("[data-media-item]"));
        const syncOrder = () => {
            const current = tiles();
            mediaOrderInput.value = JSON.stringify(current.map(tile => tile.dataset.mediaItem));
            current.forEach((tile, index) => {
                tile.querySelector("[data-reorder-previous]").disabled = index === 0;
                tile.querySelector("[data-reorder-next]").disabled = index === current.length - 1;
            });
        };

        reorderGrid.addEventListener("click", event => {
            const previous = event.target.closest("[data-reorder-previous]");
            const next = event.target.closest("[data-reorder-next]");
            const button = previous || next;
            if (!button) return;
            const tile = button.closest("[data-media-item]");
            if (previous && tile.previousElementSibling) {
                reorderGrid.insertBefore(tile, tile.previousElementSibling);
            } else if (next && tile.nextElementSibling) {
                reorderGrid.insertBefore(tile.nextElementSibling, tile);
            }
            syncOrder();
            button.focus();
        });

        syncOrder();
    }

    setupMediaViewer();
    setupPostExtras();

    const existingProject = document.getElementById("project-existing");
    const newProject = document.getElementById("project-new");
    if (existingProject && newProject) {
        existingProject.addEventListener("change", () => {
            if (existingProject.value) newProject.value = "";
        });
        newProject.addEventListener("input", () => {
            if (newProject.value) existingProject.value = "";
        });
    }
});

// Full-screen viewer for gallery media: previous/next, keyboard, swipe, counter,
// and the browser back button closes it.
function setupMediaViewer() {
    const feed = document.querySelector(".loft-gallery-feed");
    if (!feed) return;
    const figures = Array.from(feed.querySelectorAll("figure.loft-gallery-photo"));
    if (figures.length === 0) return;
    const items = figures.map(figure => {
        const button = figure.querySelector(".loft-gallery-photo-btn");
        if (button) return { type: "image", src: button.dataset.full };
        return { type: "video", src: figure.querySelector("video source").getAttribute("src") };
    });

    const viewer = document.createElement("div");
    viewer.className = "loft-viewer";
    viewer.hidden = true;
    viewer.setAttribute("role", "dialog");
    viewer.setAttribute("aria-modal", "true");
    viewer.setAttribute("aria-label", "Media viewer");
    viewer.innerHTML = `
        <button type="button" class="loft-viewer-btn loft-viewer-close" aria-label="Close"><i class="bi bi-x-lg"></i></button>
        <button type="button" class="loft-viewer-btn loft-viewer-prev" aria-label="Previous"><i class="bi bi-chevron-left"></i></button>
        <div class="loft-viewer-stage"></div>
        <button type="button" class="loft-viewer-btn loft-viewer-next" aria-label="Next"><i class="bi bi-chevron-right"></i></button>
        <div class="loft-viewer-counter" aria-live="polite"></div>`;
    document.body.appendChild(viewer);
    const stage = viewer.querySelector(".loft-viewer-stage");
    const counter = viewer.querySelector(".loft-viewer-counter");
    let current = 0;

    const createMedia = item => {
        if (item.type === "image") {
            const img = document.createElement("img");
            img.src = item.src;
            img.alt = "";
            return img;
        }
        const video = document.createElement("video");
        Object.assign(video, { src: item.src, loop: true, controls: true, playsInline: true });
        video.play().catch(() => { video.muted = true; video.play().catch(() => {}); });
        return video;
    };

    const show = (index, direction = 0) => {
        current = (index + items.length) % items.length;
        const media = createMedia(items[current]);
        media.className = "loft-viewer-media";
        media.dataset.direction = String(direction);
        stage.replaceChildren(media);
        counter.textContent = `${current + 1} / ${items.length}`;
        const next = items[(current + 1) % items.length];
        if (next.type === "image") new Image().src = next.src;
    };

    const isOpen = () => !viewer.hidden;
    const hide = () => {
        viewer.classList.remove("is-open");
        document.body.classList.remove("loft-viewer-active");
        viewer.hidden = true;
        stage.replaceChildren();
    };
    const open = index => {
        show(index);
        viewer.hidden = false;
        requestAnimationFrame(() => viewer.classList.add("is-open"));
        document.body.classList.add("loft-viewer-active");
        history.pushState({ loftViewer: true }, "");
    };
    const close = () => {
        if (history.state && history.state.loftViewer) history.back();
        else hide();
    };
    window.addEventListener("popstate", () => { if (isOpen()) hide(); });

    feed.addEventListener("click", event => {
        const figure = event.target.closest("figure.loft-gallery-photo");
        if (!figure || event.target.closest("[data-video-sound]")) return;
        open(figures.indexOf(figure));
    });
    viewer.querySelector(".loft-viewer-close").addEventListener("click", close);
    viewer.querySelector(".loft-viewer-prev").addEventListener("click", () => show(current - 1, -1));
    viewer.querySelector(".loft-viewer-next").addEventListener("click", () => show(current + 1, 1));
    viewer.addEventListener("click", event => {
        if (event.target === viewer || event.target === stage) close();
    });
    document.addEventListener("keydown", event => {
        if (!isOpen()) return;
        if (event.key === "Escape") close();
        else if (event.key === "ArrowLeft") show(current - 1, -1);
        else if (event.key === "ArrowRight") show(current + 1, 1);
    });

    let touchStart = null;
    viewer.addEventListener("touchstart", event => {
        touchStart = { x: event.touches[0].clientX, y: event.touches[0].clientY };
    }, { passive: true });
    viewer.addEventListener("touchend", event => {
        if (!touchStart) return;
        const dx = event.changedTouches[0].clientX - touchStart.x;
        const dy = event.changedTouches[0].clientY - touchStart.y;
        touchStart = null;
        if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy)) {
            const direction = dx < 0 ? 1 : -1;
            show(current + direction, direction);
        } else if (dy > 90) {
            close();
        }
    });
}

// Reading progress bar and a share button on templated post pages.
function setupPostExtras() {
    const post = document.querySelector(".post-content .loft-post");
    if (!post) return;

    const bar = document.createElement("div");
    bar.className = "loft-read-progress";
    document.body.appendChild(bar);
    const updateProgress = () => {
        const rect = post.getBoundingClientRect();
        const scrollable = rect.height - window.innerHeight;
        const progress = scrollable > 0 ? Math.min(1, Math.max(0, -rect.top / scrollable)) : 1;
        bar.style.transform = `scaleX(${progress})`;
    };
    window.addEventListener("scroll", updateProgress, { passive: true });
    window.addEventListener("resize", updateProgress);
    updateProgress();

    const header = post.querySelector(".loft-post-header");
    if (!header) return;
    const share = document.createElement("button");
    share.type = "button";
    share.className = "loft-share-btn";
    share.innerHTML = '<i class="bi bi-share" aria-hidden="true"></i> <span>Share</span>';
    const label = share.querySelector("span");
    share.addEventListener("click", async () => {
        const url = window.location.href.split("?")[0];
        try {
            if (navigator.share) {
                await navigator.share({ title: document.title, url });
                return;
            }
            await navigator.clipboard.writeText(url);
            label.textContent = "Link copied";
        } catch (error) {
            if (error.name === "AbortError") return;
            label.textContent = "Couldn't share";
        }
        setTimeout(() => { label.textContent = "Share"; }, 1800);
    });
    header.appendChild(share);
}
