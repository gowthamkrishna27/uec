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

        var GROUP_WINDOW_MS = 5 * 60 * 1000;
        var renderedKeys = {};
        var lastSenderUid = null;
        var lastSenderName = null;
        var lastMsgTime = 0;

        var clientId = '';
        var currentIgn = '';
        var chatEnabled = true;
        var socket = null;
        var reconnectTimer = null;

        function applyChatEnabled(enabled) {
            chatEnabled = enabled !== false;
            var $sendBtn = $('#uecChatForm button[type="submit"]');
            if (!chatEnabled) {
                $input.prop('disabled', true).attr('placeholder', 'Global chat is currently paused by admins');
                $sendBtn.prop('disabled', true);
            } else {
                $input.prop('disabled', false);
                $sendBtn.prop('disabled', false);
                $input.attr('placeholder', currentIgn ? ('Message #global-chat as ' + currentIgn) : 'Sign in with Google to chat');
            }
        }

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
            } else {
                clientId = '';
                currentIgn = '';
                $ignLabel.text('').attr('hidden', 'hidden');
                $signInBtn.removeAttr('hidden');
            }
            applyChatEnabled(chatEnabled);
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

        function renderMessage(msg) {
            if (!msg || !msg.text) {
                return;
            }
            var key = msg.id ? String(msg.id) : '';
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
                .attr('data-uid', senderUid)
                .attr('data-msg-id', key);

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

        function removeMessageById(id) {
            if (!id) {
                return;
            }
            $messages.find('.uec-discord-msg[data-msg-id="' + String(id) + '"]').remove();
            if (!$messages.find('.uec-discord-msg').length) {
                $status.text('Welcome to #global-chat').show();
            }
        }

        function clearAllMessages() {
            $messages.find('.uec-discord-msg').remove();
            renderedKeys = {};
            lastSenderUid = null;
            lastSenderName = null;
            lastMsgTime = 0;
            $status.text('Welcome to #global-chat').show();
        }

        function loadHistory() {
            if (!window.UECAuth) {
                return;
            }
            window.UECAuth.apiFetch('/api/chat/messages')
                .then(function (r) {
                    if (!r.ok) {
                        throw new Error('Failed to load messages');
                    }
                    return r.json();
                })
                .then(function (data) {
                    var list = (data && data.messages) || [];
                    for (var i = 0; i < list.length; i++) {
                        renderMessage(list[i]);
                    }
                })
                .catch(function () {
                    $status.text('Start the FastAPI server to sync #global-chat.').show();
                });
        }

        function connectWebSocket() {
            if (!window.UECAuth || !window.WebSocket) {
                return;
            }
            if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) {
                return;
            }

            try {
                socket = new WebSocket(window.UECAuth.getWsBase() + '/ws/chat');
            } catch (err) {
                return;
            }

            socket.onmessage = function (event) {
                try {
                    var payload = JSON.parse(event.data);
                    if (!payload) {
                        return;
                    }
                    if (payload.type === 'message' && payload.message) {
                        renderMessage(payload.message);
                    } else if (payload.type === 'delete') {
                        removeMessageById(payload.id);
                    } else if (payload.type === 'clear') {
                        clearAllMessages();
                    } else if (payload.type === 'chat_status') {
                        applyChatEnabled(payload.chatEnabled);
                    }
                } catch (err) {
                    // Ignore malformed frames
                }
            };

            socket.onclose = function () {
                clearTimeout(reconnectTimer);
                reconnectTimer = setTimeout(connectWebSocket, 3000);
            };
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

            window.UECAuth.apiFetch('/api/chat/messages', {
                method: 'POST',
                body: JSON.stringify({ text: text })
            })
                .then(function (r) {
                    if (r.status === 401) {
                        window.UECAuth.refresh();
                        window.UECAuth.signInWithGoogle();
                        throw new Error('Sign in required');
                    }
                    if (r.status === 403) {
                        return r.json().then(function (err) {
                            $status.text((err && err.detail) || 'Action blocked.').show();
                            throw new Error('Forbidden');
                        });
                    }
                    if (!r.ok) {
                        throw new Error('Failed to send');
                    }
                    return r.json();
                })
                .then(function (data) {
                    if (data && data.message) {
                        renderMessage(data.message);
                    }
                })
                .catch(function (err) {
                    if (err.message !== 'Sign in required' && err.message !== 'Forbidden') {
                        $status.text('Could not send message.').show();
                    }
                });
        });

        if (window.UECAuth) {
            window.UECAuth.apiFetch('/api/site-data')
                .then(function (r) { return r.ok ? r.json() : null; })
                .then(function (data) {
                    if (data && data.settings) {
                        applyChatEnabled(data.settings.chatEnabled);
                    }
                })
                .catch(function () {});
        }

        loadHistory();
        connectWebSocket();
    })(jQuery);
});
