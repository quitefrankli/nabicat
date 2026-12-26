/**
 * Load a page (or submit a mutation that answers with one) and swap in its main
 * content, modals and flash messages, keeping open accordions open.
 */
async function refreshPageContent(url, options = {}, onSwapped = () => {}) {
    const expandedIds = [...document.querySelectorAll('#app-main-content .accordion-collapse.show')].map(el => el.id);
    const response = await fetch(url, options);
    if (!response.ok) {
        const isJson = response.headers.get('Content-Type')?.includes('application/json');
        const { error } = isJson ? await response.json() : {};
        throw new Error(error || 'The update could not be saved.');
    }

    const nextDocument = new DOMParser().parseFromString(await response.text(), 'text/html');
    const swaps = ['app-main-content', 'app-modals', 'app-flash-messages']
        .map(id => [document.getElementById(id), nextDocument.getElementById(id)]);
    if (swaps.some(([, next]) => !next)) throw new Error('The updated page could not be displayed.');

    swaps.forEach(([current, next]) => current.replaceWith(next));
    document.querySelectorAll('.modal-backdrop').forEach(el => el.remove());
    document.body.classList.remove('modal-open');
    document.body.style.removeProperty('padding-right');
    document.body.style.removeProperty('overflow');
    await onSwapped();
    expandedIds.forEach(id => {
        const collapse = document.getElementById(id);
        if (collapse) bootstrap.Collapse.getOrCreateInstance(collapse, { toggle: false }).show();
    });
}

// CSRF protection — runs immediately to patch fetch/XHR before subpage scripts
(function() {
    var token = document.querySelector('meta[name="csrf-token"]')?.content;
    if (!token) return;

    function injectCsrfField(form) {
        if (!form.querySelector('input[name="csrf_token"]')) {
            var i = document.createElement('input');
            i.type = 'hidden'; i.name = 'csrf_token'; i.value = token;
            form.appendChild(i);
        }
    }

    function isNonGetForm(f) {
        return f.method && f.method.toLowerCase() !== 'get';
    }

    // Inject into existing forms once DOM is ready
    function injectExistingForms() {
        document.querySelectorAll('form').forEach(function(f) {
            if (isNonGetForm(f)) injectCsrfField(f);
        });
        // Observe dynamically added forms
        new MutationObserver(function(mutations) {
            mutations.forEach(function(m) {
                m.addedNodes.forEach(function(node) {
                    if (node.nodeType !== 1) return;
                    var forms = node.tagName === 'FORM' ? [node] : node.querySelectorAll('form[method="post"], form[method="POST"]');
                    forms.forEach(injectCsrfField);
                });
            });
        }).observe(document.body, { childList: true, subtree: true });
    }

    if (document.body) {
        injectExistingForms();
    } else {
        document.addEventListener('DOMContentLoaded', injectExistingForms);
    }

    // Intercept fetch
    var _fetch = window.fetch;
    window.fetch = function(url, opts) {
        opts = opts || {};
        var m = (opts.method || 'GET').toUpperCase();
        if (m !== 'GET' && m !== 'HEAD') {
            if (opts.headers instanceof Headers) {
                if (!opts.headers.has('X-CSRFToken')) opts.headers.set('X-CSRFToken', token);
            } else {
                opts.headers = Object.assign({'X-CSRFToken': token}, opts.headers || {});
            }
        }
        return _fetch.call(this, url, opts);
    };

    // Intercept XMLHttpRequest
    var _xhrOpen = XMLHttpRequest.prototype.open;
    var _xhrSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function(method) {
        this._csrfMethod = method;
        return _xhrOpen.apply(this, arguments);
    };
    XMLHttpRequest.prototype.send = function() {
        var m = (this._csrfMethod || 'GET').toUpperCase();
        if (m !== 'GET' && m !== 'HEAD') {
            this.setRequestHeader('X-CSRFToken', token);
        }
        return _xhrSend.apply(this, arguments);
    };
})();
