(function () {
    'use strict';

    function statusText(id, message) {
        const node = document.getElementById(id);
        if (node) node.textContent = message;
    }

    function openPage(url) {
        const links = typeof plugins === 'undefined' ? null : plugins.pjax?.page?.link;
        if (typeof links?.get === 'function' && document.querySelector('[data-dcontainer]')) {
            links.get(url);
        } else {
            window.location.replace(url);
        }
    }

    function pollWhileOpen(element, interval, check) {
        function later(seconds) {
            if (!element.isConnected) return;
            window.setTimeout(async function () {
                if (!element.isConnected) return;
                if (document.hidden) {
                    later(seconds);
                    return;
                }
                const next = await check();
                if (next && element.isConnected) later(next);
            }, seconds * 1000);
        }
        later(interval);
    }

    function initialize() {
        const pairing = document.getElementById('turnkey-pairing');
        if (pairing && !pairing.dataset.active) {
            pairing.dataset.active = '1';
            const form = pairing.querySelector('form');
            const button = form.querySelector('button[type="submit"]');
            const endpoint = form.getAttribute('action');
            const interval = Number(pairing.dataset.interval);
            let checking = false;
            let finished = false;

            async function checkApproval() {
                if (finished || !pairing.isConnected) return 0;
                if (checking) return interval;
                checking = true;
                button.disabled = true;
                try {
                    const values = new URLSearchParams(new FormData(form));
                    values.set('action', 'poll-json');
                    const response = await fetch(endpoint, {method: 'POST', body: values, cache: 'no-store'});
                    const result = await response.json();
                    if (!pairing.isConnected) return 0;
                    if (['linked', 'expired', 'denied', 'replaced'].includes(result.outcome)) {
                        const params = new URLSearchParams({notice: result.outcome});
                        if (pairing.dataset.backup === '1') params.set('return', 'backup');
                        openPage(endpoint + '?' + params);
                        finished = true;
                        return 0;
                    }
                    statusText('turnkey-pairing-status', result.outcome === 'pending'
                        ? 'Waiting for approval.'
                        : 'Could not check approval. Select Check again to retry.');
                    return result.interval || 5;
                } catch (ignored) {
                    statusText('turnkey-pairing-status', 'Could not check approval. Select Check again to retry.');
                    return interval;
                } finally {
                    checking = false;
                    if (!finished) button.disabled = false;
                }
            }

            form.addEventListener('submit', function (event) {
                event.preventDefault();
                event.stopImmediatePropagation();
                checkApproval();
            }, true);
            pollWhileOpen(pairing, interval, checkApproval);
        }

        const provisioning = document.getElementById('turnkey-provisioning');
        if (provisioning && !provisioning.dataset.active) {
            provisioning.dataset.active = '1';
            pollWhileOpen(provisioning, 5, async function () {
                try {
                    const response = await fetch(provisioning.dataset.endpoint, {cache: 'no-store'});
                    const result = await response.json();
                    if (result.state === 'finished' && provisioning.isConnected) {
                        openPage(window.location.href);
                        return 0;
                    }
                } catch (ignored) {
                    // Keep the status visible while the local helper reconnects.
                }
                return 5;
            });
        }

        const certJob = document.getElementById('turnkey-certificate-job');
        const draftKey = document.querySelector('[data-certificate-draft-key]')?.dataset.certificateDraftKey;
        if (document.getElementById('turnkey-certificate-installed')) {
            try { sessionStorage.removeItem(draftKey); } catch (ignored) {}
        }
        if (certJob && !certJob.dataset.active) {
            certJob.dataset.active = '1';
            pollWhileOpen(certJob, 3, async function () {
                try {
                    const response = await fetch(certJob.dataset.endpoint, {cache: 'no-store', signal: AbortSignal.timeout(5000)});
                    const result = await response.json();
                    if (!certJob.isConnected) return 0;
                    if (result.state === 'succeeded' || result.state === 'failed') {
                        if (result.state === 'succeeded') {
                            try { sessionStorage.removeItem(draftKey); } catch (ignored) {}
                        }
                        openPage(certJob.dataset.return);
                        return 0;
                    }
                    if (result.state === 'running' && result.message) {
                        statusText('turnkey-job-message', result.message);
                    }
                } catch (ignored) {
                    statusText('turnkey-job-message', 'Waiting for Webmin to reconnect.');
                }
                return 3;
            });
        }

        const request = document.getElementById('turnkey-certificate-request');
        const confirm = document.getElementById('turnkey-certificate-confirm');
        const draft = request || confirm;
        if (draft && !draft.dataset.active) {
            draft.dataset.active = '1';
            const fields = ['primary', 'additional', 'challenge', 'provider'];
            if (request && request.dataset.draftMode === 'restore') {
                try {
                    const saved = JSON.parse(sessionStorage.getItem(draftKey) || '{}');
                    for (const key of fields) {
                        const field = request.elements.namedItem(key);
                        if (field && typeof saved[key] === 'string') field.value = saved[key];
                    }
                } catch (ignored) {
                    // The server-rendered defaults still work without browser storage.
                }
            }
            draft.addEventListener('submit', function () {
                const saved = {};
                for (const key of fields) {
                    const field = draft.elements.namedItem(key);
                    if (field) saved[key] = field.value;
                }
                try { sessionStorage.setItem(draftKey, JSON.stringify(saved)); } catch (ignored) {}
            }, true);
            if (request) {
                const method = request.elements.namedItem('challenge');
                const provider = request.elements.namedItem('provider');
                const row = provider && provider.closest('tr');
                function update() {
                    if (row) row.hidden = method.value !== 'dns-01';
                }
                method.addEventListener('change', update);
                update();
            }
        }
    }

    initialize();
    // Authentic replaces module content through PJAX and reuses loaded scripts.
    if (window.jQuery && !window.turnkeyPageHook) {
        window.turnkeyPageHook = true;
        window.jQuery(document).on('pjax:end.turnkey', initialize);
    }
}());
