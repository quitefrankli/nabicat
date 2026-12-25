document.addEventListener('DOMContentLoaded', () => {
    const modalElement = document.getElementById('filePreviewModal');
    if (!modalElement) return;
    const modal = new bootstrap.Modal(modalElement);
    const title = document.getElementById('filePreviewTitle');
    const status = document.getElementById('filePreviewStatus');
    const content = document.getElementById('filePreviewContent');
    const download = document.getElementById('filePreviewDownload');
    let controller;

    function clearPreview() {
        controller?.abort();
        content.querySelectorAll('audio, video').forEach((media) => {
            media.pause();
            media.removeAttribute('src');
            media.load();
        });
        content.replaceChildren();
    }

    function plainText(text) {
        const pre = document.createElement('pre');
        pre.textContent = text;
        return pre;
    }

    // The server escapes raw HTML in the source, so the markup is safe to insert.
    function renderedMarkdown(html, fileUrl) {
        const article = document.createElement('article');
        article.className = 'markdown-preview';
        // Parsed in an inert document so images load only once their URLs are resolved.
        article.append(...new DOMParser().parseFromString(html, 'text/html').body.childNodes);
        // Relative addresses point at files next to this one, not at this page.
        article.querySelectorAll('img[src]').forEach((image) => {
            image.src = resolveUrl(image.getAttribute('src'), fileUrl);
        });
        article.querySelectorAll('a[href]:not([href^="#"])').forEach((link) => {
            link.href = resolveUrl(link.getAttribute('href'), fileUrl);
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
        });
        return article;
    }

    function resolveUrl(address, base) {
        return URL.canParse(address, base) ? new URL(address, base).href : address;
    }

    modalElement.addEventListener('hide.bs.modal', clearPreview);
    document.querySelectorAll('.file-preview-button').forEach((button) => {
        if (button.dataset.previewKind === 'pdf') return;
        button.addEventListener('click', async (event) => {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            clearPreview();
            controller = new AbortController();
            const signal = controller.signal;
            const kind = button.dataset.previewKind;
            title.textContent = button.dataset.previewName;
            download.href = button.dataset.downloadUrl;
            status.textContent = 'Loading preview…';
            modal.show();

            if (kind === 'text' || kind === 'markdown') {
                try {
                    const response = await fetch(button.href, {signal});
                    // A redirect means the login page, not the file.
                    if (!response.ok || response.redirected) {
                        throw new Error('Preview unavailable');
                    }
                    const text = await response.text();
                    if (signal.aborted) return;
                    content.replaceChildren(
                        kind === 'markdown' ? renderedMarkdown(text, button.href) : plainText(text),
                    );
                    status.textContent = response.headers.get('X-Preview-Truncated') === 'true'
                        ? 'Showing the beginning of this file. Download it to read the full contents.' : '';
                } catch (error) {
                    if (!signal.aborted) status.textContent = 'Preview unavailable. You can download this file instead.';
                }
                return;
            }

            const media = document.createElement(kind === 'image' ? 'img' : kind);
            media.hidden = true;
            media.addEventListener(kind === 'image' ? 'load' : 'loadedmetadata', () => {
                if (signal.aborted) return;
                media.hidden = false;
                status.textContent = '';
            }, {signal});
            media.addEventListener('error', () => {
                if (signal.aborted) return;
                media.hidden = true;
                status.textContent = 'This file could not be displayed in your browser. You can download it instead.';
            }, {signal});
            if (kind === 'image') {
                media.alt = button.dataset.previewName;
            } else {
                media.controls = true;
                media.preload = 'metadata';
                media.setAttribute('playsinline', '');
                media.setAttribute('aria-label', button.dataset.previewName);
            }
            content.append(media);
            media.src = button.href;
        });
    });
});
