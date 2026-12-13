(function (window, $) {
    "use strict";

    var currentUser = null;
    var firebaseConfig = null;
    var firebaseEnabled = false;
    var razorpayEnabled = false;
    var razorpayKeyId = '';
    var configLoaded = false;
    var firebaseSdkPromise = null;
    var razorpaySdkPromise = null;
    var backendStatePromise = null;
    var authListeners = [];
    var toastTimer = null;

    var SESSION_TOKEN_KEY = 'uec_session_token';
    var CONFIG_CACHE_KEY = 'uec_cfg_v1';
    var CONFIG_CACHE_TTL_MS = 5 * 60 * 1000;

    function resolveApiBase() {
        if (window.UEC_API_BASE) {
            return String(window.UEC_API_BASE).replace(/\/+$/, '');
        }
        var metaBase = document.querySelector('meta[name="uec-api-base"]');
        if (metaBase && metaBase.getAttribute('content')) {
            return String(metaBase.getAttribute('content')).trim().replace(/\/+$/, '');
        }
        var loc = window.location;
        if (loc.protocol === 'file:') {
            return 'http://127.0.0.1:8000';
        }
        if ((loc.hostname === '127.0.0.1' || loc.hostname === 'localhost') && loc.port && loc.port !== '8000') {
            return loc.protocol + '//' + loc.hostname + ':8000';
        }
        return '';
    }

    function getApiBase() {
        if (window.UECBalancer && typeof window.UECBalancer.getActiveBase === 'function') {
            return window.UECBalancer.getActiveBase();
        }
        return resolveApiBase();
    }

    function getStoredToken() {
        if (!getApiBase()) {
            return '';
        }
        try {
            return window.localStorage.getItem(SESSION_TOKEN_KEY) || '';
        } catch (_err) {
            return '';
        }
    }

    function setStoredToken(token) {
        if (!getApiBase()) {
            return;
        }
        try {
            if (token) {
                window.localStorage.setItem(SESSION_TOKEN_KEY, token);
            } else {
                window.localStorage.removeItem(SESSION_TOKEN_KEY);
            }
        } catch (_err) {}
    }

    function getWsBase() {
        if (window.UECBalancer && typeof window.UECBalancer.getWsBase === 'function') {
            return window.UECBalancer.getWsBase();
        }
        var active = getApiBase();
        if (active) {
            return active.replace(/^http/i, 'ws');
        }
        var proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        return proto + '//' + window.location.host;
    }

    function apiFetch(path, options) {
        var opts = options || {};
        opts.credentials = 'include';
        var headers = Object.assign({}, opts.headers || {});
        if (opts.body && !headers['Content-Type']) {
            headers['Content-Type'] = 'application/json';
        }
        var token = getStoredToken();
        if (token && !headers.Authorization) {
            headers.Authorization = 'Bearer ' + token;
        }
        opts.headers = headers;
        if (window.UECBalancer && typeof window.UECBalancer.fetch === 'function') {
            return window.UECBalancer.fetch(path, opts);
        }
        return fetch(getApiBase() + path, opts);
    }

    function showToast(message) {
        var $toast = $('#uecAuthToast');
        if (!$toast.length) {
            $toast = $('<div id="uecAuthToast" class="uec-auth-toast" role="status" aria-live="polite"></div>');
            $('body').append($toast);
        }
        $toast.text(message).addClass('is-visible');
        clearTimeout(toastTimer);
        toastTimer = setTimeout(function () {
            $toast.removeClass('is-visible');
        }, 3500);
    }

    function getGoogleIgn(user) {
        if (!user) {
            return '';
        }
        var raw = user.name || user.displayName || (user.email ? user.email.split('@')[0] : 'UEC Member');
        return $.trim(raw).slice(0, 24);
    }

    function shortName(user) {
        var first = getGoogleIgn(user).split(/\s+/)[0] || 'Member';
        return first.length > 14 ? first.slice(0, 14) : first;
    }

    function closeNavMenu() {
        $('.uec-nav-menu').removeClass('is-open');
    }

    function syncAdminNavItem(user) {
        $('.uec-nav-menu').each(function () {
            var $menu = $(this);
            var $adminLink = $menu.find('.uec-admin-menu-link');
            if (user && user.isAdmin) {
                if (!$adminLink.length) {
                    $menu.prepend('<a href="admin.html" class="uec-nav-menu-item uec-admin-menu-link" role="menuitem">Admin Panel</a>');
                }
            } else {
                $adminLink.remove();
            }
        });
    }

    function updateJoinButtons(user) {
        $('.uec-join-btn').each(function () {
            var $btn = $(this);
            if (!$btn.data('default-label')) {
                $btn.data('default-label', $.trim($btn.text()));
            }
            if ($btn.hasClass('uec-nav-join')) {
                if (user) {
                    $btn.text(shortName(user));
                    $btn.attr('title', user.email || getGoogleIgn(user));
                } else {
                    $btn.text($btn.data('default-label'));
                    $btn.removeAttr('title');
                }
            } else {
                $btn.text(user ? 'OPEN GLOBAL CHAT' : $btn.data('default-label'));
            }
        });
        syncAdminNavItem(user);
        if (!user) {
            closeNavMenu();
        }
    }

    function notifyListeners(user) {
        for (var i = 0; i < authListeners.length; i++) {
            try {
                authListeners[i](user);
            } catch (err) {
                // Keep other listeners running
            }
        }
    }

    function setCurrentUser(user) {
        currentUser = user || null;
        updateJoinButtons(currentUser);
        notifyListeners(currentUser);
    }

    function ensureNavDropdown($navBtn) {
        var $wrap = $navBtn.parent('.uec-nav-auth-wrap');
        if (!$wrap.length) {
            $navBtn.wrap('<div class="uec-nav-auth-wrap"></div>');
            $wrap = $navBtn.parent('.uec-nav-auth-wrap');
            $wrap.append(
                '<div class="uec-nav-menu" role="menu">' +
                '<a href="chat.html" class="uec-nav-menu-item" role="menuitem">Global Chat</a>' +
                '<button type="button" class="uec-nav-menu-item uec-signout-btn" role="menuitem">Sign Out</button>' +
                '</div>'
            );
            syncAdminNavItem(currentUser);
        }
        return $wrap;
    }

    function loadScript(src) {
        return new Promise(function (resolve, reject) {
            var script = document.createElement('script');
            script.src = src;
            script.async = true;
            script.onload = resolve;
            script.onerror = function () {
                reject(new Error('Failed to load ' + src));
            };
            document.head.appendChild(script);
        });
    }

    function ensureFirebaseAuth() {
        if (window.firebase && window.firebase.auth && window.firebase.apps.length) {
            return Promise.resolve();
        }
        if (firebaseSdkPromise) {
            return firebaseSdkPromise;
        }
        firebaseSdkPromise = loadScript('https://www.gstatic.com/firebasejs/10.14.1/firebase-app-compat.js')
            .then(function () {
                return loadScript('https://www.gstatic.com/firebasejs/10.14.1/firebase-auth-compat.js');
            })
            .then(function () {
                if (!window.firebase.apps.length) {
                    window.firebase.initializeApp(firebaseConfig);
                }
            })
            .catch(function (err) {
                firebaseSdkPromise = null;
                throw err;
            });
        return firebaseSdkPromise;
    }

    function ensureRazorpay() {
        if (window.Razorpay) {
            return Promise.resolve();
        }
        if (razorpaySdkPromise) {
            return razorpaySdkPromise;
        }
        razorpaySdkPromise = loadScript('https://checkout.razorpay.com/v1/checkout.js')
            .catch(function (err) {
                razorpaySdkPromise = null;
                throw err;
            });
        return razorpaySdkPromise;
    }

    function applyClientConfig(data) {
        firebaseEnabled = Boolean(data && data.firebaseEnabled);
        firebaseConfig = (data && data.firebaseConfig) ? data.firebaseConfig : null;
        razorpayEnabled = Boolean(data && data.razorpayEnabled);
        razorpayKeyId = (data && data.razorpayKeyId) ? String(data.razorpayKeyId) : '';
        configLoaded = true;
        $(window).trigger('uec:config-loaded');
    }

    function readCachedConfig() {
        try {
            var raw = window.sessionStorage.getItem(CONFIG_CACHE_KEY);
            if (!raw) {
                return null;
            }
            var parsed = JSON.parse(raw);
            if (!parsed || !parsed.data || (Date.now() - Number(parsed.ts || 0)) > CONFIG_CACHE_TTL_MS) {
                return null;
            }
            return parsed.data;
        } catch (_err) {
            return null;
        }
    }

    function writeCachedConfig(data) {
        try {
            window.sessionStorage.setItem(CONFIG_CACHE_KEY, JSON.stringify({ ts: Date.now(), data: data }));
        } catch (_err) {}
    }

    function loadBackendState() {
        if (backendStatePromise) {
            return backendStatePromise;
        }
        var cachedCfg = readCachedConfig();
        var cfgPromise;
        if (cachedCfg) {
            applyClientConfig(cachedCfg);
            cfgPromise = Promise.resolve();
        } else {
            cfgPromise = apiFetch('/api/config')
                .then(function (r) { return r.ok ? r.json() : {}; })
                .then(function (data) {
                    writeCachedConfig(data || {});
                    applyClientConfig(data);
                })
                .catch(function () {
                    configLoaded = false;
                });
        }

        var mePromise = apiFetch('/api/auth/me')
            .then(function (r) { return r.ok ? r.json() : { user: null }; })
            .then(function (data) {
                var authedUser = data && data.authenticated ? data.user : null;
                if (!authedUser) {
                    setStoredToken('');
                }
                setCurrentUser(authedUser);
                if (data && data.banned) {
                    showToast('Your account is banned from UEC.');
                }
            })
            .catch(function () {
                setCurrentUser(null);
            });

        backendStatePromise = Promise.all([cfgPromise, mePromise]).then(
            function (res) { backendStatePromise = null; return res; },
            function (err) { backendStatePromise = null; throw err; }
        );
        return backendStatePromise;
    }

    function exchangeFirebaseToken(idToken) {
        return apiFetch('/api/auth/firebase', {
            method: 'POST',
            body: JSON.stringify({ id_token: idToken })
        })
            .then(function (r) {
                if (!r.ok) {
                    return r.json().then(function (err) {
                        throw new Error((err && err.detail) || 'Sign-In failed.');
                    });
                }
                return r.json();
            })
            .then(function (data) {
                if (data && data.sessionToken) {
                    setStoredToken(data.sessionToken);
                }
                if (data && data.user) {
                    setCurrentUser(data.user);
                    showToast('Welcome to UEC, ' + getGoogleIgn(data.user) + '!');
                }
            });
    }

    function signInWithGoogle() {
        var ready = configLoaded ? Promise.resolve() : loadBackendState();
        ready.then(function () {
            if (!configLoaded) {
                showToast('Start the FastAPI backend server to sign in.');
                return;
            }
            if (!firebaseEnabled || !firebaseConfig) {
                showToast('Add your Firebase config to backend/.env to enable Google Sign-In.');
                return;
            }
            return ensureFirebaseAuth().then(function () {
                var provider = new window.firebase.auth.GoogleAuthProvider();
                provider.setCustomParameters({ prompt: 'select_account' });
                return window.firebase.auth().signInWithPopup(provider);
            }).then(function (result) {
                if (result && result.user) {
                    return result.user.getIdToken().then(exchangeFirebaseToken);
                }
            });
        }).catch(function (err) {
            if (!err) {
                return;
            }
            if (err.code === 'auth/popup-blocked' && window.firebase && window.firebase.auth) {
                var provider = new window.firebase.auth.GoogleAuthProvider();
                window.firebase.auth().signInWithRedirect(provider);
                return;
            }
            if (err.code === 'auth/popup-closed-by-user' || err.code === 'auth/cancelled-popup-request') {
                return;
            }
            if (window.console && typeof window.console.error === 'function') {
                window.console.error('[UECAuth] Sign-In error:', err);
            }
            showToast(err.message || 'Google Sign-In failed.');
        });
    }

    function signOut() {
        var fbOut = (window.firebase && window.firebase.auth && window.firebase.apps.length)
            ? window.firebase.auth().signOut().catch(function () {})
            : Promise.resolve();
        fbOut
            .then(function () {
                return apiFetch('/api/auth/logout', { method: 'POST' });
            })
            .catch(function () {})
            .finally(function () {
                setStoredToken('');
                setCurrentUser(null);
                showToast('Signed out of UEC.');
            });
    }

    window.UECAuth = {
        getApiBase: getApiBase,
        getWsBase: getWsBase,
        apiFetch: apiFetch,
        getUser: function () {
            return currentUser;
        },
        getIgn: function () {
            return getGoogleIgn(currentUser);
        },
        onAuthChange: function (fn) {
            if (typeof fn === 'function') {
                authListeners.push(fn);
                fn(currentUser);
            }
        },
        signInWithGoogle: signInWithGoogle,
        signOut: signOut,
        getPaymentConfig: function () {
            return { razorpayEnabled: razorpayEnabled, razorpayKeyId: razorpayKeyId };
        },
        ensureRazorpay: ensureRazorpay,
        refresh: loadBackendState
    };

    $(document).ready(function () {
        loadBackendState();

        $(document).on('click', '.uec-join-btn', function (e) {
            var $btn = $(this);
            if (!currentUser) {
                e.preventDefault();
                signInWithGoogle();
                return;
            }
            if ($btn.hasClass('uec-nav-join')) {
                e.preventDefault();
                e.stopPropagation();
                var $wrap = ensureNavDropdown($btn);
                $wrap.find('.uec-nav-menu').toggleClass('is-open');
            } else {
                e.preventDefault();
                window.location.href = 'chat.html';
            }
        });

        $(document).on('click', '.uec-signout-btn', function (e) {
            e.preventDefault();
            closeNavMenu();
            signOut();
        });

        $(document).on('click', function (e) {
            if (!$(e.target).closest('.uec-nav-auth-wrap').length) {
                closeNavMenu();
            }
        });
    });
})(window, jQuery);
