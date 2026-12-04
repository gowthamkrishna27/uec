// Paste your Firebase config below to enable Google Sign-In (Join Community) and UEC Global Chat.
var UEC_FIREBASE_CONFIG = {
    apiKey: "YOUR_API_KEY",
    authDomain: "YOUR_PROJECT_ID.firebaseapp.com",
    databaseURL: "https://YOUR_PROJECT_ID-default-rtdb.firebaseio.com",
    projectId: "YOUR_PROJECT_ID",
    storageBucket: "YOUR_PROJECT_ID.appspot.com",
    messagingSenderId: "YOUR_SENDER_ID",
    appId: "YOUR_APP_ID"
};

(function (window, $) {
    "use strict";

    var UID_KEY = 'uec_chat_uid';
    var NAME_KEY = 'uec_chat_name';
    var currentUser = null;
    var authListeners = [];
    var toastTimer = null;

    function hasValidConfig(requireDatabase) {
        if (typeof firebase === 'undefined' || !UEC_FIREBASE_CONFIG) {
            return false;
        }
        var ok = Boolean(
            UEC_FIREBASE_CONFIG.apiKey &&
            UEC_FIREBASE_CONFIG.apiKey.indexOf('YOUR_') === -1 &&
            UEC_FIREBASE_CONFIG.authDomain &&
            UEC_FIREBASE_CONFIG.authDomain.indexOf('YOUR_') === -1 &&
            UEC_FIREBASE_CONFIG.projectId &&
            UEC_FIREBASE_CONFIG.projectId.indexOf('YOUR_') === -1
        );
        if (!ok) {
            return false;
        }
        if (requireDatabase) {
            return Boolean(
                typeof firebase.database === 'function' &&
                UEC_FIREBASE_CONFIG.databaseURL &&
                UEC_FIREBASE_CONFIG.databaseURL.indexOf('YOUR_') === -1
            );
        }
        return true;
    }

    function initFirebase() {
        if (!hasValidConfig(false)) {
            return false;
        }
        try {
            if (!firebase.apps.length) {
                firebase.initializeApp(UEC_FIREBASE_CONFIG);
            }
            return true;
        } catch (err) {
            return false;
        }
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

    function notifyListeners(user) {
        for (var i = 0; i < authListeners.length; i++) {
            try {
                authListeners[i](user);
            } catch (err) {
                // Keep other listeners running
            }
        }
    }

    function saveMemberProfile(user) {
        if (!user || !hasValidConfig(true)) {
            return;
        }
        try {
            firebase.database().ref('uec_members/' + user.uid).update({
                name: user.displayName || 'UEC Member',
                email: user.email || '',
                photoURL: user.photoURL || '',
                lastSeenAt: firebase.database.ServerValue.TIMESTAMP
            });
        } catch (err) {
            // Non-blocking if database rules only allow chat
        }
    }

    function getGoogleIgn(user) {
        if (!user) {
            return '';
        }
        var raw = user.displayName || (user.email ? user.email.split('@')[0] : 'UEC Member');
        return $.trim(raw).slice(0, 24);
    }

    function shortName(user) {
        var name = (user && user.displayName) ? $.trim(user.displayName) : 'Member';
        var first = name.split(/\s+/)[0];
        return first.length > 14 ? first.slice(0, 14) : first;
    }

    function closeNavMenu() {
        $('.uec-nav-menu').removeClass('is-open');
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
                    $btn.attr('title', user.email || user.displayName || 'Signed in');
                } else {
                    $btn.text($btn.data('default-label'));
                    $btn.removeAttr('title');
                }
            } else {
                if (user) {
                    $btn.text('OPEN GLOBAL CHAT');
                } else {
                    $btn.text($btn.data('default-label'));
                }
            }
        });
        if (!user) {
            closeNavMenu();
        }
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
        }
        return $wrap;
    }

    function signInWithGoogle() {
        if (!initFirebase() || typeof firebase.auth !== 'function') {
            showToast('Add your Firebase config in js/uec-auth.js to enable Google Sign-In.');
            return;
        }
        var provider = new firebase.auth.GoogleAuthProvider();
        provider.setCustomParameters({ prompt: 'select_account' });

        firebase.auth().signInWithPopup(provider).then(function (result) {
            if (result && result.user) {
                saveMemberProfile(result.user);
                showToast('Welcome to UEC, ' + (result.user.displayName || 'Member') + '!');
            }
        }).catch(function (err) {
            if (!err) {
                return;
            }
            if (err.code === 'auth/popup-blocked') {
                firebase.auth().signInWithRedirect(provider);
                return;
            }
            if (err.code === 'auth/popup-closed-by-user' || err.code === 'auth/cancelled-popup-request') {
                return;
            }
            showToast('Google Sign-In failed: ' + (err.message || 'Check Firebase Auth settings.'));
        });
    }

    function signOut() {
        if (!initFirebase() || typeof firebase.auth !== 'function') {
            return;
        }
        firebase.auth().signOut().then(function () {
            showToast('Signed out of UEC.');
        });
    }

    window.UECAuth = {
        isConfigured: function () {
            return hasValidConfig(false);
        },
        isDatabaseConfigured: function () {
            return hasValidConfig(true);
        },
        initFirebase: initFirebase,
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
        signOut: signOut
    };

    $(document).ready(function () {
        if (initFirebase() && typeof firebase.auth === 'function') {
            firebase.auth().onAuthStateChanged(function (user) {
                currentUser = user || null;
                if (user) {
                    localStorage.setItem(UID_KEY, user.uid);
                    localStorage.setItem(NAME_KEY, getGoogleIgn(user));
                } else {
                    localStorage.removeItem(NAME_KEY);
                }
                updateJoinButtons(currentUser);
                notifyListeners(currentUser);
            });
        }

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
