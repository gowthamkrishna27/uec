(function (window, document) {
    "use strict";

    var ACTIVE_KEY = 'uec_lb_active_v1';
    var COOLDOWN_KEY = 'uec_lb_cooldowns_v1';
    var ACTIVE_TTL_MS = 3 * 60 * 1000;
    var COOLDOWN_MS = 30 * 1000;
    var REQUEST_TIMEOUT_MS = 9000;
    var HEALTH_TIMEOUT_MS = 4500;

    function normalizeUrl(raw) {
        return String(raw || '').trim().replace(/\/+$/, '');
    }

    function splitUrls(val) {
        if (Array.isArray(val)) {
            return val.map(normalizeUrl).filter(Boolean);
        }
        if (typeof val === 'string' && val.trim()) {
            return val.split(',').map(normalizeUrl).filter(Boolean);
        }
        return [];
    }

    function resolvePool() {
        var urls = [];
        var seen = {};
        function pushUnique(u) {
            if (u && !seen[u]) {
                seen[u] = true;
                urls.push(u);
            }
        }

        splitUrls(window.UEC_API_BASES).forEach(pushUnique);
        splitUrls(window.UEC_API_BASE).forEach(pushUnique);

        var metaBases = document.querySelector('meta[name="uec-api-bases"]');
        if (metaBases && metaBases.getAttribute('content')) {
            splitUrls(metaBases.getAttribute('content')).forEach(pushUnique);
        }
        var metaBase = document.querySelector('meta[name="uec-api-base"]');
        if (metaBase && metaBase.getAttribute('content')) {
            splitUrls(metaBase.getAttribute('content')).forEach(pushUnique);
        }

        if (urls.length) {
            return urls;
        }

        var loc = window.location;
        if (loc.protocol === 'file:') {
            return ['http://127.0.0.1:8000'];
        }
        if ((loc.hostname === '127.0.0.1' || loc.hostname === 'localhost') && loc.port && loc.port !== '8000') {
            return [loc.protocol + '//' + loc.hostname + ':8000'];
        }
        return [''];
    }

    var pool = resolvePool();
    var rrCursor = 0;
    var probePromise = null;
    var nodeStats = {};

    function readJsonStorage(key, fallback) {
        try {
            var raw = window.sessionStorage.getItem(key);
            return raw ? JSON.parse(raw) : fallback;
        } catch (_err) {
            return fallback;
        }
    }

    function writeJsonStorage(key, value) {
        try {
            window.sessionStorage.setItem(key, JSON.stringify(value));
        } catch (_err) {}
    }

    function getCooldowns() {
        var map = readJsonStorage(COOLDOWN_KEY, {});
        var now = Date.now();
        var clean = {};
        Object.keys(map || {}).forEach(function (k) {
            if (Number(map[k]) > now) {
                clean[k] = Number(map[k]);
            }
        });
        return clean;
    }

    function isCoolingDown(baseUrl) {
        var cooldowns = getCooldowns();
        return Boolean(cooldowns[baseUrl] && cooldowns[baseUrl] > Date.now());
    }

    function reportFailure(baseUrl, reason) {
        if (pool.length <= 1) {
            return;
        }
        var cooldowns = getCooldowns();
        cooldowns[baseUrl] = Date.now() + COOLDOWN_MS;
        writeJsonStorage(COOLDOWN_KEY, cooldowns);
        nodeStats[baseUrl] = { ok: false, reason: String(reason || 'error'), updatedAt: Date.now() };

        var active = readJsonStorage(ACTIVE_KEY, null);
        if (active && active.url === baseUrl) {
            try {
                window.sessionStorage.removeItem(ACTIVE_KEY);
            } catch (_err) {}
        }
    }

    function markHealthy(baseUrl, latencyMs, makeActive) {
        var cooldowns = getCooldowns();
        if (cooldowns[baseUrl]) {
            delete cooldowns[baseUrl];
            writeJsonStorage(COOLDOWN_KEY, cooldowns);
        }
        nodeStats[baseUrl] = { ok: true, latencyMs: latencyMs, updatedAt: Date.now() };
        if (makeActive !== false) {
            writeJsonStorage(ACTIVE_KEY, { url: baseUrl, ts: Date.now(), latencyMs: latencyMs });
        }
    }

    function getHealthyPool() {
        var cooldowns = getCooldowns();
        var healthy = pool.filter(function (u) {
            return !(cooldowns[u] && cooldowns[u] > Date.now());
        });
        return healthy.length ? healthy : pool.slice();
    }

    function getActiveBase() {
        if (pool.length <= 1) {
            return pool[0] || '';
        }
        var strategy = String(window.UEC_LB_STRATEGY || 'latency').toLowerCase();
        var healthy = getHealthyPool();

        if (strategy === 'round-robin') {
            var picked = healthy[rrCursor % healthy.length];
            rrCursor = (rrCursor + 1) % healthy.length;
            return picked;
        }

        if (strategy === 'failover') {
            return healthy[0];
        }

        var cached = readJsonStorage(ACTIVE_KEY, null);
        if (
            cached &&
            typeof cached.url === 'string' &&
            healthy.indexOf(cached.url) !== -1 &&
            (Date.now() - Number(cached.ts || 0)) < ACTIVE_TTL_MS
        ) {
            return cached.url;
        }
        return healthy[0];
    }

    function getWsBase(preferredHttpBase) {
        var base = preferredHttpBase !== undefined ? preferredHttpBase : getActiveBase();
        if (base) {
            return base.replace(/^http/i, 'ws');
        }
        var proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        return proto + '//' + window.location.host;
    }

    function timedFetch(url, options, timeoutMs) {
        var opts = Object.assign({}, options || {});
        if (opts.signal || typeof window.AbortController !== 'function') {
            return window.fetch(url, opts);
        }
        var ctrl = new window.AbortController();
        opts.signal = ctrl.signal;
        var timer = setTimeout(function () {
            ctrl.abort();
        }, timeoutMs || REQUEST_TIMEOUT_MS);
        return window.fetch(url, opts).finally(function () {
            clearTimeout(timer);
        });
    }

    function probeSingle(baseUrl, fastestState) {
        var started = Date.now();
        return timedFetch(baseUrl + '/api/health', { cache: 'no-store' }, HEALTH_TIMEOUT_MS)
            .then(function (res) {
                if (!res.ok) {
                    throw new Error('HTTP ' + res.status);
                }
                var latency = Date.now() - started;
                var isBest = !fastestState || latency < fastestState.bestLatency;
                if (fastestState && isBest) {
                    fastestState.bestLatency = latency;
                }
                markHealthy(baseUrl, latency, isBest);
                return { url: baseUrl, ok: true, latencyMs: latency };
            })
            .catch(function (err) {
                reportFailure(baseUrl, err && err.message ? err.message : 'unreachable');
                return { url: baseUrl, ok: false, error: (err && err.message) || 'unreachable' };
            });
    }

    function probeAll() {
        if (pool.length <= 1) {
            return Promise.resolve([{ url: pool[0] || '', ok: true, latencyMs: 0 }]);
        }
        if (probePromise) {
            return probePromise;
        }
        var fastestState = { bestLatency: Infinity };
        probePromise = Promise.all(pool.map(function (u) { return probeSingle(u, fastestState); })).then(function (results) {
            probePromise = null;
            var okNodes = results.filter(function (r) { return r.ok; });
            if (okNodes.length) {
                okNodes.sort(function (a, b) { return a.latencyMs - b.latencyMs; });
                markHealthy(okNodes[0].url, okNodes[0].latencyMs, true);
            }
            return results;
        }, function (err) {
            probePromise = null;
            throw err;
        });
        return probePromise;
    }

    function buildCandidateOrder() {
        var first = getActiveBase();
        var healthy = getHealthyPool();
        var order = [first];
        healthy.forEach(function (u) {
            if (order.indexOf(u) === -1) {
                order.push(u);
            }
        });
        pool.forEach(function (u) {
            if (order.indexOf(u) === -1) {
                order.push(u);
            }
        });
        return order;
    }

    function isGatewayFailoverStatus(statusCode) {
        return statusCode === 502 || statusCode === 503 || statusCode === 504;
    }

    function balancedFetch(path, options) {
        var candidates = buildCandidateOrder();
        var idx = 0;

        function attempt() {
            var baseUrl = candidates[idx];
            var hasFallback = idx + 1 < candidates.length;
            var started = Date.now();
            var req = hasFallback
                ? timedFetch(baseUrl + path, options, REQUEST_TIMEOUT_MS)
                : window.fetch(baseUrl + path, Object.assign({}, options || {}));
            return req
                .then(function (res) {
                    if (isGatewayFailoverStatus(res.status) && hasFallback) {
                        reportFailure(baseUrl, 'HTTP ' + res.status);
                        idx += 1;
                        return attempt();
                    }
                    if (res.status < 500) {
                        if (pool.length > 1 && String(window.UEC_LB_STRATEGY || 'latency').toLowerCase() !== 'round-robin') {
                            markHealthy(baseUrl, Date.now() - started, true);
                        }
                    }
                    return res;
                })
                .catch(function (err) {
                    reportFailure(baseUrl, err && err.message ? err.message : 'network');
                    if (hasFallback) {
                        idx += 1;
                        return attempt();
                    }
                    throw err;
                });
        }

        return attempt();
    }

    if (pool.length > 1) {
        var cached = readJsonStorage(ACTIVE_KEY, null);
        if (!cached || (Date.now() - Number(cached.ts || 0)) >= ACTIVE_TTL_MS) {
            probeAll().catch(function () {});
        }
    }

    window.UECBalancer = {
        getPool: function () {
            return pool.slice();
        },
        getActiveBase: getActiveBase,
        getWsBase: getWsBase,
        fetch: balancedFetch,
        probeAll: probeAll,
        reportFailure: reportFailure,
        isCoolingDown: isCoolingDown,
        setBackends: function (urls) {
            var next = splitUrls(urls);
            if (next.length) {
                pool = next;
                rrCursor = 0;
                try {
                    window.sessionStorage.removeItem(ACTIVE_KEY);
                    window.sessionStorage.removeItem(COOLDOWN_KEY);
                } catch (_err) {}
            }
            return pool.slice();
        },
        getStatus: function () {
            return {
                strategy: String(window.UEC_LB_STRATEGY || 'latency').toLowerCase(),
                pool: pool.slice(),
                activeBase: getActiveBase(),
                cooldowns: getCooldowns(),
                nodes: Object.assign({}, nodeStats)
            };
        }
    };
})(window, document);
