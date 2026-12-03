// Paste your Firebase Realtime Database config below to enable live global chat across all UEC members.
var UEC_FIREBASE_CONFIG = {
    apiKey: "YOUR_API_KEY",
    authDomain: "YOUR_PROJECT_ID.firebaseapp.com",
    databaseURL: "https://YOUR_PROJECT_ID-default-rtdb.firebaseio.com",
    projectId: "YOUR_PROJECT_ID",
    storageBucket: "YOUR_PROJECT_ID.appspot.com",
    messagingSenderId: "YOUR_SENDER_ID",
    appId: "YOUR_APP_ID"
};

$(document).ready(function () {
    (function ($) {
        "use strict";

        var $messages = $('#uecChatMessages');
        var $status = $('#uecChatStatus');
        var $nameInput = $('#uecChatName');
        var $input = $('#uecChatInput');

        if (!$messages.length) {
            return;
        }

        var UID_KEY = 'uec_chat_uid';
        var NAME_KEY = 'uec_chat_name';
        var LOCAL_MSG_KEY = 'uec_global_chat_local';
        var MAX_MESSAGES = 60;

        var clientId = localStorage.getItem(UID_KEY);
        if (!clientId) {
            clientId = 'uec_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 8);
            localStorage.setItem(UID_KEY, clientId);
        }

        var savedName = localStorage.getItem(NAME_KEY);
        if (savedName) {
            $nameInput.val(savedName);
        }

        $nameInput.on('input', function () {
            $nameInput.removeClass('uec-name-error');
            localStorage.setItem(NAME_KEY, $.trim($nameInput.val()));
        });

        var renderedKeys = {};

        function renderMessage(key, msg) {
            if (!msg || !msg.text) {
                return;
            }
            if (key && renderedKeys[key]) {
                return;
            }
            if (key) {
                renderedKeys[key] = true;
            }

            var isSelf = msg.uid === clientId;
            var $row = $('<div>').addClass('uec-msg ' + (isSelf ? 'uec-msg-user' : 'uec-msg-other'));
            var $sender = $('<span>').addClass('uec-msg-sender').text(msg.name || 'UEC Member');
            var $bubble = $('<div>').addClass('uec-msg-bubble').text(msg.text);

            $row.append($sender, $bubble);
            $messages.append($row);
            $messages.scrollTop($messages[0].scrollHeight);
        }

        function isFirebaseConfigured() {
            return (
                typeof firebase !== 'undefined' &&
                UEC_FIREBASE_CONFIG &&
                UEC_FIREBASE_CONFIG.apiKey &&
                UEC_FIREBASE_CONFIG.apiKey.indexOf('YOUR_') === -1 &&
                UEC_FIREBASE_CONFIG.databaseURL &&
                UEC_FIREBASE_CONFIG.databaseURL.indexOf('YOUR_') === -1
            );
        }

        var chatRef = null;

        if (isFirebaseConfigured()) {
            try {
                if (!firebase.apps.length) {
                    firebase.initializeApp(UEC_FIREBASE_CONFIG);
                }
                chatRef = firebase.database().ref('uec_global_chat');
                $status.text('Connected to UEC Global Chat.');

                chatRef.orderByChild('createdAt').limitToLast(MAX_MESSAGES).on(
                    'child_added',
                    function (snapshot) {
                        renderMessage(snapshot.key, snapshot.val());
                    },
                    function () {
                        $status.text('Unable to sync messages. Check Firebase database rules.');
                    }
                );
            } catch (err) {
                chatRef = null;
                $status.text('Firebase setup error — falling back to local preview.');
            }
        } else {
            $status.text('Local preview — add your Firebase config in js/contact.js for live global chat.');
            loadLocalMessages();
            $(window).on('storage', function (e) {
                if (e.originalEvent && e.originalEvent.key === LOCAL_MSG_KEY) {
                    loadLocalMessages();
                }
            });
        }

        function loadLocalMessages() {
            try {
                var list = JSON.parse(localStorage.getItem(LOCAL_MSG_KEY) || '[]');
                for (var i = 0; i < list.length; i++) {
                    renderMessage(list[i].id, list[i]);
                }
            } catch (e) {
                // Ignore malformed storage
            }
        }

        function sendLocalMessage(payload) {
            var id = 'local_' + Date.now() + '_' + Math.random().toString(36).slice(2, 6);
            var item = {
                id: id,
                uid: payload.uid,
                name: payload.name,
                text: payload.text,
                createdAt: Date.now()
            };
            try {
                var list = JSON.parse(localStorage.getItem(LOCAL_MSG_KEY) || '[]');
                list.push(item);
                if (list.length > MAX_MESSAGES) {
                    list = list.slice(list.length - MAX_MESSAGES);
                }
                localStorage.setItem(LOCAL_MSG_KEY, JSON.stringify(list));
            } catch (e) {
                // Ignore storage quota errors
            }
            renderMessage(id, item);
        }

        $('#uecChatForm').on('submit', function (e) {
            e.preventDefault();

            var name = $.trim($nameInput.val()).slice(0, 24);
            if (!name) {
                $nameInput.addClass('uec-name-error').trigger('focus');
                return;
            }

            var text = $.trim($input.val()).slice(0, 400);
            if (!text) {
                return;
            }

            $input.val('');
            localStorage.setItem(NAME_KEY, name);

            var payload = {
                uid: clientId,
                name: name,
                text: text
            };

            if (chatRef) {
                payload.createdAt = firebase.database.ServerValue.TIMESTAMP;
                chatRef.push(payload).catch(function () {
                    $status.text('Message failed to send. Check Firebase database rules.');
                });
            } else {
                sendLocalMessage(payload);
            }
        });
    })(jQuery);
});
