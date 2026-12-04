$(document).ready(function () {
    (function ($) {
        "use strict";

        var $messages = $('#uecChatMessages');
        var $status = $('#uecChatStatus');
        var $ignLabel = $('#uecChatIgn');
        var $signInBtn = $('#uecChatSignIn');
        var $input = $('#uecChatInput');

        if (!$messages.length) {
            return;
        }

        var UID_KEY = 'uec_chat_uid';
        var LOCAL_KEY = 'uec_global_chat_local';
        var MAX_MESSAGES = 80;
        var GROUP_WINDOW_MS = 5 * 60 * 1000;

        var renderedKeys = {};
        var lastSenderUid = null;
        var lastSenderName = null;
        var lastMsgTime = 0;

        var clientId = localStorage.getItem(UID_KEY) || '';
        var currentIgn = '';

        function formatTime(ts) {
            var d = ts ? new Date(ts) : new Date();
            if (isNaN(d.getTime())) {
                d = new Date();
            }
            return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        }

        function refreshSelfState() {
            $messages.find('.uec-discord-msg').each(function () {
                $(this).toggleClass('is-self', Boolean(clientId && $(this).attr('data-uid') === clientId));
            });
        }

        function syncIdentity(user) {
            if (user && window.UECAuth) {
                clientId = user.uid;
                currentIgn = window.UECAuth.getIgn();
                $ignLabel.text(currentIgn).removeAttr('hidden');
                $signInBtn.attr('hidden', 'hidden');
                $input.attr('placeholder', 'Message #global-chat as ' + currentIgn);
            } else {
                currentIgn = '';
                $ignLabel.text('').attr('hidden', 'hidden');
                $signInBtn.removeAttr('hidden');
                $input.attr('placeholder', 'Sign in with Google to chat');
            }
            refreshSelfState();
        }

        if (window.UECAuth && typeof window.UECAuth.onAuthChange === 'function') {
            window.UECAuth.onAuthChange(syncIdentity);
        }

        $signInBtn.on('click', function () {
            if (window.UECAuth) {
                window.UECAuth.signInWithGoogle();
            }
        });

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

            $status.hide();

            var senderName = msg.name || 'UEC Member';
            var senderUid = msg.uid || '';
            var msgTime = typeof msg.createdAt === 'number' ? msg.createdAt : Date.now();
            var isSelf = Boolean(clientId && senderUid === clientId);
            var timeStr = formatTime(msgTime);

            var isGrouped = (
                lastSenderUid === senderUid &&
                lastSenderName === senderName &&
                (msgTime - lastMsgTime) < GROUP_WINDOW_MS
            );

            lastSenderUid = senderUid;
            lastSenderName = senderName;
            lastMsgTime = msgTime;

            var $row = $('<div>')
                .addClass('uec-discord-msg' + (isSelf ? ' is-self' : '') + (isGrouped ? ' is-grouped' : ''))
                .attr('data-uid', senderUid);

            if (isGrouped) {
                var $gutter = $('<span>').addClass('uec-msg-compact-time').text(timeStr);
                var $bodyOnly = $('<div>').addClass('uec-msg-content');
                $bodyOnly.append($('<div>').addClass('uec-msg-text').text(msg.text));
                $row.append($gutter, $bodyOnly);
            } else {
                var initial = $.trim(senderName).charAt(0).toUpperCase() || 'U';
                var $avatar = $('<div>').addClass('uec-msg-avatar').text(initial);
                var $content = $('<div>').addClass('uec-msg-content');
                var $head = $('<div>').addClass('uec-msg-header');
                var $author = $('<span>').addClass('uec-msg-author').text(senderName);
                var $time = $('<span>').addClass('uec-msg-time').text(timeStr);

                $head.append($author, $time);
                $content.append($head, $('<div>').addClass('uec-msg-text').text(msg.text));
                $row.append($avatar, $content);
            }

            $messages.append($row);
            $messages.scrollTop($messages[0].scrollHeight);
        }

        function loadLocalMessages() {
            try {
                var list = JSON.parse(localStorage.getItem(LOCAL_KEY) || '[]');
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
                var list = JSON.parse(localStorage.getItem(LOCAL_KEY) || '[]');
                list.push(item);
                if (list.length > MAX_MESSAGES) {
                    list = list.slice(list.length - MAX_MESSAGES);
                }
                localStorage.setItem(LOCAL_KEY, JSON.stringify(list));
            } catch (e) {
                // Ignore storage quota errors
            }
            renderMessage(id, item);
        }

        var chatRef = null;
        var dbReady = window.UECAuth && window.UECAuth.isDatabaseConfigured() && window.UECAuth.initFirebase();

        if (dbReady) {
            try {
                chatRef = firebase.database().ref('uec_global_chat');
                chatRef.orderByChild('createdAt').limitToLast(MAX_MESSAGES).on(
                    'child_added',
                    function (snapshot) {
                        renderMessage(snapshot.key, snapshot.val());
                    },
                    function () {
                        $status.text('Unable to sync messages.').show();
                    }
                );
            } catch (err) {
                chatRef = null;
                loadLocalMessages();
            }
        } else {
            loadLocalMessages();
            $(window).on('storage', function (e) {
                if (e.originalEvent && e.originalEvent.key === LOCAL_KEY) {
                    loadLocalMessages();
                }
            });
        }

        $('#uecChatForm').on('submit', function (e) {
            e.preventDefault();

            if (!currentIgn) {
                if (window.UECAuth) {
                    window.UECAuth.signInWithGoogle();
                }
                return;
            }

            var text = $.trim($input.val()).slice(0, 400);
            if (!text) {
                return;
            }

            $input.val('');

            var payload = {
                uid: clientId,
                name: currentIgn,
                text: text
            };

            if (chatRef) {
                payload.createdAt = firebase.database.ServerValue.TIMESTAMP;
                chatRef.push(payload).catch(function () {
                    $status.text('Failed to send message.').show();
                });
            } else {
                sendLocalMessage(payload);
            }
        });
    })(jQuery);
});
