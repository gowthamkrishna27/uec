$(document).ready(function () {
    (function ($) {
        "use strict";

        var $gate = $('#uecAdminGate');
        var $gateTitle = $('#uecAdminGateTitle');
        var $gateMessage = $('#uecAdminGateMessage');
        var $signInBtn = $('#uecAdminSignIn');
        var $signOutBtn = $('#uecAdminSignOut');
        var $workspace = $('#uecAdminWorkspace');
        var $adminEmail = $('#uecAdminEmail');
        var $sidebar = $('#uecAdminSidebar');
        var $backdrop = $('#uecAdminBackdrop');
        var $sectionTitle = $('#uecAdminSectionTitle');
        var $sectionSub = $('#uecAdminSectionSub');
        var $refreshIcon = $('#uecRefreshIcon');

        var THEME_STORAGE_KEY = 'uec_admin_theme';

        function applyAdminTheme(theme) {
            var next = theme === 'light' ? 'light' : 'dark';
            document.documentElement.setAttribute('data-admin-theme', next);
            document.body.setAttribute('data-admin-theme', next);
            try {
                window.localStorage.setItem(THEME_STORAGE_KEY, next);
            } catch (_err) {}
            var isLight = next === 'light';
            $('#uecThemeIcon').attr('class', isLight ? 'fas fa-moon' : 'fas fa-sun');
            $('#uecThemeLabel').text(isLight ? 'Dark' : 'Light');
            $('#uecThemeToggle').attr('aria-label', isLight ? 'Switch to dark theme' : 'Switch to light theme');
        }

        (function initAdminTheme() {
            var initial = document.documentElement.getAttribute('data-admin-theme');
            if (initial !== 'light' && initial !== 'dark') {
                try {
                    initial = window.localStorage.getItem(THEME_STORAGE_KEY);
                } catch (_err) {}
            }
            applyAdminTheme(initial === 'light' ? 'light' : 'dark');
        })();

        $('#uecThemeToggle').on('click', function () {
            var current = document.documentElement.getAttribute('data-admin-theme');
            applyAdminTheme(current === 'light' ? 'dark' : 'light');
        });

        if (!$gate.length) {
            return;
        }

        var TAB_META = {
            overview: {
                title: 'Overview',
                sub: 'Live snapshot across your UEC website and community.'
            },
            site: {
                title: 'Site & Social',
                sub: 'Edit homepage copy, tournament banners, announcement bar, and social URLs.'
            },
            popup: {
                title: 'Popup & Announcement Banner',
                sub: 'Configure the top announcement bar and public image pop-up modal.'
            },
            tournaments: {
                title: 'Tournaments',
                sub: 'Publish events, toggle registration status, and manage schedules.'
            },
            registrations: {
                title: 'Registrations',
                sub: 'Review squad entries, verify payments, approve slots, or export CSV.'
            },
            blog: {
                title: 'Blog Posts',
                sub: 'Publish community announcements and tournament recaps to blog.html.'
            },
            team: {
                title: 'Core Team',
                sub: 'Manage core members and profile/photo links displayed from the database on the public site.'
            },
            payments: {
                title: 'Payments & UPI Scanner',
                sub: 'Configure fallback UPI QR payment scanner and review squad transaction references.'
            },
            comms: {
                title: 'Mail & Room Credentials',
                sub: 'Release room IDs/passwords and send bulk approval or room emails by tournament.'
            },
            overlay: {
                title: 'Stream Overlay (OBS Studio)',
                sub: 'Control live 1920×1080 standings, scores, and HUD scenes pushed instantly to OBS.'
            },
            broadcast: {
                title: 'Live Broadcast & Archive',
                sub: 'Toggle the website Live Stream player ON/OFF, manage stream tabs, schedules, and VOD archives.'
            },
            moderation: {
                title: 'Members & Chat',
                sub: 'Manage signed-in UEC accounts and moderate #global-chat live.'
            },
            newsletter: {
                title: 'Newsletter Subscribers',
                sub: 'Search, copy, export CSV, or manage community email signups.'
            }
        };

        var cachedOverview = null;
        var memberFilter = 'all';
        var pendingConfirmAction = null;
        var toastTimer = null;
        var socket = null;
        var reconnectTimer = null;

        function closeConfirmModal() {
            $('#uecConfirmModalBackdrop').removeClass('is-open');
            pendingConfirmAction = null;
        }

        function confirmDelete(opts) {
            var cfg = opts || {};
            pendingConfirmAction = typeof cfg.onConfirm === 'function' ? cfg.onConfirm : null;
            $('#uecConfirmTitle').text(cfg.title || 'Delete Item?');
            $('#uecConfirmMessage').text(cfg.message || 'Are you sure you want to remove this item? This action cannot be undone.');
            $('#uecConfirmOkBtn').text(cfg.confirmText || 'Delete');
            $('#uecConfirmModalBackdrop').addClass('is-open');
        }

        $('#uecConfirmCancelBtn, #uecConfirmCloseBtn').on('click', closeConfirmModal);
        $('#uecConfirmModalBackdrop').on('click', function (e) {
            if (e.target === this) {
                closeConfirmModal();
            }
        });
        $(document).on('keydown', function (e) {
            if (e.key === 'Escape' && $('#uecConfirmModalBackdrop').hasClass('is-open')) {
                closeConfirmModal();
            }
        });
        $('#uecConfirmOkBtn').on('click', function () {
            var fn = pendingConfirmAction;
            closeConfirmModal();
            if (typeof fn === 'function') {
                fn();
            }
        });

        function notify(msg) {
            var $toast = $('#uecAuthToast');
            if (!$toast.length) {
                $toast = $('<div id="uecAuthToast" class="uec-auth-toast" role="status"></div>');
                $('body').append($toast);
            }
            $toast.text(msg).addClass('is-visible');
            clearTimeout(toastTimer);
            toastTimer = setTimeout(function () {
                $toast.removeClass('is-visible');
            }, 3000);
        }

        function animateCounter($el, targetValue) {
            var target = Number(targetValue) || 0;
            var start = Number($el.data('current-val') || 0);
            if (start === target) {
                $el.text(target);
                return;
            }
            $el.data('current-val', target);
            var duration = 380;
            var startTime = performance.now();

            function step(now) {
                var progress = Math.min(1, (now - startTime) / duration);
                var eased = 1 - Math.pow(1 - progress, 3);
                var val = Math.round(start + (target - start) * eased);
                $el.text(val);
                if (progress < 1) {
                    requestAnimationFrame(step);
                }
            }
            requestAnimationFrame(step);
        }

        function relativeTime(ts) {
            if (!ts) {
                return '';
            }
            var diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
            if (diffSec < 60) {
                return 'just now';
            }
            if (diffSec < 3600) {
                return Math.floor(diffSec / 60) + 'm ago';
            }
            if (diffSec < 86400) {
                return Math.floor(diffSec / 3600) + 'h ago';
            }
            return new Date(ts).toLocaleDateString();
        }

        function formatDate(ts) {
            if (!ts) {
                return '';
            }
            var d = new Date(Number(ts));
            if (isNaN(d.getTime())) {
                return '';
            }
            return d.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
        }

        function setSidebarOpen(open) {
            var next = Boolean(open);
            $sidebar.toggleClass('is-open', next);
            $backdrop.toggleClass('is-open', next);
            $('#uecAdminSidebarToggle').attr('aria-expanded', next ? 'true' : 'false');
        }

        function switchTab(tabKey) {
            var meta = TAB_META[tabKey];
            if (!meta) {
                return;
            }
            $('.uec-admin-nav-btn').removeClass('is-active');
            $('.uec-admin-nav-btn[data-tab="' + tabKey + '"]').addClass('is-active');
            $('.uec-admin-tab').removeClass('is-active');
            $('#tab-' + tabKey).addClass('is-active');
            $sectionTitle.text(meta.title);
            $sectionSub.text(meta.sub);
            setSidebarOpen(false);
            if (tabKey === 'newsletter' && window.UECAuth && window.UECAuth.getUser && window.UECAuth.getUser()) {
                window.UECAuth.apiFetch('/api/admin/newsletter')
                    .then(function (r) { return r.ok ? r.json() : null; })
                    .then(function (res) {
                        if (res && Array.isArray(res.subscribers)) {
                            renderNewsletterSubscribers(res.subscribers);
                        }
                    })
                    .catch(function () {});
            }
        }

        $('.uec-admin-nav-btn').on('click', function () {
            switchTab($(this).data('tab'));
        });

        $(document).on('click', '[data-jump-tab]', function () {
            switchTab($(this).data('jump-tab'));
        });

        $('#uecAdminSidebarToggle').on('click', function () {
            setSidebarOpen(!$sidebar.hasClass('is-open'));
        });

        $backdrop.on('click', function () {
            setSidebarOpen(false);
        });

        $(document).on('keydown.uecSidebar', function (e) {
            if (e.key === 'Escape' && $sidebar.hasClass('is-open')) {
                setSidebarOpen(false);
            }
        });

        $(window).on('resize.uecSidebar', function () {
            if (window.innerWidth > 991 && $sidebar.hasClass('is-open')) {
                setSidebarOpen(false);
            }
        });

        function updateHeroPreview() {
            $('#prevHeroTagline').text($.trim($('#cfgHeroTagline').val()) || 'INDEPENDENT ESPORTS COMMUNITY');
            $('#prevHeroTitle').text($.trim($('#cfgHeroTitle').val()) || 'PLAY. COMPETE. UNITE.');
            $('#prevHeroSubtitle').text($.trim($('#cfgHeroSubtitle').val()) || 'YOUR GAME. YOUR TEAM. YOUR COMMUNITY.');
            $('#prevHeroDescription').text($.trim($('#cfgHeroDescription').val()) || 'A growing esports community.');
        }

        $('#cfgHeroTagline, #cfgHeroTitle, #cfgHeroSubtitle, #cfgHeroDescription').on('input', updateHeroPreview);

        $('#bSummary').on('input', function () {
            $('#bSummaryCount').text($(this).val().length + ' / 500');
        });

        var socialLinksState = [];
        var videoHighlightsState = [];
        var broadcastStreamsState = [];
        var broadcastScheduleState = [];
        var broadcastArchivesState = [];
        var newsletterState = [];

        var SOCIAL_PLATFORMS = [
            { val: 'discord', label: 'Discord' },
            { val: 'instagram', label: 'Instagram' },
            { val: 'youtube', label: 'YouTube' },
            { val: 'whatsapp', label: 'WhatsApp' },
            { val: 'telegram', label: 'Telegram' },
            { val: 'twitch', label: 'Twitch' },
            { val: 'twitter', label: 'X / Twitter' },
            { val: 'kick', label: 'Kick' },
            { val: 'website', label: 'Website' }
        ];

        function makeSmallSwitch(checked, onChange) {
            var $lbl = $('<label>').addClass('uec-ov-switch').attr('title', 'ON / OFF');
            var $inp = $('<input>').attr('type', 'checkbox').prop('checked', Boolean(checked)).on('change', function () {
                onChange($(this).is(':checked'));
            });
            return $lbl.append($inp, $('<span>').addClass('uec-ov-switch-track'));
        }

        function updateBroadcastLiveBadge(isOn) {
            $('#bcLiveToggle').prop('checked', Boolean(isOn));
            $('#bcLiveBadge')
                .toggleClass('is-on', Boolean(isOn))
                .toggleClass('is-off', !isOn)
                .text(isOn ? 'LIVE' : 'OFF');
        }

        function renderSocialLinksEditor() {
            var $wrap = $('#cfgSocialLinksList').empty();
            if (!socialLinksState.length) {
                $wrap.append($('<div>').addClass('uec-admin-empty').text('Using default Discord/Instagram/YouTube URLs above. Click "+ Add Link" to customize or add WhatsApp/Telegram/Twitch.'));
                return;
            }
            socialLinksState.forEach(function (item, idx) {
                var $row = $('<div>').addClass('uec-ov-link-row is-custom' + (item.enabled !== false ? '' : ' is-off'));
                var $plat = $('<select>').addClass('uec-admin-input').css({ width: '112px', padding: '4px 6px', fontSize: '12px' });
                SOCIAL_PLATFORMS.forEach(function (p) {
                    $plat.append($('<option>').val(p.val).text(p.label));
                });
                $plat.val(item.platform || 'discord').on('change', function () {
                    item.platform = $(this).val();
                    if (!item.label) {
                        item.label = $(this).find('option:selected').text();
                    }
                });
                var $lblInp = $('<input>').attr({ type: 'text', placeholder: 'Label', maxlength: 36 })
                    .addClass('uec-admin-input uec-ov-link-label-inp').val(item.label || '')
                    .on('input', function () { item.label = $(this).val(); });
                var $urlInp = $('<input>').attr({ type: 'text', placeholder: 'https://...', maxlength: 200 })
                    .addClass('uec-admin-input').css({ flex: 1, minWidth: '130px', padding: '4px 7px', fontSize: '12px' })
                    .val(item.url || '').on('input', function () { item.url = $(this).val(); });
                var $del = $('<button>').attr({ type: 'button', title: 'Remove' })
                    .addClass('uec-admin-btn uec-admin-btn-danger').css({ padding: '3px 8px', fontSize: '11px' }).html('&times;')
                    .on('click', function () {
                        confirmDelete({
                            title: 'Remove Social Link?',
                            message: 'Remove "' + (item.label || item.platform || 'this link') + '" from Social Links?',
                            confirmText: 'Remove',
                            onConfirm: function () { socialLinksState.splice(idx, 1); renderSocialLinksEditor(); }
                        });
                    });
                $row.append(makeSmallSwitch(item.enabled !== false, function (v) {
                    item.enabled = v;
                    renderSocialLinksEditor();
                }), $plat, $lblInp, $urlInp, $del);
                $wrap.append($row);
            });
        }

        function renderVideosEditor() {
            var $wrap = $('#cfgVideosList').empty();
            if (!videoHighlightsState.length) {
                $wrap.append($('<div>').addClass('uec-admin-empty').text('No replays/Shorts added yet.'));
                return;
            }
            videoHighlightsState.forEach(function (item, idx) {
                var $row = $('<div>').addClass('uec-ov-link-row is-custom' + (item.enabled !== false ? '' : ' is-off'));
                var $title = $('<input>').attr({ type: 'text', placeholder: 'Video title', maxlength: 70 })
                    .addClass('uec-admin-input uec-ov-link-label-inp').val(item.title || '')
                    .on('input', function () { item.title = $(this).val(); });
                var $url = $('<input>').attr({ type: 'text', placeholder: 'YouTube / Shorts URL', maxlength: 220 })
                    .addClass('uec-admin-input').css({ flex: 1, minWidth: '140px', padding: '4px 7px', fontSize: '12px' })
                    .val(item.url || '').on('input', function () { item.url = $(this).val(); });
                var $del = $('<button>').attr({ type: 'button', title: 'Remove' })
                    .addClass('uec-admin-btn uec-admin-btn-danger').css({ padding: '3px 8px', fontSize: '11px' }).html('&times;')
                    .on('click', function () {
                        confirmDelete({
                            title: 'Remove Video?',
                            message: 'Remove "' + (item.title || 'this video') + '" from Replays & Shorts?',
                            confirmText: 'Remove',
                            onConfirm: function () { videoHighlightsState.splice(idx, 1); renderVideosEditor(); }
                        });
                    });
                $row.append(makeSmallSwitch(item.enabled !== false, function (v) {
                    item.enabled = v;
                    renderVideosEditor();
                }), $title, $url, $del);
                $wrap.append($row);
            });
        }

        function renderBroadcastStreamsEditor() {
            var $wrap = $('#bcStreamsList').empty();
            if (!broadcastStreamsState.length) {
                $wrap.append($('<div>').addClass('uec-admin-empty').text('No streams added. Click "+ Add Stream" and paste YouTube Live or Twitch URLs.'));
                return;
            }
            broadcastStreamsState.forEach(function (item, idx) {
                var $row = $('<div>').addClass('uec-ov-link-row is-custom' + (item.enabled !== false ? '' : ' is-off'));
                var $lbl = $('<input>').attr({ type: 'text', placeholder: 'Stream label (e.g. Main Cast)', maxlength: 36 })
                    .addClass('uec-admin-input uec-ov-link-label-inp').val(item.label || '')
                    .on('input', function () { item.label = $(this).val(); });
                var $url = $('<input>').attr({ type: 'text', placeholder: 'YouTube Live or Twitch URL', maxlength: 220 })
                    .addClass('uec-admin-input').css({ flex: 1, minWidth: '140px', padding: '4px 7px', fontSize: '12px' })
                    .val(item.url || '').on('input', function () { item.url = $(this).val(); });
                var $del = $('<button>').attr({ type: 'button', title: 'Remove' })
                    .addClass('uec-admin-btn uec-admin-btn-danger').css({ padding: '3px 8px', fontSize: '11px' }).html('&times;')
                    .on('click', function () {
                        confirmDelete({
                            title: 'Remove Stream Link?',
                            message: 'Remove "' + (item.label || 'this stream') + '" from Live Broadcast?',
                            confirmText: 'Remove',
                            onConfirm: function () { broadcastStreamsState.splice(idx, 1); renderBroadcastStreamsEditor(); }
                        });
                    });
                $row.append(makeSmallSwitch(item.enabled !== false, function (v) {
                    item.enabled = v;
                    renderBroadcastStreamsEditor();
                }), $lbl, $url, $del);
                $wrap.append($row);
            });
        }

        function renderBroadcastScheduleEditor() {
            var $wrap = $('#bcScheduleList').empty();
            if (!broadcastScheduleState.length) {
                $wrap.append($('<div>').addClass('uec-admin-empty').text('No scheduled matches yet. Click "+ Add Match" to list match timings & casters.'));
                return;
            }
            broadcastScheduleState.forEach(function (item, idx) {
                var $row = $('<div>').addClass('uec-ov-link-row is-custom');
                var $match = $('<input>').attr({ type: 'text', placeholder: 'Match 1 · Erangel', maxlength: 48 })
                    .addClass('uec-admin-input').css({ width: '135px', padding: '4px 7px', fontSize: '12px' })
                    .val(item.matchLabel || '').on('input', function () { item.matchLabel = $(this).val(); });
                var $time = $('<input>').attr({ type: 'text', placeholder: '7:00 PM IST', maxlength: 36 })
                    .addClass('uec-admin-input').css({ width: '105px', padding: '4px 7px', fontSize: '12px' })
                    .val(item.timeLabel || '').on('input', function () { item.timeLabel = $(this).val(); });
                var $casters = $('<input>').attr({ type: 'text', placeholder: 'Casters', maxlength: 60 })
                    .addClass('uec-admin-input').css({ flex: 1, minWidth: '100px', padding: '4px 7px', fontSize: '12px' })
                    .val(item.casters || '').on('input', function () { item.casters = $(this).val(); });
                var $st = $('<select>').addClass('uec-admin-input').css({ width: '96px', padding: '4px 5px', fontSize: '12px' })
                    .append($('<option>').val('Upcoming').text('Upcoming'), $('<option>').val('Live').text('Live'), $('<option>').val('Replay').text('Replay'))
                    .val(item.status || 'Upcoming').on('change', function () { item.status = $(this).val(); });
                var $del = $('<button>').attr({ type: 'button', title: 'Remove' })
                    .addClass('uec-admin-btn uec-admin-btn-danger').css({ padding: '3px 8px', fontSize: '11px' }).html('&times;')
                    .on('click', function () {
                        confirmDelete({
                            title: 'Remove Match?',
                            message: 'Remove "' + (item.matchLabel || 'this scheduled match') + '" from the broadcast schedule?',
                            confirmText: 'Remove',
                            onConfirm: function () { broadcastScheduleState.splice(idx, 1); renderBroadcastScheduleEditor(); }
                        });
                    });
                $row.append($match, $time, $casters, $st, $del);
                $wrap.append($row);
            });
        }

        function renderBroadcastArchivesEditor() {
            var $wrap = $('#bcArchivesList').empty();
            if (!broadcastArchivesState.length) {
                $wrap.append($('<div>').addClass('uec-admin-empty').text('No archived champions yet. Use "Archive Winner" in Stream Overlay or "+ Add Archive".'));
                return;
            }
            broadcastArchivesState.forEach(function (item, idx) {
                var $row = $('<div>').addClass('uec-ov-link-row is-custom');
                var $title = $('<input>').attr({ type: 'text', placeholder: 'Tournament Title', maxlength: 60 })
                    .addClass('uec-admin-input').css({ width: '140px', padding: '4px 7px', fontSize: '12px' })
                    .val(item.title || '').on('input', function () { item.title = $(this).val(); });
                var $win = $('<input>').attr({ type: 'text', placeholder: 'Winner Squad', maxlength: 48 })
                    .addClass('uec-admin-input').css({ width: '120px', padding: '4px 7px', fontSize: '12px' })
                    .val(item.winnerTeam || '').on('input', function () { item.winnerTeam = $(this).val(); });
                var $pts = $('<input>').attr({ type: 'number', min: 0, max: 9999, placeholder: 'Pts' })
                    .addClass('uec-admin-input').css({ width: '62px', padding: '4px 5px', fontSize: '12px', textAlign: 'center' })
                    .val(Number(item.totalPts || 0)).on('input', function () { item.totalPts = parseInt($(this).val(), 10) || 0; });
                var $vod = $('<input>').attr({ type: 'text', placeholder: 'YouTube VOD URL', maxlength: 220 })
                    .addClass('uec-admin-input').css({ flex: 1, minWidth: '120px', padding: '4px 7px', fontSize: '12px' })
                    .val(item.vodUrl || '').on('input', function () { item.vodUrl = $(this).val(); });
                var $del = $('<button>').attr({ type: 'button', title: 'Remove' })
                    .addClass('uec-admin-btn uec-admin-btn-danger').css({ padding: '3px 8px', fontSize: '11px' }).html('&times;')
                    .on('click', function () {
                        confirmDelete({
                            title: 'Remove Archive Entry?',
                            message: 'Remove "' + (item.title || item.winnerTeam || 'this archive') + '" from Past Champions & VOD Archive?',
                            confirmText: 'Remove',
                            onConfirm: function () { broadcastArchivesState.splice(idx, 1); renderBroadcastArchivesEditor(); }
                        });
                    });
                $row.append($title, $win, $pts, $vod, $del);
                $wrap.append($row);
            });
        }

        function renderNewsletterSubscribers(list) {
            if (Array.isArray(list)) {
                newsletterState = list;
            }
            var q = $.trim($('#uecNewsletterSearch').val() || '').toLowerCase();
            var visible = newsletterState.filter(function (sub) {
                if (!q) {
                    return true;
                }
                return ((sub.email || '') + ' ' + (sub.source || '')).toLowerCase().indexOf(q) !== -1;
            });
            $('#uecNewsletterCount').text(newsletterState.length);
            $('#uecNavCountNewsletter').text(newsletterState.length);
            var $wrap = $('#uecNewsletterList').empty();
            if (!newsletterState.length) {
                $wrap.append($('<div>').addClass('uec-admin-empty').text('No newsletter signups yet.'));
                return;
            }
            if (!visible.length) {
                $wrap.append($('<div>').addClass('uec-admin-empty').text('No subscribers match "' + q + '".'));
                return;
            }
            visible.forEach(function (sub) {
                var $item = $('<div>').addClass('uec-admin-row-item');
                var $info = $('<div>').addClass('uec-admin-row-main').append(
                    $('<strong>').text(sub.email || ''),
                    $('<span>').addClass('uec-admin-row-sub').text((sub.source || 'site') + (sub.createdAt ? ' · ' + formatDate(sub.createdAt) : ''))
                );
                var $del = $('<button>').attr('type', 'button').addClass('uec-admin-btn uec-admin-btn-danger')
                    .css({ padding: '4px 9px', fontSize: '11px' }).text('Remove')
                    .on('click', function () {
                        confirmDelete({
                            title: 'Remove Subscriber?',
                            message: 'Remove "' + (sub.email || 'this email') + '" from newsletter subscribers?',
                            confirmText: 'Remove',
                            onConfirm: function () {
                                window.UECAuth.apiFetch('/api/admin/newsletter/' + encodeURIComponent(sub.id), { method: 'DELETE' })
                                    .then(function () {
                                        notify('Subscriber removed.');
                                        loadOverview();
                                    });
                            }
                        });
                    });
                $item.append($info, $del);
                $wrap.append($item);
            });
        }

        function renderPaymentsLedger() {
            var $list = $('#uecPaymentsList');
            if (!$list.length) {
                return;
            }
            $list.empty();
            var all = (cachedOverview && Array.isArray(cachedOverview.registrations)) ? cachedOverview.registrations : [];
            var paidCount = 0;
            var pendingPayCount = 0;
            all.forEach(function (r) {
                var ps = (r.paymentStatus || '').toLowerCase();
                if (ps === 'paid') {
                    paidCount += 1;
                } else if (ps !== 'free' && (r.status || 'Pending') !== 'Rejected') {
                    pendingPayCount += 1;
                }
            });
            $('#uecPaymentsSummary').text(paidCount + ' paid · ' + pendingPayCount + ' pending review');

            var pf = $('#uecPaymentsFilter').val() || '';
            var q = $.trim($('#uecPaymentsSearch').val() || '').toLowerCase();
            var filtered = all.filter(function (r) {
                var ps = r.paymentStatus || 'Pending';
                if (pf === 'Pending' && (ps === 'Paid' || ps === 'Free')) {
                    return false;
                } else if (pf === 'Paid' && ps !== 'Paid') {
                    return false;
                } else if (pf === 'Free' && ps !== 'Free') {
                    return false;
                }
                if (q) {
                    var hay = [r.teamName, r.captainIgn, r.userEmail, r.paymentRef, r.razorpayPaymentId, r.tournamentTitle].join(' ').toLowerCase();
                    if (hay.indexOf(q) === -1) {
                        return false;
                    }
                }
                return true;
            });

            if (!filtered.length) {
                $list.append($('<div>').addClass('uec-admin-empty').text('No payment records match this filter.'));
                return;
            }

            filtered.forEach(function (reg) {
                var $row = $('<div>').addClass('uec-admin-row');
                var $info = $('<div>').addClass('uec-admin-row-info');
                var refText = reg.razorpayPaymentId || reg.paymentRef || 'No payment reference';
                var ps = reg.paymentStatus || 'Pending';
                var st = reg.status || 'Pending';
                var $head = $('<div>').addClass('d-flex align-items-center flex-wrap').css('gap', '8px').append(
                    $('<strong>').text(reg.teamName || reg.captainIgn || 'Squad'),
                    $('<span>').addClass('uec-status-pill ' + (ps === 'Paid' ? 'is-open' : (ps === 'Free' ? 'is-upcoming' : 'is-live'))).text(ps),
                    $('<span>').addClass('uec-status-pill ' + regStatusPillClass(st)).text(st)
                );
                $info.append(
                    $head,
                    $('<span>').text((reg.tournamentTitle || 'Tournament') + ' · Ref: ' + refText),
                    $('<span>').text((reg.captainIgn || '—') + (reg.userEmail ? ' · ' + reg.userEmail : '') + (reg.contact ? ' · ' + reg.contact : ''))
                );
                var $actions = $('<div>').addClass('uec-admin-row-actions');
                if (st !== 'Approved') {
                    $actions.append(
                        $('<button>').attr('type', 'button').addClass('uec-admin-btn uec-admin-btn-primary').text('Approve')
                            .on('click', function () { updateRegistrationStatusInline(reg.id, 'Approved'); })
                    );
                }
                if (st !== 'Rejected') {
                    $actions.append(
                        $('<button>').attr('type', 'button').addClass('uec-admin-btn uec-admin-btn-danger').text('Reject')
                            .on('click', function () { updateRegistrationStatusInline(reg.id, 'Rejected'); })
                    );
                }
                $actions.append(
                    $('<button>').attr('type', 'button').addClass('uec-admin-btn').text('Open Sheet')
                        .on('click', function () {
                            $('#uecRegSearch').val(reg.teamName || reg.captainIgn || '');
                            renderRegistrations();
                            switchTab('registrations');
                        })
                );
                $row.append($info, $actions);
                $list.append($row);
            });
        }

        function updateCommsMailSummary() {
            var all = (cachedOverview && Array.isArray(cachedOverview.registrations)) ? cachedOverview.registrations : [];
            var tid = $('#uecCommsTournamentSelect').val() || '';
            var approvedWithEmail = all.filter(function (r) {
                if (tid && String(r.tournamentId) !== String(tid)) {
                    return false;
                }
                return (r.status || '') === 'Approved' && Boolean($.trim(r.userEmail || ''));
            }).length;
            $('#uecCommsMailMeta').text(
                approvedWithEmail + ' approved squad' + (approvedWithEmail === 1 ? '' : 's') + ' with email addresses ready'
            );
            $('#uecCommsSendApprovalBtn').prop('disabled', approvedWithEmail === 0);
        }

        function renderCommsCenter() {
            var tournaments = (cachedOverview && Array.isArray(cachedOverview.tournaments)) ? cachedOverview.tournaments : [];
            var mailEnabled = Boolean(cachedOverview && cachedOverview.mailEnabled);
            var $badge = $('#uecCommsTransportBadge');
            if ($badge.length) {
                $badge
                    .toggleClass('is-ok', mailEnabled)
                    .toggleClass('is-error', !mailEnabled)
                    .text(mailEnabled ? 'Mail Ready' : 'Mail Not Configured');
            }

            var $sel = $('#uecCommsTournamentSelect');
            if ($sel.length) {
                var prev = $sel.val() || '';
                $sel.empty().append($('<option>').val('').text('All Tournaments'));
                tournaments.forEach(function (t) {
                    $sel.append($('<option>').val(String(t.id)).text(t.title + ' (' + Number(t.eligibleCount || 0) + ' approved)'));
                });
                if (prev) {
                    $sel.val(prev);
                }
            }

            var setCount = 0;
            var $rooms = $('#uecCommsRoomsList');
            if ($rooms.length) {
                $rooms.empty();
                if (!tournaments.length) {
                    $rooms.append($('<div>').addClass('uec-admin-empty').text('No tournaments created yet.'));
                } else {
                    tournaments.forEach(function (t) {
                        if (t.hasRoomCredentials) {
                            setCount += 1;
                        }
                        var $row = $('<div>').addClass('uec-admin-row');
                        var $info = $('<div>').addClass('uec-admin-row-info');
                        var relLabel = 'Not set';
                        if (t.hasRoomCredentials) {
                            var relMs = Number(t.roomReleaseAt || 0);
                            relLabel = relMs > Date.now()
                                ? ('Scheduled ' + new Date(relMs).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }))
                                : 'Released';
                        }
                        $info.append(
                            $('<div>').addClass('d-flex align-items-center flex-wrap').css('gap', '8px').append(
                                $('<strong>').text(t.title || 'Tournament'),
                                $('<span>').addClass('uec-status-pill ' + statusPillClass(t.status)).text(t.status || 'Upcoming')
                            ),
                            $('<span>').addClass('uec-room-cred-tag ' + (t.hasRoomCredentials ? 'is-set' : '')).text(
                                t.hasRoomCredentials
                                    ? ('Room ID: ' + (t.roomId || '—') + ' · Pass: ' + (t.roomPassword || '—') + ' · ' + relLabel)
                                    : 'Room ID & Password not configured'
                            ),
                            $('<span>').text(
                                'Approved: ' + Number(t.eligibleCount || 0) + ' · WhatsApp Sent: ' + Number(t.notifiedCount || 0)
                            )
                        );
                        var $actions = $('<div>').addClass('uec-admin-row-actions');
                        $actions.append(
                            $('<button>').attr('type', 'button').addClass('uec-admin-btn').text(t.hasRoomCredentials ? 'Edit Room' : 'Set Room')
                                .on('click', function () { openRoomModal(t); })
                        );
                        var $sendRoomBtn = $('<button>')
                            .attr('type', 'button')
                            .addClass('uec-admin-btn uec-admin-btn-primary')
                            .html('<i class="fas fa-paper-plane mr-1"></i>Room Mails')
                            .prop('disabled', !(t.hasRoomCredentials && mailEnabled))
                            .on('click', function () {
                                var $b = $(this);
                                var orig = $b.html();
                                $b.prop('disabled', true).html('<i class="fas fa-spinner fa-spin mr-1"></i>Sending...');
                                window.UECAuth.apiFetch('/api/admin/tournaments/' + encodeURIComponent(t.id) + '/room/send-mails', {
                                    method: 'POST',
                                    body: JSON.stringify({ resend: false })
                                }).then(function (r) {
                                    return r.json().then(function (body) {
                                        if (!r.ok) {
                                            throw new Error((body && body.detail) || 'Failed to send room emails.');
                                        }
                                        return body;
                                    });
                                }).then(function (res) {
                                    var sent = Number(res.sent || 0);
                                    var skipped = Number(res.skippedAlreadySent || 0);
                                    var failed = Number(res.failed || 0);
                                    if (failed > 0) {
                                        notify('Room mails: ' + sent + ' sent, ' + failed + ' failed (' + (res.lastError || 'check config') + ').');
                                    } else if (sent > 0) {
                                        notify('Room ID & Password emailed to ' + sent + ' approved squad(s).');
                                    } else if (skipped > 0) {
                                        notify('All ' + skipped + ' squad(s) already received this Room ID & Password.');
                                    } else {
                                        notify('No approved squads with email addresses found.');
                                    }
                                }).catch(function (err) {
                                    notify((err && err.message) || 'Could not send room emails.');
                                }).finally(function () {
                                    $b.prop('disabled', false).html(orig);
                                });
                            });
                        $actions.append($sendRoomBtn);
                        $row.append($info, $actions);
                        $rooms.append($row);
                    });
                }
            }
            $('#uecNavCountRooms').text(setCount);
            updateCommsMailSummary();
        }

        function saveBroadcastSettings() {
            var payload = {
                broadcastLiveEnabled: $('#bcLiveToggle').is(':checked'),
                broadcastOverlayKey: $('#bcOverlayKey').val() || 'default',
                broadcastStreams: broadcastStreamsState.map(function (s, i) {
                    return {
                        id: String(s.id || ('st-' + i)),
                        label: $.trim(s.label || 'Stream ' + (i + 1)),
                        url: $.trim(s.url || ''),
                        enabled: s.enabled !== false
                    };
                }),
                broadcastSchedule: broadcastScheduleState.map(function (m, i) {
                    return {
                        id: String(m.id || ('sc-' + i)),
                        matchLabel: $.trim(m.matchLabel || ''),
                        game: $.trim(m.game || 'BGMI'),
                        timeLabel: $.trim(m.timeLabel || ''),
                        casters: $.trim(m.casters || ''),
                        status: String(m.status || 'Upcoming'),
                        vodUrl: $.trim(m.vodUrl || '')
                    };
                }),
                broadcastArchives: broadcastArchivesState.map(function (a, i) {
                    return {
                        id: String(a.id || ('ar-' + i)),
                        title: $.trim(a.title || ''),
                        game: $.trim(a.game || 'BGMI'),
                        winnerTeam: $.trim(a.winnerTeam || ''),
                        totalPts: Math.max(0, parseInt(a.totalPts, 10) || 0),
                        kills: Math.max(0, parseInt(a.kills, 10) || 0),
                        vodUrl: $.trim(a.vodUrl || ''),
                        dateLabel: $.trim(a.dateLabel || '')
                    };
                })
            };
            $('#bcSaveBtn').prop('disabled', true).text('Saving...');
            window.UECAuth.apiFetch('/api/admin/settings', {
                method: 'PUT',
                body: JSON.stringify(payload)
            }).then(function (r) {
                if (!r.ok) {
                    throw new Error('Failed');
                }
                notify('Broadcast settings published.');
                loadOverview();
            }).catch(function () {
                notify('Could not save broadcast settings.');
            }).finally(function () {
                $('#bcSaveBtn').prop('disabled', false).text('Save Broadcast');
            });
        }

        function updatePopupThumbPreview(rawUrl) {
            var val = $.trim(rawUrl || '');
            var $img = $('#cfgPopupThumbImg');
            var $empty = $('#cfgPopupThumbEmpty');
            if (!val || !(/^(https?:\/\/|\/)/i.test(val) || /^[a-z0-9._/-]+\.(png|jpe?g|webp|gif|svg)(\?.*)?$/i.test(val))) {
                $img.hide().attr('src', '');
                $empty.text(val ? 'Invalid image URL' : 'Paste an image URL to preview').show();
                return;
            }
            $img.off('load error').on('load', function () {
                $img.show();
                $empty.hide();
            }).on('error', function () {
                $img.hide();
                $empty.text('Could not load image preview').show();
            }).attr('src', val);
        }

        function getPopupSettingsPayload() {
            return {
                announcementPopupEnabled: $('#cfgPopupEnabled').is(':checked'),
                announcementPopupImageUrl: $.trim($('#cfgPopupImageUrl').val()),
                announcementPopupTitle: $.trim($('#cfgPopupTitle').val()),
                announcementPopupMessage: $.trim($('#cfgPopupMessage').val()),
                announcementPopupButtonText: $.trim($('#cfgPopupButtonText').val()),
                announcementPopupButtonUrl: $.trim($('#cfgPopupButtonUrl').val())
            };
        }

        function populateSettingsForm(cfg) {
            cfg = cfg || {};
            var enabled = cfg.chatEnabled !== false;
            var popupOn = Boolean(cfg.announcementPopupEnabled);
            $('#cfgAnnouncement').val(cfg.announcement || '');
            $('#uecQuickAnnouncementInput').val(cfg.announcement || '');
            $('#popupBannerInput').val(cfg.announcement || '');
            $('#cfgPopupEnabled').prop('checked', popupOn);
            $('#cfgPopupBadge').toggleClass('is-on', popupOn).toggleClass('is-off', !popupOn).text(popupOn ? 'ON' : 'OFF');
            $('#uecNavBadgePopup').toggleClass('is-on', popupOn).text(popupOn ? 'ON' : 'OFF');
            $('#cfgPopupImageUrl').val(cfg.announcementPopupImageUrl || '');
            $('#cfgPopupTitle').val(cfg.announcementPopupTitle || '');
            $('#cfgPopupMessage').val(cfg.announcementPopupMessage || '');
            $('#cfgPopupButtonText').val(cfg.announcementPopupButtonText || '');
            $('#cfgPopupButtonUrl').val(cfg.announcementPopupButtonUrl || '');
            updatePopupThumbPreview(cfg.announcementPopupImageUrl || '');
            $('#cfgChatEnabled').prop('checked', enabled);
            $('#uecQuickChatSwitch').prop('checked', enabled);
            $('#cfgHeroTagline').val(cfg.heroTagline || '');
            $('#cfgHeroTitle').val(cfg.heroTitle || '');
            $('#cfgHeroSubtitle').val(cfg.heroSubtitle || '');
            $('#cfgHeroDescription').val(cfg.heroDescription || '');
            $('#cfgAboutTitle').val(cfg.aboutTitle || '');
            $('#cfgAboutDescription').val(cfg.aboutDescription || '');
            $('#cfgTournamentsTitle').val(cfg.tournamentsTitle || '');
            $('#cfgTournamentsSubtitle').val(cfg.tournamentsSubtitle || '');
            $('#cfgTournamentsStatus').val(cfg.tournamentsStatus || '');
            $('#cfgContactEmail').val(cfg.contactEmail || '');
            $('#cfgLegalEntityName').val(cfg.legalEntityName || 'UNITE ESPORTS COMMUNITY (UEC)');
            $('#cfgSupportPhone').val(cfg.supportPhone || '');
            $('#cfgBusinessAddress').val(cfg.businessAddress || '');
            $('#cfgDiscordUrl').val(cfg.discordUrl || '');
            $('#cfgInstagramUrl').val(cfg.instagramUrl || '');
            $('#cfgYoutubeUrl').val(cfg.youtubeUrl || '');
            $('#cfgDiscordServerId').val(cfg.discordServerId || '');
            socialLinksState = Array.isArray(cfg.socialLinks) ? cfg.socialLinks.map(function (x) { return $.extend({}, x); }) : [];
            videoHighlightsState = Array.isArray(cfg.videoHighlights) ? cfg.videoHighlights.map(function (x) { return $.extend({}, x); }) : [];
            broadcastStreamsState = Array.isArray(cfg.broadcastStreams) ? cfg.broadcastStreams.map(function (x) { return $.extend({}, x); }) : [];
            broadcastScheduleState = Array.isArray(cfg.broadcastSchedule) ? cfg.broadcastSchedule.map(function (x) { return $.extend({}, x); }) : [];
            broadcastArchivesState = Array.isArray(cfg.broadcastArchives) ? cfg.broadcastArchives.map(function (x) { return $.extend({}, x); }) : [];
            updateBroadcastLiveBadge(Boolean(cfg.broadcastLiveEnabled));
            if ($('#bcOverlayKey option[value="' + String(cfg.broadcastOverlayKey || 'default').replace(/"/g, '') + '"]').length) {
                $('#bcOverlayKey').val(cfg.broadcastOverlayKey || 'default');
            }
            renderSocialLinksEditor();
            renderVideosEditor();
            renderBroadcastStreamsEditor();
            renderBroadcastScheduleEditor();
            renderBroadcastArchivesEditor();
            var upiOn = Boolean(cfg.upiScannerEnabled);
            $('#cfgUpiScannerEnabled').prop('checked', upiOn);
            $('#cfgUpiBadge').toggleClass('is-on', upiOn).toggleClass('is-off', !upiOn).text(upiOn ? 'ON' : 'OFF');
            $('#uecNavBadgeUpi').toggleClass('is-on', upiOn).text(upiOn ? 'ON' : 'OFF');
            $('#cfgUpiId').val(cfg.upiId || '');
            $('#cfgUpiPayeeName').val(cfg.upiPayeeName || 'Unite Esports Community');
            updateUpiScannerPreview();

            var sheetAuto = cfg.googleSheetAutoSync !== false;
            $('#cfgGoogleSheetAutoSync').prop('checked', sheetAuto);
            $('#cfgSheetAutoBadge').toggleClass('is-on', sheetAuto).toggleClass('is-off', !sheetAuto).text(sheetAuto ? 'AUTO' : 'MANUAL');

            var nlAuto = cfg.newsletterAutoAlert !== false;
            $('#cfgNewsletterAutoAlert').prop('checked', nlAuto);
            $('#cfgNewsletterAutoBadge').toggleClass('is-on', nlAuto).toggleClass('is-off', !nlAuto).text(nlAuto ? 'AUTO' : 'OFF');
            var nlMailOk = Boolean(cachedOverview && cachedOverview.mailEnabled);
            $('#uecNlTransportBadge')
                .toggleClass('is-ok', nlMailOk)
                .toggleClass('is-error', !nlMailOk)
                .text(nlMailOk ? 'Mail Ready' : 'Mail Not Configured');
            $('#cfgGoogleSheetUrl').val(cfg.googleSheetUrl || '');
            $('#cfgGoogleSheetWebhookUrl').val(cfg.googleSheetWebhookUrl || '');
            var openUrl = $.trim(cfg.googleSheetUrl || '');
            if (openUrl) {
                $('#uecOpenLinkedSheetBtn').attr('href', openUrl).show();
            } else {
                $('#uecOpenLinkedSheetBtn').attr('href', '#').hide();
            }
            var svcEmail = (cachedOverview && cachedOverview.googleSheetsServiceEmail) || '';
            $('#uecSheetServiceEmail').text(svcEmail || 'Not available (no serviceAccountKey)');
            renderSheetSyncSummary();

            $('#uecOverviewChatState').text(enabled ? 'Active for signed-in members' : 'Paused by admins');
            updateHeroPreview();
        }

        function renderSheetSyncSummary() {
            var $wrap = $('#uecSheetSyncStatusList').empty();
            var cfg = (cachedOverview && cachedOverview.settings) ? cachedOverview.settings : {};
            var tournaments = (cachedOverview && Array.isArray(cachedOverview.tournaments)) ? cachedOverview.tournaments : [];
            var syncState = (cfg.googleSheetSyncState && typeof cfg.googleSheetSyncState === 'object') ? cfg.googleSheetSyncState : {};
            var perUrls = (cfg.googleSheetTournamentUrls && typeof cfg.googleSheetTournamentUrls === 'object') ? cfg.googleSheetTournamentUrls : {};
            if (!tournaments.length) {
                return;
            }
            var hasAnyError = false;
            tournaments.forEach(function (t) {
                var tid = String(t.id || '');
                var st = syncState[tid] || {};
                if (st.lastError) {
                    hasAnyError = true;
                }
                var customUrl = perUrls[tid] || '';
                var targetUrl = st.sheetUrl || customUrl || cfg.googleSheetUrl || '';
                var badgeText = t.title + ': ';
                if (st.lastError) {
                    badgeText += 'Error - ' + st.lastError;
                } else if (st.ok) {
                    var ts = st.lastSyncedAt ? new Date(Number(st.lastSyncedAt)).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
                    badgeText += (st.rowCount || 0) + ' rows (' + (st.tabTitle || 'tab') + (ts ? ' · ' + ts : '') + ')';
                } else {
                    badgeText += (Number(t.eligibleCount || 0) + ' approved');
                }
                var $chip = $('<div>')
                    .addClass('uec-sheet-sync-pill ' + (st.lastError ? 'is-error' : (st.ok ? 'is-ok' : '')));
                $chip.append($('<span>').text(badgeText));
                if (targetUrl) {
                    $chip.append(
                        $('<a>')
                            .attr({ href: targetUrl, target: '_blank', rel: 'noopener noreferrer' })
                            .addClass('uec-admin-link-inline')
                            .text('Open')
                    );
                }
                $wrap.append($chip);
            });
            if (hasAnyError) {
                $('#uecSheetSetupDrawer').prop('hidden', false);
            }
        }

        function statusPillClass(st) {
            var key = String(st || 'Upcoming').toLowerCase();
            if (key === 'open') {
                return 'is-open';
            }
            if (key === 'live') {
                return 'is-live';
            }
            if (key === 'completed') {
                return 'is-done';
            }
            return 'is-upcoming';
        }

        function toDatetimeLocalValue(ms) {
            if (!ms) {
                return '';
            }
            var d = new Date(Number(ms));
            if (isNaN(d.getTime())) {
                return '';
            }
            function pad(n) { return n < 10 ? '0' + n : String(n); }
            return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) +
                'T' + pad(d.getHours()) + ':' + pad(d.getMinutes());
        }

        var activeRoomTournamentId = null;

        function openRoomModal(t) {
            activeRoomTournamentId = String(t.id);
            $('#uecRoomModalTitle').text(t.title || 'Room Credentials');
            $('#uecRoomModalSub').text(
                (t.game || 'UEC') + ' · Eligible Approved Squads: ' + Number(t.eligibleCount || 0) +
                ' · WhatsApp Sent: ' + Number(t.notifiedCount || 0)
            );
            $('#uecRoomIdInput').val(t.roomId || '');
            $('#uecRoomPassInput').val(t.roomPassword || '');
            $('#uecRoomReleaseInput').val(toDatetimeLocalValue(t.roomReleaseAt));
            var waEnabled = Boolean(cachedOverview && cachedOverview.whatsappEnabled);
            var mailEnabled = Boolean(cachedOverview && cachedOverview.mailEnabled);
            var parts = [
                waEnabled ? 'WhatsApp auto-push: ON' : 'WhatsApp API: OFF',
                mailEnabled ? 'Email auto-push: ON' : 'Email transport: OFF'
            ];
            $('#uecRoomWaNote').text(parts.join(' · ') + ' (player dashboards also unlock at release time).');
            $('#uecRoomSendMailsBtn').prop('disabled', !(t.hasRoomCredentials && mailEnabled));
            $('#uecRoomModalBackdrop').addClass('is-open');
        }

        function closeRoomModal() {
            $('#uecRoomModalBackdrop').removeClass('is-open');
            activeRoomTournamentId = null;
        }

        function renderTournaments(items) {
            var $list = $('#uecAdminTournamentsList').empty();
            if (!items || !items.length) {
                $list.append($('<div>').addClass('uec-admin-empty').text('No tournaments added yet. Create one on the left.'));
                return;
            }
            items.forEach(function (t) {
                var $row = $('<div>').addClass('uec-admin-row');
                var $info = $('<div>').addClass('uec-admin-row-info');
                var slotsMeta = Number(t.maxSlots || 0) > 0
                    ? (Number(t.registrationCount || 0) + ' / ' + t.maxSlots + ' squads')
                    : (Number(t.registrationCount || 0) + ' squads');
                var feeMeta = t.entryFee ? ('Entry: ' + t.entryFee) : 'Free Entry';
                var meta = [t.game, t.schedule, feeMeta, t.prize, slotsMeta].filter(Boolean).join(' · ');
                var $titleLine = $('<div>').addClass('d-flex align-items-center flex-wrap').css('gap', '8px');
                $titleLine.append(
                    $('<strong>').text(t.title),
                    $('<span>').addClass('uec-status-pill ' + statusPillClass(t.status)).text(t.status || 'Upcoming')
                );
                var roomSummary = 'Room credentials not set';
                if (t.hasRoomCredentials) {
                    var relMs = Number(t.roomReleaseAt || 0);
                    var relLabel = relMs > Date.now()
                        ? ('Releases ' + new Date(relMs).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }))
                        : 'Released';
                    roomSummary = 'Room ID: ' + (t.roomId || '—') + ' · Pass: ' + (t.roomPassword || '—') +
                        ' · ' + relLabel + ' · WhatsApp ' + Number(t.notifiedCount || 0) + '/' + Number(t.eligibleCount || 0);
                }
                $info.append(
                    $titleLine,
                    $('<span>').text(meta || 'No schedule set'),
                    $('<span>').addClass('uec-room-cred-tag ' + (t.hasRoomCredentials ? 'is-set' : '')).text(roomSummary)
                );

                var $actions = $('<div>').addClass('uec-admin-row-actions');
                var cfgSettings = (cachedOverview && cachedOverview.settings) ? cachedOverview.settings : {};
                var syncMap = (cfgSettings.googleSheetSyncState && typeof cfgSettings.googleSheetSyncState === 'object') ? cfgSettings.googleSheetSyncState : {};
                var perUrlsMap = (cfgSettings.googleSheetTournamentUrls && typeof cfgSettings.googleSheetTournamentUrls === 'object') ? cfgSettings.googleSheetTournamentUrls : {};
                var tSync = syncMap[String(t.id)] || {};
                var tSheetUrl = tSync.sheetUrl || perUrlsMap[String(t.id)] || cfgSettings.googleSheetUrl || '';

                var $roomBtn = $('<button>')
                    .attr('type', 'button')
                    .addClass('uec-admin-btn')
                    .text(t.hasRoomCredentials ? 'Edit Room' : 'Set Room')
                    .on('click', function () {
                        openRoomModal(t);
                    });
                var $sheetBtn = $('<button>')
                    .attr('type', 'button')
                    .addClass('uec-admin-btn')
                    .attr('title', 'Link a custom Google Sheet URL for this tournament or sync its tab')
                    .text(perUrlsMap[String(t.id)] ? 'Custom Sheet' : 'Link Sheet')
                    .on('click', function () {
                        var current = perUrlsMap[String(t.id)] || '';
                        var nextUrl = window.prompt(
                            'Dedicated Google Sheet URL for "' + (t.title || 'Tournament') + '" (leave blank to use Master Google Sheet):',
                            current
                        );
                        if (nextUrl === null) {
                            return;
                        }
                        window.UECAuth.apiFetch('/api/admin/tournaments/' + encodeURIComponent(t.id) + '/sheet', {
                            method: 'PUT',
                            body: JSON.stringify({ sheetUrl: $.trim(nextUrl) })
                        }).then(function (r) {
                            return r.json().then(function (body) {
                                if (!r.ok) {
                                    throw new Error((body && body.detail) || 'Failed to update tournament sheet.');
                                }
                                return body;
                            });
                        }).then(function (res) {
                            if (res && res.syncResult && res.syncResult.ok) {
                                notify('Tournament Google Sheet synced (' + (res.syncResult.rowCount || 0) + ' approved).');
                            } else if (res && res.syncResult && res.syncResult.lastError) {
                                notify('Sheet saved, sync notice: ' + res.syncResult.lastError);
                            } else {
                                notify('Tournament Google Sheet setting updated.');
                            }
                            loadOverview();
                        }).catch(function (err) {
                            notify((err && err.message) || 'Could not link tournament sheet.');
                        });
                    });
                var $viewSquads = $('<button>')
                    .attr('type', 'button')
                    .addClass('uec-admin-btn')
                    .text('Squads (' + Number(t.registrationCount || 0) + ')')
                    .on('click', function () {
                        $('#uecRegFilterTournament').val(String(t.id));
                        renderRegistrations();
                        switchTab('registrations');
                    });
                var $select = $('<select>').addClass('uec-admin-select');
                ['Upcoming', 'Open', 'Live', 'Completed'].forEach(function (st) {
                    $select.append($('<option>').val(st).text(st).prop('selected', t.status === st));
                });
                $select.on('change', function () {
                    window.UECAuth.apiFetch('/api/admin/tournaments/' + encodeURIComponent(t.id), {
                        method: 'PATCH',
                        body: JSON.stringify({ status: $select.val() })
                    }).then(function () {
                        notify('Tournament status updated.');
                        loadOverview();
                    });
                });

                var $del = $('<button>')
                    .attr('type', 'button')
                    .addClass('uec-admin-btn uec-admin-btn-danger')
                    .text('Delete')
                    .on('click', function () {
                        confirmDelete({
                            title: 'Delete Tournament?',
                            message: 'Delete "' + (t.title || 'this tournament') + '" and all its registrations? This cannot be undone.',
                            confirmText: 'Delete Tournament',
                            onConfirm: function () {
                                window.UECAuth.apiFetch('/api/admin/tournaments/' + encodeURIComponent(t.id), { method: 'DELETE' })
                                    .then(function () {
                                        notify('Tournament removed.');
                                        loadOverview();
                                    });
                            }
                        });
                    });

                $actions.append($roomBtn, $sheetBtn);
                if (tSheetUrl) {
                    $actions.append(
                        $('<a>')
                            .attr({ href: tSheetUrl, target: '_blank', rel: 'noopener noreferrer' })
                            .addClass('uec-admin-btn')
                            .text('Open Tab')
                    );
                }
                $actions.append($viewSquads, $select, $del);
                $row.append($info, $actions);
                $list.append($row);
            });
        }

        function regStatusPillClass(st) {
            var s = (st || 'Pending').toLowerCase();
            if (s === 'approved') {
                return 'is-open';
            }
            if (s === 'rejected') {
                return 'is-completed';
            }
            return 'is-live';
        }

        function getFilteredRegistrations() {
            var all = (cachedOverview && cachedOverview.registrations) ? cachedOverview.registrations : [];
            var tFilter = $('#uecRegFilterTournament').val() || '';
            var sFilter = $('#uecRegFilterStatus').val() || '';
            var q = $.trim($('#uecRegSearch').val() || '').toLowerCase();

            return all.filter(function (r) {
                if (tFilter && String(r.tournamentId) !== String(tFilter)) {
                    return false;
                }
                if (sFilter && (r.status || 'Pending') !== sFilter) {
                    return false;
                }
                if (q) {
                    var hay = [
                        r.teamName,
                        r.captainIgn,
                        r.inGameId,
                        r.contact,
                        r.squadPlayers,
                        r.userEmail,
                        r.tournamentTitle
                    ].join(' ').toLowerCase();
                    if (hay.indexOf(q) === -1) {
                        return false;
                    }
                }
                return true;
            });
        }

        function syncRegistrationTournamentOptions(tournaments) {
            var $sel = $('#uecRegFilterTournament');
            if (!$sel.length) {
                return;
            }
            var prev = $sel.val() || '';
            $sel.empty().append($('<option>').val('').text('All Tournaments'));
            (tournaments || []).forEach(function (t) {
                $sel.append(
                    $('<option>')
                        .val(String(t.id))
                        .text(t.title + ' (' + Number(t.registrationCount || 0) + ')')
                );
            });
            if (prev) {
                $sel.val(prev);
            }
        }

        function updateRegistrationStatusInline(regId, nextStatus) {
            window.UECAuth.apiFetch('/api/admin/registrations/' + encodeURIComponent(regId), {
                method: 'PATCH',
                body: JSON.stringify({ status: nextStatus })
            }).then(function (r) { return r.json(); }).then(function (res) {
                var msg = 'Registration updated to ' + nextStatus + '.';
                if (res && res.roomNotified && res.sheetSynced) {
                    msg = 'Registration approved, WhatsApp sent & Google Sheet synced.';
                } else if (res && res.roomNotified) {
                    msg = 'Registration approved & WhatsApp room details sent.';
                } else if (res && res.sheetSynced) {
                    msg = 'Registration updated to ' + nextStatus + ' & Google Sheet synced.';
                }
                notify(msg);
                loadOverview();
            });
        }

        function deleteRegistrationInline(reg) {
            var label = (reg && (reg.teamName || reg.captainIgn)) || 'this squad';
            confirmDelete({
                title: 'Delete Registration?',
                message: 'Permanently delete registration for "' + label + '"?',
                confirmText: 'Delete Registration',
                onConfirm: function () {
                    window.UECAuth.apiFetch('/api/admin/registrations/' + encodeURIComponent(reg.id), { method: 'DELETE' })
                        .then(function () {
                            notify('Registration deleted.');
                            loadOverview();
                        });
                }
            });
        }

        function sendSingleApprovalMail(reg, $btn) {
            var origHtml = $btn.html();
            $btn.prop('disabled', true).html('<i class="fas fa-spinner fa-spin"></i>');
            window.UECAuth.apiFetch('/api/admin/registrations/' + encodeURIComponent(reg.id) + '/send-mail', {
                method: 'POST'
            })
                .then(function (r) {
                    return r.json().then(function (body) {
                        if (!r.ok) {
                            throw new Error((body && body.detail) || 'Failed to send email.');
                        }
                        return body;
                    });
                })
                .then(function (res) {
                    notify('Approval email sent to ' + (res.to || reg.userEmail || 'squad') + '.');
                })
                .catch(function (err) {
                    notify((err && err.message) || 'Could not send approval email.');
                })
                .finally(function () {
                    $btn.prop('disabled', false).html(origHtml);
                });
        }

        function renderRegistrations() {
            var $list = $('#uecAdminRegistrationsList').empty();
            var $tbody = $('#uecAdminRegistrationsSheetBody').empty();
            var filtered = getFilteredRegistrations();
            var approvedCount = filtered.filter(function (r) { return (r.status || '') === 'Approved'; }).length;
            $('#uecRegApprovedBadge').text(approvedCount + ' approved');
            $('#uecSendMailsMeta').text(
                approvedCount + ' approved squad' + (approvedCount === 1 ? '' : 's') + ' in current view'
            );
            $('#uecSendApprovalMailsBtn').prop('disabled', approvedCount === 0);

            if (!filtered.length) {
                $list.append($('<div>').addClass('uec-admin-empty').text('No tournament registrations match the current filter.'));
                $tbody.append(
                    $('<tr>').append(
                        $('<td>').attr('colspan', 13).addClass('uec-sheet-empty-cell')
                            .text('No registrations match the current filter.')
                    )
                );
                return;
            }

            filtered.forEach(function (reg, idx) {
                var stVal = reg.status || 'Pending';
                var createdText = reg.createdAt
                    ? new Date(Number(reg.createdAt)).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
                    : '—';
                var payLabel = reg.paymentStatus === 'Paid'
                    ? ('Paid · ' + (reg.paymentRef || reg.razorpayPaymentId || 'Razorpay'))
                    : (reg.paymentRef ? ((reg.paymentStatus || 'Manual') + ' · ' + reg.paymentRef) : (reg.paymentStatus || 'Pending'));

                var $sheetSelect = $('<select>')
                    .addClass('uec-sheet-inline-select ' + (stVal === 'Approved' ? 'is-approved' : (stVal === 'Rejected' ? 'is-rejected' : '')));
                ['Pending', 'Approved', 'Rejected'].forEach(function (st) {
                    $sheetSelect.append($('<option>').val(st).text(st).prop('selected', stVal === st));
                });
                $sheetSelect.on('change', function () {
                    updateRegistrationStatusInline(reg.id, $sheetSelect.val());
                });

                var canMail = stVal === 'Approved' && Boolean($.trim(reg.userEmail || ''));
                var $sheetMail = $('<button>')
                    .attr({
                        type: 'button',
                        title: canMail ? ('Send approval email to ' + reg.userEmail) : 'Approve squad with email to send'
                    })
                    .addClass('uec-sheet-inline-mail')
                    .prop('disabled', !canMail)
                    .html('<i class="fas fa-paper-plane"></i>')
                    .on('click', function () {
                        sendSingleApprovalMail(reg, $(this));
                    });

                var $sheetDel = $('<button>')
                    .attr({ type: 'button', title: 'Delete registration' })
                    .addClass('uec-sheet-inline-del')
                    .html('<i class="fas fa-trash-alt"></i>')
                    .on('click', function () {
                        deleteRegistrationInline(reg);
                    });

                var $tr = $('<tr>').append(
                    $('<td>').text(idx + 1),
                    $('<td>').text(reg.userName || reg.captainIgn || '—'),
                    $('<td>').text(reg.contact || '—'),
                    $('<td>').text(reg.userEmail || '—'),
                    $('<td>').css('font-weight', '600').text(reg.teamName || 'Unnamed Squad'),
                    $('<td>').text(reg.captainIgn || '—'),
                    $('<td>').text(reg.inGameId || '—'),
                    $('<td>').addClass('uec-sheet-cell-roster').attr('title', reg.squadPlayers || '').text(reg.squadPlayers || '—'),
                    $('<td>').text(reg.tournamentTitle || '—'),
                    $('<td>').text(payLabel),
                    $('<td>').append($sheetSelect),
                    $('<td>').text(createdText),
                    $('<td>').css('white-space', 'nowrap').append($sheetMail, $sheetDel)
                );
                $tbody.append($tr);

                var $row = $('<div>').addClass('uec-admin-row');
                var $info = $('<div>').addClass('uec-admin-row-info');
                var $head = $('<div>').addClass('d-flex align-items-center flex-wrap').css('gap', '8px');
                $head.append(
                    $('<strong>').text(reg.teamName || 'Unnamed Squad'),
                    $('<span>').addClass('uec-status-pill ' + regStatusPillClass(reg.status)).text(stVal)
                );
                var line1 = [
                    reg.tournamentTitle + (reg.game ? ' (' + reg.game + ')' : ''),
                    'Captain: ' + (reg.captainIgn || '—'),
                    'UID: ' + (reg.inGameId || '—')
                ].join(' · ');
                var line2Parts = [];
                if (reg.contact) {
                    line2Parts.push('WhatsApp: ' + reg.contact);
                }
                if (reg.paymentStatus === 'Paid') {
                    line2Parts.push('Paid via Razorpay (' + (reg.paymentRef || reg.razorpayPaymentId || '') + ')');
                } else if (reg.paymentRef) {
                    line2Parts.push('Payment Ref: ' + reg.paymentRef);
                }
                if (reg.squadPlayers) {
                    line2Parts.push('Roster: ' + reg.squadPlayers);
                }
                if (reg.userEmail) {
                    line2Parts.push(reg.userEmail);
                }
                if (Number(reg.roomNotifiedAt || 0) > 0) {
                    line2Parts.push('WhatsApp Room Sent');
                } else if (reg.roomNotifyError) {
                    line2Parts.push('WhatsApp: ' + reg.roomNotifyError);
                }
                $info.append($head, $('<span>').text(line1));
                if (line2Parts.length) {
                    $info.append($('<span>').css('opacity', 0.8).text(line2Parts.join(' · ')));
                }

                var $actions = $('<div>').addClass('uec-admin-row-actions');
                var $select = $('<select>').addClass('uec-admin-select');
                ['Pending', 'Approved', 'Rejected'].forEach(function (st) {
                    $select.append($('<option>').val(st).text(st).prop('selected', stVal === st));
                });
                $select.on('change', function () {
                    updateRegistrationStatusInline(reg.id, $select.val());
                });

                var $cardMail = $('<button>')
                    .attr({
                        type: 'button',
                        title: canMail ? ('Send approval email to ' + reg.userEmail) : 'Approve squad with email to send'
                    })
                    .addClass('uec-admin-btn')
                    .prop('disabled', !canMail)
                    .html('<i class="fas fa-paper-plane"></i>')
                    .on('click', function () {
                        sendSingleApprovalMail(reg, $(this));
                    });

                var $del = $('<button>')
                    .attr('type', 'button')
                    .addClass('uec-admin-btn uec-admin-btn-danger')
                    .text('Delete')
                    .on('click', function () {
                        deleteRegistrationInline(reg);
                    });

                $actions.append($select, $cardMail, $del);
                $row.append($info, $actions);
                $list.append($row);
            });
        }

        function renderBlogPosts(posts) {
            var $list = $('#uecAdminBlogList').empty();
            if (!posts || !posts.length) {
                $list.append($('<div>').addClass('uec-admin-empty').text('No blog posts published yet.'));
                return;
            }
            posts.forEach(function (p) {
                var $row = $('<div>').addClass('uec-admin-row');
                var $left = $('<div>').addClass('d-flex align-items-center').css({ gap: '12px', minWidth: 0 });
                if (p.imageUrl) {
                    $left.append($('<img>').addClass('uec-admin-thumb').attr({ src: p.imageUrl, alt: p.title }));
                }
                var $info = $('<div>').addClass('uec-admin-row-info');
                $info.append(
                    $('<strong>').text(p.title),
                    $('<span>').text((p.category || 'Community') + ' · ' + (p.summary || ''))
                );
                $left.append($info);

                var $del = $('<button>')
                    .attr('type', 'button')
                    .addClass('uec-admin-btn uec-admin-btn-danger')
                    .text('Delete')
                    .on('click', function () {
                        confirmDelete({
                            title: 'Delete Blog Post?',
                            message: 'Permanently delete "' + (p.title || 'this post') + '"?',
                            confirmText: 'Delete Post',
                            onConfirm: function () {
                                window.UECAuth.apiFetch('/api/admin/blog/' + encodeURIComponent(p.id), { method: 'DELETE' })
                                    .then(function () {
                                        notify('Blog post deleted.');
                                        loadOverview();
                                    });
                            }
                        });
                    });
                $row.append($left, $del);
                $list.append($row);
            });
        }

        function resetTeamForm() {
            $('#tmEditId').val('');
            $('#uecTeamForm')[0].reset();
            $('#tmFormTitle').text('Add Core Member');
            $('#tmSubmitBtn').text('Add to Core Team');
            $('#tmCancelEditBtn').attr('hidden', 'hidden');
        }

        function startEditTeamMember(m) {
            $('#tmEditId').val(String(m.id || ''));
            $('#tmName').val(m.name || '');
            $('#tmRole').val(m.role || '');
            $('#tmIcon').val(m.icon || 'fas fa-gamepad');
            $('#tmPhotoUrl').val(m.photoUrl || '');
            $('#tmLinkUrl').val(m.linkUrl || '');
            $('#tmBio').val(m.bio || '');
            $('#tmFormTitle').text('Edit Core Member');
            $('#tmSubmitBtn').text('Save Changes');
            $('#tmCancelEditBtn').removeAttr('hidden');
            $('#tmName').trigger('focus');
        }

        $('#tmCancelEditBtn').on('click', resetTeamForm);

        function renderTeam(members) {
            var $list = $('#uecAdminTeamList').empty();
            if (!members || !members.length) {
                $list.append($('<div>').addClass('uec-admin-empty').text('No core team members added yet.'));
                return;
            }
            members.forEach(function (m) {
                var $row = $('<div>').addClass('uec-admin-row');
                var $left = $('<div>').addClass('d-flex align-items-center').css({ gap: '12px', minWidth: 0 });
                var $avatar = $('<div>').addClass('uec-admin-mini-icon');
                if (m.photoUrl && /^(https?:\/\/|img\/)/i.test(m.photoUrl)) {
                    $avatar.append($('<img>').attr({ src: m.photoUrl, alt: m.name }).css({ width: '100%', height: '100%', objectFit: 'cover', borderRadius: '50%' }));
                } else {
                    $avatar.append($('<i>').addClass(m.icon || 'fas fa-gamepad'));
                }
                $left.append($avatar);
                var $info = $('<div>').addClass('uec-admin-row-info');
                var subParts = [];
                if (m.bio || m.division) {
                    subParts.push(m.bio || m.division);
                }
                if (m.linkUrl) {
                    subParts.push(m.linkUrl);
                }
                $info.append(
                    $('<strong>').text(m.name + ' · ' + m.role),
                    $('<span>').text(subParts.join(' · '))
                );
                $left.append($info);

                var $actions = $('<div>').addClass('uec-admin-row-actions');
                if (m.linkUrl && /^https?:\/\//i.test(m.linkUrl)) {
                    $actions.append(
                        $('<a>')
                            .attr({ href: m.linkUrl, target: '_blank', rel: 'noopener noreferrer' })
                            .addClass('uec-admin-btn')
                            .text('Link')
                    );
                }
                var $editBtn = $('<button>')
                    .attr('type', 'button')
                    .addClass('uec-admin-btn')
                    .text('Edit')
                    .on('click', function () {
                        startEditTeamMember(m);
                    });
                var $del = $('<button>')
                    .attr('type', 'button')
                    .addClass('uec-admin-btn uec-admin-btn-danger')
                    .text('Remove')
                    .on('click', function () {
                        confirmDelete({
                            title: 'Remove Core Member?',
                            message: 'Remove "' + (m.name || 'this member') + '" from Core Team?',
                            confirmText: 'Remove',
                            onConfirm: function () {
                                window.UECAuth.apiFetch('/api/admin/team/' + encodeURIComponent(m.id), { method: 'DELETE' })
                                    .then(function () {
                                        if ($('#tmEditId').val() === String(m.id)) {
                                            resetTeamForm();
                                        }
                                        notify('Core member removed.');
                                        loadOverview();
                                    });
                            }
                        });
                    });
                $actions.append($editBtn, $del);
                $row.append($left, $actions);
                $list.append($row);
            });
        }

        function renderMembers(members, currentUid) {
            var $list = $('#uecAdminMembers').empty();
            var q = $.trim($('#uecMemberSearch').val()).toLowerCase();
            var filtered = (members || []).filter(function (m) {
                if (memberFilter === 'active' && m.isBanned) {
                    return false;
                }
                if (memberFilter === 'banned' && !m.isBanned) {
                    return false;
                }
                if (!q) {
                    return true;
                }
                return (m.name || '').toLowerCase().indexOf(q) !== -1 ||
                    (m.email || '').toLowerCase().indexOf(q) !== -1;
            });

            if (!filtered.length) {
                $list.append($('<div>').addClass('uec-admin-empty').text('No matching members.'));
                return;
            }
            filtered.forEach(function (member) {
                var $row = $('<div>').addClass('uec-admin-row');
                var $left = $('<div>').addClass('d-flex align-items-center').css({ gap: '10px', minWidth: 0 });
                var $avatar = $('<div>').addClass('uec-admin-avatar');
                if (member.photoURL) {
                    $avatar.append($('<img>').attr({ src: member.photoURL, alt: member.name || 'Member' }));
                } else {
                    $avatar.text($.trim(member.name || 'U').charAt(0).toUpperCase());
                }

                var $info = $('<div>').addClass('uec-admin-row-info');
                var metaText = (member.email || member.uid) + (member.lastSeenAt ? ' · ' + relativeTime(member.lastSeenAt) : '');
                $info.append(
                    $('<strong>').text(member.name || 'UEC Member'),
                    $('<span>').text(metaText)
                );
                $left.append($avatar, $info);

                var $action = $('<button>')
                    .attr('type', 'button')
                    .addClass('uec-admin-btn ' + (member.isBanned ? '' : 'uec-admin-btn-danger'))
                    .text(member.isBanned ? 'Unban' : 'Ban')
                    .prop('disabled', member.uid === currentUid)
                    .on('click', function () {
                        window.UECAuth.apiFetch('/api/admin/members/' + encodeURIComponent(member.uid) + '/ban', {
                            method: 'POST',
                            body: JSON.stringify({ banned: !member.isBanned })
                        }).then(function () {
                            notify(member.isBanned ? 'Member unbanned.' : 'Member banned.');
                            loadOverview();
                        });
                    });

                $row.append($left, $action);
                $list.append($row);
            });
        }

        function renderChatFeed($target, messages, limitCount) {
            $target.empty();
            var q = $.trim($('#uecChatSearch').val()).toLowerCase();
            var list = (messages || []).slice().reverse();
            if ($target.attr('id') === 'uecAdminMessages' && q) {
                list = list.filter(function (m) {
                    return (m.name || '').toLowerCase().indexOf(q) !== -1 ||
                        (m.text || '').toLowerCase().indexOf(q) !== -1;
                });
            }
            if (limitCount) {
                list = list.slice(0, limitCount);
            }
            if (!list.length) {
                $target.append($('<div>').addClass('uec-admin-empty').text('No chat messages yet.'));
                return;
            }
            list.forEach(function (msg) {
                var $row = $('<div>').addClass('uec-admin-row');
                var $info = $('<div>').addClass('uec-admin-row-info');
                var head = (msg.name || 'UEC Member') + (msg.createdAt ? ' · ' + relativeTime(msg.createdAt) : '');
                $info.append(
                    $('<strong>').text(head),
                    $('<span>').text(msg.text || '')
                );
                var $del = $('<button>')
                    .attr('type', 'button')
                    .addClass('uec-admin-btn uec-admin-btn-danger')
                    .text('Delete')
                    .on('click', function () {
                        confirmDelete({
                            title: 'Delete Chat Message?',
                            message: 'Delete message from "' + (msg.name || 'UEC Member') + '"?',
                            confirmText: 'Delete Message',
                            onConfirm: function () {
                                window.UECAuth.apiFetch('/api/admin/messages/' + encodeURIComponent(msg.id), {
                                    method: 'DELETE'
                                }).then(function () {
                                    notify('Message deleted.');
                                    loadOverview();
                                });
                            }
                        });
                    });
                $row.append($info, $del);
                $target.append($row);
            });
        }

        function loadOverview() {
            var user = window.UECAuth ? window.UECAuth.getUser() : null;
            if (!user || !user.isAdmin) {
                return;
            }
            $refreshIcon.addClass('fa-spin');
            window.UECAuth.apiFetch('/api/admin/overview')
                .then(function (r) {
                    if (!r.ok) {
                        throw new Error('Failed to load overview');
                    }
                    return r.json();
                })
                .then(function (data) {
                    cachedOverview = data;
                    var stats = data.stats || {};
                    animateCounter($('#uecStatMembers'), stats.membersCount || 0);
                    animateCounter($('#uecStatMessages'), stats.messagesCount || 0);
                    animateCounter($('#uecStatTournaments'), stats.tournamentsCount || 0);
                    animateCounter($('#uecStatBlog'), stats.blogCount || 0);
                    animateCounter($('#uecStatTeam'), stats.teamCount || 0);
                    animateCounter($('#uecStatBanned'), stats.bannedCount || 0);

                    $('#uecNavCountTournaments').text(stats.tournamentsCount || 0);
                    $('#uecNavCountRegistrations').text(stats.registrationsCount || 0);
                    $('#uecNavCountBlog').text(stats.blogCount || 0);
                    $('#uecNavCountTeam').text(stats.teamCount || 0);
                    $('#uecNavCountChat').text(stats.messagesCount || 0);

                    $('#uecLastSynced').text('Synced ' + new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));

                    populateSettingsForm(data.settings);
                    renderTournaments(data.tournaments);
                    syncRegistrationTournamentOptions(data.tournaments);
                    syncOverlayTournamentOptions(data.tournaments);
                    renderRegistrations();
                    renderPaymentsLedger();
                    renderCommsCenter();
                    renderBlogPosts(data.blog);
                    renderTeam(data.team);
                    renderMembers(data.members, user.uid);
                    renderChatFeed($('#uecAdminMessages'), data.messages, 0);
                    renderChatFeed($('#uecOverviewRecentChat'), data.messages, 6);
                    renderNewsletterSubscribers(data.newsletter);
                })
                .catch(function () {
                    notify('Unable to load admin data.');
                })
                .finally(function () {
                    $refreshIcon.removeClass('fa-spin');
                });
        }

        function connectAdminWebSocket() {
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
                    if (!payload || !cachedOverview) {
                        return;
                    }
                    if (payload.type === 'message' && payload.message) {
                        cachedOverview.messages = (cachedOverview.messages || []).concat([payload.message]);
                        var nextCount = (cachedOverview.stats.messagesCount || 0) + 1;
                        cachedOverview.stats.messagesCount = nextCount;
                        animateCounter($('#uecStatMessages'), nextCount);
                        $('#uecNavCountChat').text(nextCount);
                        renderChatFeed($('#uecAdminMessages'), cachedOverview.messages, 0);
                        renderChatFeed($('#uecOverviewRecentChat'), cachedOverview.messages, 6);
                    } else if (payload.type === 'delete' && payload.id) {
                        cachedOverview.messages = (cachedOverview.messages || []).filter(function (m) {
                            return String(m.id) !== String(payload.id);
                        });
                        renderChatFeed($('#uecAdminMessages'), cachedOverview.messages, 0);
                        renderChatFeed($('#uecOverviewRecentChat'), cachedOverview.messages, 6);
                    } else if (payload.type === 'clear') {
                        cachedOverview.messages = [];
                        animateCounter($('#uecStatMessages'), 0);
                        $('#uecNavCountChat').text(0);
                        renderChatFeed($('#uecAdminMessages'), [], 0);
                        renderChatFeed($('#uecOverviewRecentChat'), [], 6);
                    }
                } catch (err) {
                    // Ignore malformed frame
                }
            };
            socket.onclose = function () {
                clearTimeout(reconnectTimer);
                reconnectTimer = setTimeout(connectAdminWebSocket, 4000);
            };
        }

        $('#uecMemberFilterPills').on('click', '.uec-pill-btn', function () {
            $('#uecMemberFilterPills .uec-pill-btn').removeClass('is-active');
            $(this).addClass('is-active');
            memberFilter = $(this).data('filter') || 'all';
            var user = window.UECAuth ? window.UECAuth.getUser() : null;
            if (cachedOverview && user) {
                renderMembers(cachedOverview.members, user.uid);
            }
        });

        $('#uecMemberSearch').on('input', function () {
            var user = window.UECAuth ? window.UECAuth.getUser() : null;
            if (cachedOverview && user) {
                renderMembers(cachedOverview.members, user.uid);
            }
        });

        $('#uecChatSearch').on('input', function () {
            if (cachedOverview) {
                renderChatFeed($('#uecAdminMessages'), cachedOverview.messages, 0);
            }
        });

        $('#uecSiteSettingsForm').on('submit', function (e) {
            e.preventDefault();
            var $saveBtn = $('#uecSaveSiteBtn');
            $saveBtn.prop('disabled', true).text('Saving...');
            var payload = $.extend({
                announcement: $.trim($('#cfgAnnouncement').val()),
                chatEnabled: $('#cfgChatEnabled').is(':checked'),
                heroTagline: $.trim($('#cfgHeroTagline').val()),
                heroTitle: $.trim($('#cfgHeroTitle').val()),
                heroSubtitle: $.trim($('#cfgHeroSubtitle').val()),
                heroDescription: $.trim($('#cfgHeroDescription').val()),
                aboutTitle: $.trim($('#cfgAboutTitle').val()),
                aboutDescription: $.trim($('#cfgAboutDescription').val()),
                tournamentsTitle: $.trim($('#cfgTournamentsTitle').val()),
                tournamentsSubtitle: $.trim($('#cfgTournamentsSubtitle').val()),
                tournamentsStatus: $.trim($('#cfgTournamentsStatus').val()),
                contactEmail: $.trim($('#cfgContactEmail').val()),
                legalEntityName: $.trim($('#cfgLegalEntityName').val()),
                supportPhone: $.trim($('#cfgSupportPhone').val()),
                businessAddress: $.trim($('#cfgBusinessAddress').val()),
                discordUrl: $.trim($('#cfgDiscordUrl').val()),
                instagramUrl: $.trim($('#cfgInstagramUrl').val()),
                youtubeUrl: $.trim($('#cfgYoutubeUrl').val()),
                discordServerId: $.trim($('#cfgDiscordServerId').val()),
                socialLinks: socialLinksState.map(function (s, i) {
                    return {
                        id: String(s.id || ('soc-' + i)),
                        platform: String(s.platform || 'discord'),
                        label: $.trim(s.label || ''),
                        description: $.trim(s.description || ''),
                        url: $.trim(s.url || '#') || '#',
                        enabled: s.enabled !== false
                    };
                }),
                videoHighlights: videoHighlightsState.map(function (v, i) {
                    return {
                        id: String(v.id || ('vid-' + i)),
                        title: $.trim(v.title || 'UEC Highlight'),
                        url: $.trim(v.url || ''),
                        enabled: v.enabled !== false
                    };
                })
            }, getPopupSettingsPayload());
            window.UECAuth.apiFetch('/api/admin/settings', {
                method: 'PUT',
                body: JSON.stringify(payload)
            }).then(function (r) {
                if (!r.ok) {
                    throw new Error('Failed');
                }
                notify('Public site settings saved.');
                loadOverview();
            }).catch(function () {
                notify('Could not save settings.');
            }).finally(function () {
                $saveBtn.prop('disabled', false).html('<i class="fas fa-save mr-1"></i>Save All Changes');
            });
        });

        $('#uecQuickChatSwitch').on('change', function () {
            var nextEnabled = $(this).is(':checked');
            window.UECAuth.apiFetch('/api/admin/settings', {
                method: 'PUT',
                body: JSON.stringify({ chatEnabled: nextEnabled })
            }).then(function () {
                $('#cfgChatEnabled').prop('checked', nextEnabled);
                $('#uecOverviewChatState').text(nextEnabled ? 'Active for signed-in members' : 'Paused by admins');
                notify(nextEnabled ? 'Global chat resumed.' : 'Global chat paused.');
            });
        });

        $('#uecQuickAnnouncementForm').on('submit', function (e) {
            e.preventDefault();
            var text = $.trim($('#uecQuickAnnouncementInput').val());
            window.UECAuth.apiFetch('/api/admin/settings', {
                method: 'PUT',
                body: JSON.stringify({ announcement: text })
            }).then(function () {
                $('#cfgAnnouncement').val(text);
                $('#popupBannerInput').val(text);
                notify(text ? 'Site announcement updated.' : 'Announcement cleared.');
            });
        });

        function saveBannerBarText(text) {
            return window.UECAuth.apiFetch('/api/admin/settings', {
                method: 'PUT',
                body: JSON.stringify({ announcement: text })
            }).then(function () {
                $('#cfgAnnouncement').val(text);
                $('#uecQuickAnnouncementInput').val(text);
                $('#popupBannerInput').val(text);
                notify(text ? 'Site announcement updated.' : 'Announcement cleared.');
            });
        }

        $('#popupQuickBannerForm').on('submit', function (e) {
            e.preventDefault();
            saveBannerBarText($.trim($('#popupBannerInput').val()));
        });
        $('#popupClearBannerBtn').on('click', function () {
            saveBannerBarText('');
        });

        $('#uecPaymentsFilter').on('change', renderPaymentsLedger);
        $('#uecPaymentsSearch').on('input', renderPaymentsLedger);
        $('#uecCommsTournamentSelect').on('change', updateCommsMailSummary);
        $('#uecCommsSendApprovalBtn').on('click', function () {
            var $btn = $(this);
            var origHtml = $btn.html();
            var tournamentId = $('#uecCommsTournamentSelect').val() || '';
            var resend = $('#uecCommsResendCheck').is(':checked');
            $btn.prop('disabled', true).html('<i class="fas fa-spinner fa-spin mr-1"></i>Sending...');
            window.UECAuth.apiFetch('/api/admin/registrations/send-mails', {
                method: 'POST',
                body: JSON.stringify({ tournamentId: tournamentId, resend: resend })
            })
                .then(function (r) {
                    return r.json().then(function (body) {
                        if (!r.ok) {
                            throw new Error((body && body.detail) || 'Failed to send approval emails.');
                        }
                        return body;
                    });
                })
                .then(function (res) {
                    var sent = Number(res.sent || 0);
                    var skipped = Number(res.skippedAlreadySent || 0);
                    var failed = Number(res.failed || 0);
                    if (failed > 0) {
                        notify('Sent ' + sent + ' email(s); ' + failed + ' failed: ' + (res.lastError || 'Check mail config'));
                    } else if (sent > 0) {
                        notify('Sent ' + sent + ' approval email' + (sent === 1 ? '' : 's') + '.');
                    } else if (skipped > 0) {
                        notify('All ' + skipped + ' approved squad(s) were already emailed. Check "Include squads already emailed earlier" to re-send.');
                    } else {
                        notify('No eligible approved squads with emails found.');
                    }
                })
                .catch(function (err) {
                    notify((err && err.message) || 'Failed to send approval emails.');
                })
                .finally(function () {
                    $btn.html(origHtml);
                    updateCommsMailSummary();
                });
        });

        $('#uecNewsletterSearch').on('input', function () {
            renderNewsletterSubscribers();
        });
        $('#cfgNewsletterAutoAlert').on('change', function () {
            var on = $(this).is(':checked');
            $('#cfgNewsletterAutoBadge').toggleClass('is-on', on).toggleClass('is-off', !on).text(on ? 'AUTO' : 'OFF');
            window.UECAuth.apiFetch('/api/admin/settings', {
                method: 'PUT',
                body: JSON.stringify({ newsletterAutoAlert: on })
            }).then(function (r) {
                if (!r.ok) {
                    throw new Error('Failed');
                }
                notify(on ? 'Auto-alerts enabled for new tournaments & blog posts.' : 'Auto-alerts paused.');
            }).catch(function () {
                notify('Could not update auto-alert setting.');
            });
        });
        $('#uecNewsletterBroadcastForm').on('submit', function (e) {
            e.preventDefault();
            var subj = $.trim($('#nlAlertSubject').val());
            var msg = $.trim($('#nlAlertMessage').val());
            if (!subj || !msg) {
                notify('Enter both subject and message.');
                return;
            }
            var $btn = $('#nlSendAlertBtn');
            var orig = $btn.html();
            $btn.prop('disabled', true).html('<i class="fas fa-spinner fa-spin mr-1"></i>Sending...');
            window.UECAuth.apiFetch('/api/admin/newsletter/send-alert', {
                method: 'POST',
                body: JSON.stringify({ subject: subj, message: msg })
            }).then(function (r) {
                return r.json().then(function (body) {
                    if (!r.ok) {
                        throw new Error((body && body.detail) || 'Failed to send alert emails.');
                    }
                    return body;
                });
            }).then(function (res) {
                var sent = Number(res.sent || 0);
                var failed = Number(res.failed || 0);
                if (failed > 0) {
                    notify('Alert sent to ' + sent + ' subscriber(s); ' + failed + ' failed: ' + (res.lastError || 'Check mail config'));
                } else if (sent > 0) {
                    notify('Alert emailed to ' + sent + ' subscriber(s).');
                    $('#uecNewsletterBroadcastForm')[0].reset();
                } else {
                    notify('No active subscribers to email.');
                }
            }).catch(function (err) {
                notify((err && err.message) || 'Could not send subscriber alert.');
            }).finally(function () {
                $btn.prop('disabled', false).html(orig);
            });
        });
        $('#uecExportNewsletterBtn').on('click', function () {
            if (!newsletterState.length) {
                notify('No subscribers to export.');
                return;
            }
            var lines = ['Email,Source,Subscribed At'];
            newsletterState.forEach(function (sub) {
                var email = String(sub.email || '').replace(/"/g, '""');
                var src = String(sub.source || 'site').replace(/"/g, '""');
                var ts = sub.createdAt ? new Date(Number(sub.createdAt)).toISOString() : '';
                lines.push('"' + email + '","' + src + '","' + ts + '"');
            });
            var blob = new Blob([lines.join('\r\n')], { type: 'text/csv;charset=utf-8;' });
            var url = URL.createObjectURL(blob);
            var a = document.createElement('a');
            a.href = url;
            a.download = 'uec-newsletter-subscribers.csv';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
            notify('Exported ' + newsletterState.length + ' subscribers to CSV.');
        });

        $('#uecRegFilterTournament, #uecRegFilterStatus').on('change', renderRegistrations);
        $('#uecRegSearch').on('input', renderRegistrations);

        $('#uecSendApprovalMailsBtn').on('click', function () {
            var $btn = $(this);
            var origHtml = $btn.html();
            var tournamentId = $('#uecRegFilterTournament').val() || '';
            var resend = $('#uecResendMailsCheck').is(':checked');
            $btn.prop('disabled', true).html('<i class="fas fa-spinner fa-spin mr-1"></i>Sending...');
            window.UECAuth.apiFetch('/api/admin/registrations/send-mails', {
                method: 'POST',
                body: JSON.stringify({ tournamentId: tournamentId, resend: resend })
            })
                .then(function (r) {
                    return r.json().then(function (body) {
                        if (!r.ok) {
                            throw new Error((body && body.detail) || 'Failed to send approval emails.');
                        }
                        return body;
                    });
                })
                .then(function (res) {
                    var sent = Number(res.sent || 0);
                    var skipped = Number(res.skippedAlreadySent || 0);
                    var failed = Number(res.failed || 0);
                    if (failed > 0) {
                        notify('Sent ' + sent + ' email(s); ' + failed + ' failed: ' + (res.lastError || 'Check mail config'));
                    } else if (sent > 0) {
                        notify('Sent ' + sent + ' approval email' + (sent === 1 ? '' : 's') + '.');
                    } else if (skipped > 0) {
                        notify('All ' + skipped + ' approved squad(s) were already emailed. Check "Include already sent" to re-send.');
                    } else {
                        notify('No eligible approved squads with emails found.');
                    }
                })
                .catch(function (err) {
                    notify((err && err.message) || 'Failed to send approval emails.');
                })
                .finally(function () {
                    $btn.html(origHtml);
                    renderRegistrations();
                });
        });

        $('#uecToggleSheetSetupBtn').on('click', function () {
            var $drawer = $('#uecSheetSetupDrawer');
            $drawer.prop('hidden', !$drawer.prop('hidden'));
        });

        $('.uec-sheet-view-btn').on('click', function () {
            var mode = $(this).attr('data-reg-view') || 'sheet';
            $('.uec-sheet-view-btn').removeClass('is-active');
            $(this).addClass('is-active');
            if (mode === 'cards') {
                $('#uecAdminSheetWrap').prop('hidden', true);
                $('#uecAdminRegistrationsList').prop('hidden', false);
            } else {
                $('#uecAdminSheetWrap').prop('hidden', false);
                $('#uecAdminRegistrationsList').prop('hidden', true);
            }
        });

        function syncLinkedSheetsNow(tournamentId, $triggerBtn, idleHtml) {
            var $btn = $triggerBtn ? $triggerBtn.prop('disabled', true).text('Sync...') : null;
            return window.UECAuth.apiFetch('/api/admin/sheets/sync', {
                method: 'POST',
                body: JSON.stringify({ tournamentId: tournamentId || '' })
            })
                .then(function (r) {
                    return r.json().then(function (body) {
                        if (!r.ok) {
                            throw new Error((body && body.detail) || 'Google Sheet sync failed.');
                        }
                        return body;
                    });
                })
                .then(function (res) {
                    var okCount = Number(res.syncedCount || 0);
                    var failCount = Number(res.failedCount || 0);
                    var firstErr = '';
                    (res.results || []).some(function (item) {
                        if (item && item.lastError) {
                            firstErr = item.lastError;
                            return true;
                        }
                        return false;
                    });
                    if (failCount === 0 && okCount > 0) {
                        notify('Google Sheet synced (' + okCount + ' tournament tab' + (okCount === 1 ? '' : 's') + ').');
                    } else if (okCount > 0) {
                        notify('Synced ' + okCount + ' tab(s); ' + failCount + ' failed: ' + firstErr);
                    } else {
                        notify(firstErr || 'Google Sheet sync did not complete.');
                    }
                    loadOverview();
                    return res;
                })
                .catch(function (err) {
                    notify((err && err.message) || 'Google Sheet sync failed.');
                    loadOverview();
                })
                .finally(function () {
                    if ($btn) {
                        $btn.prop('disabled', false).html(idleHtml || '<i class="fas fa-sync-alt"></i>');
                    }
                });
        }

        $('#cfgGoogleSheetAutoSync').on('change', function () {
            var on = $(this).is(':checked');
            $('#cfgSheetAutoBadge').toggleClass('is-on', on).toggleClass('is-off', !on).text(on ? 'AUTO' : 'MANUAL');
        });

        $('#uecCopySheetEmailBtn').on('click', function () {
            var email = $.trim($('#uecSheetServiceEmail').text());
            if (!email || email.indexOf('@') === -1) {
                notify('No service account email available.');
                return;
            }
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(email).then(function () {
                    notify('Service account email copied.');
                }).catch(function () {
                    notify('Copy email: ' + email);
                });
            } else {
                notify('Share with: ' + email);
            }
        });

        $('#cfgSaveSheetBtn').on('click', function () {
            var sheetUrl = $.trim($('#cfgGoogleSheetUrl').val());
            var webhookUrl = $.trim($('#cfgGoogleSheetWebhookUrl').val());
            var autoSync = $('#cfgGoogleSheetAutoSync').is(':checked');
            var $btn = $(this).prop('disabled', true).text('Saving...');
            window.UECAuth.apiFetch('/api/admin/settings', {
                method: 'PUT',
                body: JSON.stringify({
                    googleSheetUrl: sheetUrl,
                    googleSheetWebhookUrl: webhookUrl,
                    googleSheetAutoSync: autoSync
                })
            })
                .then(function (r) {
                    return r.json().then(function (body) {
                        if (!r.ok) {
                            throw new Error((body && body.detail) || 'Could not save Google Sheet settings.');
                        }
                        return body;
                    });
                })
                .then(function () {
                    if (sheetUrl || webhookUrl) {
                        return syncLinkedSheetsNow('', $btn, 'Link');
                    }
                    notify('Google Sheet link cleared.');
                    loadOverview();
                })
                .catch(function (err) {
                    notify((err && err.message) || 'Could not save Google Sheet settings.');
                })
                .finally(function () {
                    $btn.prop('disabled', false).text('Link');
                });
        });

        $('#uecSyncSheetNowBtn').on('click', function () {
            var tFilter = $('#uecRegFilterTournament').val() || '';
            syncLinkedSheetsNow(tFilter, $(this), '<i class="fas fa-sync-alt"></i>');
        });

        $('#uecExportExcelBtn').on('click', function () {
            var tFilter = $('#uecRegFilterTournament').val() || '';
            var qs = tFilter ? ('?tournamentId=' + encodeURIComponent(tFilter)) : '';
            var $btn = $(this).prop('disabled', true).text('...');
            window.UECAuth.apiFetch('/api/admin/registrations/export.xlsx' + qs)
                .then(function (r) {
                    if (!r.ok) {
                        throw new Error('Could not export Excel workbook.');
                    }
                    return r.blob();
                })
                .then(function (blob) {
                    var url = URL.createObjectURL(blob);
                    var a = document.createElement('a');
                    a.href = url;
                    a.download = tFilter ? ('uec-approved-tournament-' + tFilter + '.xlsx') : 'uec-approved-players.xlsx';
                    document.body.appendChild(a);
                    a.click();
                    document.body.removeChild(a);
                    URL.revokeObjectURL(url);
                    notify('Approved players Excel (.xlsx) downloaded.');
                })
                .catch(function (err) {
                    notify((err && err.message) || 'Excel export failed.');
                })
                .finally(function () {
                    $btn.prop('disabled', false).html('<i class="fas fa-file-excel mr-1"></i>.xlsx');
                });
        });

        $('#uecExportRegistrationsBtn').on('click', function () {
            var rows = getFilteredRegistrations();
            if (!rows.length) {
                notify('No registrations to export.');
                return;
            }
            function csvCell(val) {
                return '"' + String(val || '').replace(/"/g, '""') + '"';
            }
            var lines = [
                ['Tournament', 'Game', 'Team Name', 'Captain IGN', 'In-Game UID', 'WhatsApp', 'Payment Status', 'Payment Ref', 'Squad Roster', 'Account Email', 'Status'].map(csvCell).join(',')
            ];
            rows.forEach(function (r) {
                lines.push([
                    r.tournamentTitle,
                    r.game,
                    r.teamName,
                    r.captainIgn,
                    r.inGameId,
                    r.contact,
                    r.paymentStatus || 'Pending',
                    r.paymentRef,
                    r.squadPlayers,
                    r.userEmail,
                    r.status
                ].map(csvCell).join(','));
            });
            var blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
            var url = URL.createObjectURL(blob);
            var a = document.createElement('a');
            a.href = url;
            a.download = 'uec-registrations.csv';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
        });

        $('#uecTournamentForm').on('submit', function (e) {
            e.preventDefault();
            var payload = {
                title: $.trim($('#tTitle').val()),
                game: $('#tGame').val(),
                status: $('#tStatus').val(),
                schedule: $.trim($('#tSchedule').val()),
                entryFee: $.trim($('#tEntryFee').val()),
                prize: $.trim($('#tPrize').val()),
                maxSlots: Math.max(0, parseInt($('#tMaxSlots').val(), 10) || 0),
                qrCodeUrl: $.trim($('#tQrCodeUrl').val()),
                registerUrl: $.trim($('#tRegisterUrl').val())
            };
            window.UECAuth.apiFetch('/api/admin/tournaments', {
                method: 'POST',
                body: JSON.stringify(payload)
            }).then(function (r) {
                return r.json().then(function (body) {
                    if (!r.ok) {
                        throw new Error('Failed');
                    }
                    return body;
                });
            }).then(function (res) {
                $('#uecTournamentForm')[0].reset();
                var nl = res && res.newsletterAlert;
                if (nl && Number(nl.sent || 0) > 0) {
                    notify('Tournament added & emailed ' + nl.sent + ' subscriber(s).');
                } else {
                    notify('Tournament added.');
                }
                loadOverview();
            }).catch(function () {
                notify('Could not add tournament.');
            });
        });

        function submitRoomCredentials(releaseNow) {
            if (!activeRoomTournamentId) {
                return;
            }
            var roomId = $.trim($('#uecRoomIdInput').val());
            var roomPassword = $.trim($('#uecRoomPassInput').val());
            if (!roomId || !roomPassword) {
                notify('Enter both Room ID and Password.');
                return;
            }
            var relRaw = $.trim($('#uecRoomReleaseInput').val());
            var releaseAt = 0;
            if (!releaseNow && relRaw) {
                var parsed = new Date(relRaw).getTime();
                if (!isNaN(parsed)) {
                    releaseAt = parsed;
                }
            }
            $('#uecRoomSaveBtn, #uecRoomReleaseNowBtn, #uecRoomSendMailsBtn').prop('disabled', true);
            window.UECAuth.apiFetch('/api/admin/tournaments/' + encodeURIComponent(activeRoomTournamentId) + '/room', {
                method: 'PUT',
                body: JSON.stringify({
                    roomId: roomId,
                    roomPassword: roomPassword,
                    releaseAt: releaseAt,
                    releaseNow: Boolean(releaseNow)
                })
            }).then(function (r) {
                return r.json().then(function (body) {
                    if (!r.ok) {
                        throw new Error((body && body.detail) || 'Failed to save room credentials.');
                    }
                    return body;
                });
            }).then(function (data) {
                var d = (data && data.dispatch) || {};
                var note = 'Room credentials saved cleanly.';
                if (releaseNow || (releaseAt > 0 && releaseAt <= Date.now())) {
                    var channels = [];
                    if (Number(d.sent || 0) > 0) {
                        channels.push('WhatsApp: ' + d.sent);
                    }
                    if (Number(d.mailSent || 0) > 0) {
                        channels.push('Email: ' + d.mailSent);
                    }
                    if (channels.length) {
                        note = 'Room released & sent (' + channels.join(', ') + ' squad(s)).';
                    } else if (d.unconfigured && d.mailUnconfigured) {
                        note = 'Room released to player dashboards (WhatsApp & Email unconfigured).';
                    } else {
                        note = 'Room released to eligible dashboards.';
                    }
                } else {
                    note = 'Room credentials encrypted & scheduled for release.';
                }
                closeRoomModal();
                notify(note);
                loadOverview();
            }).catch(function (err) {
                notify((err && err.message) || 'Could not save room credentials.');
            }).finally(function () {
                $('#uecRoomSaveBtn, #uecRoomReleaseNowBtn, #uecRoomSendMailsBtn').prop('disabled', false);
            });
        }

        $('#uecRoomSendMailsBtn').on('click', function () {
            if (!activeRoomTournamentId) {
                return;
            }
            var $btn = $(this);
            var origHtml = $btn.html();
            $btn.prop('disabled', true).html('<i class="fas fa-spinner fa-spin mr-1"></i>Sending...');
            window.UECAuth.apiFetch('/api/admin/tournaments/' + encodeURIComponent(activeRoomTournamentId) + '/room/send-mails', {
                method: 'POST',
                body: JSON.stringify({ resend: false })
            }).then(function (r) {
                return r.json().then(function (body) {
                    if (!r.ok) {
                        throw new Error((body && body.detail) || 'Failed to send room emails.');
                    }
                    return body;
                });
            }).then(function (res) {
                var sent = Number(res.sent || 0);
                var skipped = Number(res.skippedAlreadySent || 0);
                var failed = Number(res.failed || 0);
                if (failed > 0) {
                    notify('Room mails: ' + sent + ' sent, ' + failed + ' failed (' + (res.lastError || 'check config') + ').');
                } else if (sent > 0) {
                    notify('Room ID & Password emailed to ' + sent + ' approved squad(s).');
                } else if (skipped > 0) {
                    notify('All ' + skipped + ' squad(s) already received this Room ID & Password.');
                } else {
                    notify('No approved squads with email addresses found.');
                }
            }).catch(function (err) {
                notify((err && err.message) || 'Could not send room emails.');
            }).finally(function () {
                $btn.prop('disabled', false).html(origHtml);
            });
        });

        $('#uecRoomModalClose').on('click', closeRoomModal);
        $('#uecRoomModalBackdrop').on('click', function (e) {
            if (e.target === this) {
                closeRoomModal();
            }
        });
        $('#uecRoomForm').on('submit', function (e) {
            e.preventDefault();
            submitRoomCredentials(false);
        });
        $('#uecRoomReleaseNowBtn').on('click', function () {
            submitRoomCredentials(true);
        });

        $('#uecBlogForm').on('submit', function (e) {
            e.preventDefault();
            var payload = {
                title: $.trim($('#bTitle').val()),
                category: $('#bCategory').val(),
                imageUrl: $('#bImageUrl').val(),
                summary: $.trim($('#bSummary').val())
            };
            window.UECAuth.apiFetch('/api/admin/blog', {
                method: 'POST',
                body: JSON.stringify(payload)
            }).then(function (r) {
                return r.json().then(function (body) {
                    if (!r.ok) {
                        throw new Error('Failed');
                    }
                    return body;
                });
            }).then(function (res) {
                $('#uecBlogForm')[0].reset();
                $('#bSummaryCount').text('0 / 500');
                var nl = res && res.newsletterAlert;
                if (nl && Number(nl.sent || 0) > 0) {
                    notify('Blog post published & emailed ' + nl.sent + ' subscriber(s).');
                } else {
                    notify('Blog post published.');
                }
                loadOverview();
            }).catch(function () {
                notify('Could not publish post.');
            });
        });

        $('#uecTeamForm').on('submit', function (e) {
            e.preventDefault();
            var editId = $.trim($('#tmEditId').val());
            var payload = {
                name: $.trim($('#tmName').val()),
                role: $.trim($('#tmRole').val()),
                icon: $('#tmIcon').val(),
                photoUrl: $.trim($('#tmPhotoUrl').val()),
                linkUrl: $.trim($('#tmLinkUrl').val()),
                bio: $.trim($('#tmBio').val())
            };
            var url = editId ? ('/api/admin/team/' + encodeURIComponent(editId)) : '/api/admin/team';
            var method = editId ? 'PATCH' : 'POST';
            window.UECAuth.apiFetch(url, {
                method: method,
                body: JSON.stringify(payload)
            }).then(function (r) {
                if (!r.ok) {
                    throw new Error('Failed');
                }
                resetTeamForm();
                notify(editId ? 'Core team member updated.' : 'Core team member added.');
                loadOverview();
            }).catch(function () {
                notify(editId ? 'Could not update core team member.' : 'Could not add core team member.');
            });
        });

        $('#uecAdminClearChat').on('click', function () {
            confirmDelete({
                title: 'Clear All Chat Messages?',
                message: 'Permanently delete ALL messages in #global-chat? This cannot be undone.',
                confirmText: 'Clear All',
                onConfirm: function () {
                    window.UECAuth.apiFetch('/api/admin/messages', { method: 'DELETE' })
                        .then(function () {
                            notify('All chat messages cleared.');
                            loadOverview();
                        });
                }
            });
        });

        // --- OBS Stream Overlay Controller ---
        var OVERLAY_SCENE_DEFS = [
            { key: 'starting', label: 'Starting Soon' },
            { key: 'standings', label: 'Standings Board' },
            { key: 'hud', label: 'Live Match HUD' },
            { key: 'paused', label: 'Stream Paused' },
            { key: 'brb', label: 'Be Right Back' },
            { key: 'winner', label: '#1 Winner' },
            { key: 'ended', label: 'Outro / Ended' }
        ];
        var activeOverlayKey = 'default';
        var currentOverlayRows = [];
        var overlayVisible = false;
        var overlaySceneToggles = {
            starting: true,
            standings: true,
            hud: true,
            paused: true,
            brb: true,
            winner: true,
            ended: true
        };
        var overlayCustomLinks = [];
        var activeLowerThirdState = { title: '', text: '', expiresAt: 0 };

        function copyTextToClipboard(text, message) {
            if (navigator.clipboard && text) {
                navigator.clipboard.writeText(text).then(function () {
                    notify(message || 'Copied to clipboard.');
                }).catch(function () {});
            }
        }

        function getOverlayUrl(key, opts) {
            var loc = window.location;
            var usesHtmlExt = /\.html$/i.test(loc.pathname || '') || loc.protocol === 'file:';
            var target = usesHtmlExt ? '/overlay.html' : '/overlay';
            var cleanHref = String(loc.href || '').split('?')[0].split('#')[0];
            var base = cleanHref.replace(/\/admin(?:\.html)?(?:\/)?$/i, target);
            if (base === cleanHref) {
                base = (loc.origin || '') + target;
            }
            var url = base + '?t=' + encodeURIComponent(key || 'default');
            if (opts && opts.scene) {
                url += '&scene=' + encodeURIComponent(opts.scene);
            }
            if (opts && opts.link) {
                url += '&link=' + encodeURIComponent(opts.link);
            }
            return url;
        }

        function updateMasterToggleUi(isOn) {
            overlayVisible = Boolean(isOn);
            $('#ovMasterToggle').prop('checked', overlayVisible);
            $('#ovMasterStateBadge')
                .toggleClass('is-on', overlayVisible)
                .toggleClass('is-off', !overlayVisible)
                .text(overlayVisible ? 'ON' : 'OFF');
        }

        function setPreviewTarget(url) {
            var $frame = $('#ovPreviewFrame');
            if ($frame.length && $frame.attr('src') !== url) {
                $frame.attr({ src: url, 'data-key': String(activeOverlayKey) });
            }
        }

        function updateOverlayLinkUi(key) {
            var url = getOverlayUrl(key);
            $('#ovObsUrl').val(url);
            $('#ovOpenLink').attr('href', url);
            var $frame = $('#ovPreviewFrame');
            if ($frame.length && $frame.attr('data-key') !== String(key)) {
                setPreviewTarget(url);
            }
            renderMultiLinksList();
        }

        function createLinkSwitch(isChecked, onToggle) {
            var $label = $('<label>').addClass('uec-ov-switch').attr('title', 'ON / OFF');
            var $inp = $('<input>').attr('type', 'checkbox').prop('checked', Boolean(isChecked)).on('change', function () {
                onToggle($(this).is(':checked'));
            });
            return $label.append($inp, $('<span>').addClass('uec-ov-switch-track'));
        }

        function createLinkActionButtons(url, labelText, onRemove) {
            var $actions = $('<div>').addClass('uec-ov-link-actions');
            $actions.append(
                $('<button>').attr({ type: 'button', title: 'Copy OBS link' }).addClass('uec-admin-btn').text('Copy').on('click', function () {
                    copyTextToClipboard(url, labelText + ' link copied.');
                }),
                $('<a>').attr({ href: url, target: '_blank', rel: 'noopener noreferrer', title: 'Open link' }).addClass('uec-admin-btn').html('<i class="fas fa-external-link-alt"></i>')
            );
            if (typeof onRemove === 'function') {
                $actions.append(
                    $('<button>').attr({ type: 'button', title: 'Remove link' })
                        .addClass('uec-admin-btn uec-admin-btn-danger')
                        .html('&times;')
                        .on('click', onRemove)
                );
            }
            return $actions;
        }

        function renderMultiLinksList() {
            var $wrap = $('#ovMultiLinksList');
            if (!$wrap.length) {
                return;
            }
            $wrap.empty();

            OVERLAY_SCENE_DEFS.forEach(function (sDef) {
                var isOn = overlaySceneToggles[sDef.key] !== false;
                var url = getOverlayUrl(activeOverlayKey, { scene: sDef.key });
                var $row = $('<div>').addClass('uec-ov-link-row' + (isOn ? '' : ' is-off'));
                $row.append(
                    createLinkSwitch(isOn, function (checked) {
                        overlaySceneToggles[sDef.key] = checked;
                        saveOverlayToObs();
                    }),
                    $('<span>').addClass('uec-ov-link-name').text(sDef.label),
                    createLinkActionButtons(url, sDef.label)
                );
                $wrap.append($row);
            });

            overlayCustomLinks.forEach(function (linkItem, idx) {
                var isOn = linkItem.enabled !== false;
                var url = getOverlayUrl(activeOverlayKey, { link: linkItem.id });
                var $row = $('<div>').addClass('uec-ov-link-row is-custom' + (isOn ? '' : ' is-off'));

                var $nameInp = $('<input>')
                    .attr({ type: 'text', maxlength: 48, placeholder: 'Link name' })
                    .addClass('uec-admin-input uec-ov-link-label-inp')
                    .val(linkItem.label || 'Custom Link')
                    .on('change', function () {
                        linkItem.label = $.trim($(this).val()) || 'Custom Link';
                        saveOverlayToObs();
                    });

                var $sceneSel = $('<select>').addClass('uec-admin-input uec-ov-link-scene-sel')
                    .append($('<option>').val('auto').text('Auto Sync'));
                OVERLAY_SCENE_DEFS.forEach(function (sDef) {
                    $sceneSel.append($('<option>').val(sDef.key).text(sDef.label));
                });
                $sceneSel.val(linkItem.scene || 'auto').on('change', function () {
                    linkItem.scene = $(this).val() || 'auto';
                    saveOverlayToObs();
                });

                $row.append(
                    createLinkSwitch(isOn, function (checked) {
                        linkItem.enabled = checked;
                        saveOverlayToObs();
                    }),
                    $nameInp,
                    $sceneSel,
                    createLinkActionButtons(url, linkItem.label || 'Custom Link', function () {
                        confirmDelete({
                            title: 'Remove Custom Overlay Link?',
                            message: 'Remove custom OBS link "' + (linkItem.label || 'Custom Link') + '"?',
                            confirmText: 'Remove',
                            onConfirm: function () {
                                overlayCustomLinks.splice(idx, 1);
                                saveOverlayToObs();
                            }
                        });
                    })
                );
                $wrap.append($row);
            });
        }

        function syncOverlayTournamentOptions(tournaments) {
            var $sel = $('#ovTournamentSelect');
            var $bcSel = $('#bcOverlayKey');
            if (!$sel.length) {
                return;
            }
            var prev = $sel.val() || activeOverlayKey || 'default';
            var bcPrev = ($bcSel.length && $bcSel.val()) || (cachedOverview && cachedOverview.settings && cachedOverview.settings.broadcastOverlayKey) || 'default';
            $sel.empty().append($('<option>').val('default').text('Default Overlay'));
            if ($bcSel.length) {
                $bcSel.empty().append($('<option>').val('default').text('Default Overlay'));
            }
            (tournaments || []).forEach(function (t) {
                var lbl = (t.title || 'Tournament') + ' (' + (t.game || 'UEC') + ')';
                $sel.append($('<option>').val(String(t.id)).text(lbl));
                if ($bcSel.length) {
                    $bcSel.append($('<option>').val(String(t.id)).text(lbl));
                }
            });
            if ($sel.find('option[value="' + prev.replace(/"/g, '') + '"]').length) {
                $sel.val(prev);
            } else if (tournaments && tournaments.length) {
                $sel.val(String(tournaments[0].id));
            }
            if ($bcSel.length && $bcSel.find('option[value="' + String(bcPrev).replace(/"/g, '') + '"]').length) {
                $bcSel.val(bcPrev);
            }
            activeOverlayKey = $sel.val() || 'default';
            updateOverlayLinkUi(activeOverlayKey);
            loadOverlayState(activeOverlayKey);
        }

        function renderOverlayRowsEditor() {
            var $wrap = $('#ovRowsList').empty();
            if (!currentOverlayRows.length) {
                $wrap.append($('<div>').addClass('uec-admin-empty').text('No squads on leaderboard yet. Click "Import Approved Squads" or "+ Add Squad".'));
                return;
            }
            currentOverlayRows.forEach(function (r, idx) {
                var kills = Number(r.kills || 0);
                var place = Number(r.placePts || 0);
                var total = r.totalPts != null ? Number(r.totalPts) : (kills + place);
                var $row = $('<div>').addClass('uec-ov-edit-row');
                var $rank = $('<span>').addClass('uec-ov-rank').text('#' + (idx + 1));
                var $name = $('<input>')
                    .attr({ type: 'text', maxlength: 48, placeholder: 'Squad Name' })
                    .addClass('uec-admin-input uec-ov-name-inp')
                    .val(r.teamName || '')
                    .on('input', function () {
                        r.teamName = $(this).val();
                    });
                var $kills = $('<input>')
                    .attr({ type: 'number', min: 0, max: 999, title: 'Kills' })
                    .addClass('uec-admin-input uec-ov-num-inp')
                    .val(kills);
                var $place = $('<input>')
                    .attr({ type: 'number', min: 0, max: 999, title: 'Placement Pts' })
                    .addClass('uec-admin-input uec-ov-num-inp')
                    .val(place);
                var $tot = $('<strong>').addClass('uec-ov-total').text(total + 'P');

                function syncPts() {
                    r.kills = Math.max(0, parseInt($kills.val(), 10) || 0);
                    r.placePts = Math.max(0, parseInt($place.val(), 10) || 0);
                    r.totalPts = r.kills + r.placePts;
                    $tot.text(r.totalPts + 'P');
                }
                $kills.on('input', syncPts);
                $place.on('input', syncPts);

                var $addKillBtn = $('<button>')
                    .attr({ type: 'button', title: 'Add 1 kill' })
                    .addClass('uec-admin-btn')
                    .css({ padding: '4px 7px', fontSize: '11px' })
                    .text('+1K')
                    .on('click', function () {
                        $kills.val(Math.max(0, parseInt($kills.val(), 10) || 0) + 1);
                        syncPts();
                    });

                var $rankPreset = $('<select>')
                    .attr('title', 'Placement rank points')
                    .addClass('uec-admin-input')
                    .css({ width: '74px', padding: '4px', fontSize: '11px' })
                    .append(
                        $('<option>').val('').text('Rank'),
                        $('<option>').val('10').text('#1 (10P)'),
                        $('<option>').val('6').text('#2 (6P)'),
                        $('<option>').val('5').text('#3 (5P)'),
                        $('<option>').val('4').text('#4 (4P)'),
                        $('<option>').val('3').text('#5 (3P)'),
                        $('<option>').val('2').text('#6 (2P)'),
                        $('<option>').val('1').text('#7-8 (1P)'),
                        $('<option>').val('0').text('#9+ (0P)')
                    )
                    .on('change', function () {
                        var ptsVal = $(this).val();
                        if (ptsVal !== '') {
                            $place.val(parseInt(ptsVal, 10) || 0);
                            syncPts();
                            $(this).val('');
                        }
                    });

                var $del = $('<button>')
                    .attr({ type: 'button', title: 'Remove team' })
                    .addClass('uec-admin-btn uec-admin-btn-danger')
                    .css({ padding: '4px 9px' })
                    .html('&times;')
                    .on('click', function () {
                        confirmDelete({
                            title: 'Remove Squad from Leaderboard?',
                            message: 'Remove "' + (row.teamName || 'this squad') + '" from the overlay standings?',
                            confirmText: 'Remove',
                            onConfirm: function () {
                                currentOverlayRows.splice(idx, 1);
                                renderOverlayRowsEditor();
                            }
                        });
                    });

                $row.append(
                    $rank,
                    $name,
                    $('<div>').addClass('uec-ov-field').append($('<span>').text('K'), $kills, $addKillBtn),
                    $('<div>').addClass('uec-ov-field').append($('<span>').text('P'), $place, $rankPreset),
                    $tot,
                    $del
                );
                $wrap.append($row);
            });
        }

        function applyOverlayToForm(ov) {
            if (!ov) {
                return;
            }
            var rawScene = String(ov.scene || 'standings').toLowerCase();
            var isVisible = Boolean(ov.visible) && rawScene !== 'hidden';
            var activeScene = rawScene === 'hidden' ? 'standings' : rawScene;
            updateMasterToggleUi(isVisible);

            var incomingToggles = (ov.sceneToggles && typeof ov.sceneToggles === 'object') ? ov.sceneToggles : {};
            OVERLAY_SCENE_DEFS.forEach(function (sDef) {
                overlaySceneToggles[sDef.key] = incomingToggles[sDef.key] !== false;
            });
            overlayCustomLinks = Array.isArray(ov.customLinks)
                ? ov.customLinks.map(function (item) { return $.extend({}, item); })
                : [];
            renderMultiLinksList();

            $('#ovScene').val(activeScene);
            $('#ovQuickScenes [data-ov-scene]').removeClass('uec-admin-btn-primary');
            $('#ovQuickScenes [data-ov-scene="' + activeScene + '"]').addClass('uec-admin-btn-primary');
            $('#ovTheme').val(ov.theme || 'transparent');
            $('#ovTitle').val(ov.title || 'ESPORTS CUP');
            $('#ovSubtitle').val(ov.subtitle || 'STANDINGS');
            $('#ovMatchLabel').val(ov.matchLabel || 'LIVE MATCH');
            $('#ovGame').val(ov.game || 'BGMI');
            $('#ovTicker').val(ov.ticker || 'UNITE ESPORTS COMMUNITY · WWW.UEC.PAGES.DEV');
            if (ov.countdownSeconds > 0) {
                $('#ovCountdownMins').val(Math.max(1, Math.round(Number(ov.countdownSeconds) / 60)));
            }
            activeLowerThirdState = {
                title: String(ov.lowerThirdTitle || ''),
                text: String(ov.lowerThirdText || ''),
                expiresAt: Number(ov.lowerThirdExpiresAt || 0)
            };
            if (activeLowerThirdState.title) {
                $('#ovLtTitle').val(activeLowerThirdState.title);
            }
            if (activeLowerThirdState.expiresAt > Date.now() && activeLowerThirdState.text) {
                $('#ovLtText').val(activeLowerThirdState.text);
            }
            currentOverlayRows = Array.isArray(ov.rows) ? ov.rows.map(function (r) { return $.extend({}, r); }) : [];
            renderOverlayRowsEditor();
            var previewEl = document.getElementById('ovPreviewFrame');
            if (previewEl && previewEl.contentWindow) {
                try {
                    previewEl.contentWindow.postMessage({ type: 'uec_overlay_preview', overlay: ov }, '*');
                } catch (_err) {}
            }
        }

        function loadOverlayState(key) {
            if (!window.UECAuth) {
                return;
            }
            window.UECAuth.apiFetch('/api/overlay/' + encodeURIComponent(key || 'default'))
                .then(function (r) { return r.ok ? r.json() : null; })
                .then(function (data) {
                    if (data && data.overlay) {
                        applyOverlayToForm(data.overlay);
                    }
                })
                .catch(function () {});
        }

        function saveOverlayToObs(extraOpts) {
            extraOpts = extraOpts || {};
            var scene = $('#ovScene').val() || 'standings';
            var timerMins = Math.max(0, parseInt($('#ovCountdownMins').val(), 10) || 0);
            var ltTitle = $.trim($('#ovLtTitle').val()) || 'MVP ALERT';
            var ltText = $.trim($('#ovLtText').val());
            var payload = {
                title: $.trim($('#ovTitle').val()) || 'ESPORTS CUP',
                subtitle: $.trim($('#ovSubtitle').val()) || 'STANDINGS',
                matchLabel: $.trim($('#ovMatchLabel').val()) || 'LIVE MATCH',
                game: $.trim($('#ovGame').val()) || 'BGMI',
                scene: scene,
                theme: $('#ovTheme').val() || 'transparent',
                visible: overlayVisible,
                ticker: $.trim($('#ovTicker').val()),
                countdownSeconds: scene === 'starting' ? timerMins * 60 : 0,
                sceneToggles: $.extend({}, overlaySceneToggles),
                customLinks: overlayCustomLinks.map(function (linkItem) {
                    return {
                        id: String(linkItem.id || ''),
                        label: $.trim(linkItem.label || 'Custom Link') || 'Custom Link',
                        scene: String(linkItem.scene || 'auto'),
                        theme: String(linkItem.theme || ''),
                        enabled: linkItem.enabled !== false
                    };
                }),
                lowerThirdTitle: extraOpts.clearLt ? '' : (extraOpts.ltDuration ? ltTitle : activeLowerThirdState.title),
                lowerThirdText: extraOpts.clearLt ? '' : (extraOpts.ltDuration ? ltText : activeLowerThirdState.text),
                lowerThirdDurationSec: extraOpts.ltDuration || 0,
                lowerThirdExpiresAt: extraOpts.clearLt ? 0 : (extraOpts.ltDuration ? 0 : (activeLowerThirdState.expiresAt > Date.now() ? activeLowerThirdState.expiresAt : 0)),
                rows: currentOverlayRows
                    .filter(function (r) { return $.trim(r.teamName || '').length > 0; })
                    .map(function (r) {
                        var k = Math.max(0, parseInt(r.kills, 10) || 0);
                        var p = Math.max(0, parseInt(r.placePts, 10) || 0);
                        return { teamName: $.trim(r.teamName), kills: k, placePts: p, totalPts: k + p, alive: 4 };
                    })
            };
            $('#ovSaveBtn').prop('disabled', true).text('Pushing...');
            window.UECAuth.apiFetch('/api/admin/overlay/' + encodeURIComponent(activeOverlayKey), {
                method: 'PUT',
                body: JSON.stringify(payload)
            }).then(function (r) {
                if (!r.ok) {
                    throw new Error('Failed');
                }
                return r.json();
            }).then(function (data) {
                if (data && data.overlay) {
                    applyOverlayToForm(data.overlay);
                }
                notify('OBS stream overlay updated live.');
            }).catch(function () {
                notify('Could not push overlay update.');
            }).finally(function () {
                $('#ovSaveBtn').prop('disabled', false).text('Save & Push Live');
            });
        }

        $('#ovTournamentSelect').on('change', function () {
            activeOverlayKey = $(this).val() || 'default';
            updateOverlayLinkUi(activeOverlayKey);
            loadOverlayState(activeOverlayKey);
        });
        $('#ovCopyUrlBtn').on('click', function () {
            copyTextToClipboard($('#ovObsUrl').val(), 'OBS Browser Source URL copied.');
        });
        $('#ovMasterToggle').on('change', function () {
            updateMasterToggleUi($(this).is(':checked'));
            saveOverlayToObs();
        });
        $('#ovAddCustomLinkBtn').on('click', function () {
            var newId = 'src-' + Math.random().toString(36).slice(2, 7);
            overlayCustomLinks.push({
                id: newId,
                label: 'Custom Link ' + (overlayCustomLinks.length + 1),
                scene: 'auto',
                theme: '',
                enabled: true
            });
            saveOverlayToObs();
        });
        $('#ovAddRowBtn').on('click', function () {
            currentOverlayRows.push({ teamName: 'NEW SQUAD', kills: 0, placePts: 0, totalPts: 0, alive: 4 });
            renderOverlayRowsEditor();
        });
        $('#ovSyncSquadsBtn').on('click', function () {
            window.UECAuth.apiFetch('/api/admin/overlay/' + encodeURIComponent(activeOverlayKey) + '/sync-squads', {
                method: 'POST'
            }).then(function (r) { return r.json(); }).then(function (data) {
                if (data && data.overlay) {
                    applyOverlayToForm(data.overlay);
                    notify('Imported Approved squads to OBS leaderboard.');
                }
            }).catch(function () {
                notify('Could not import squads.');
            });
        });
        $('#ovSaveBtn').on('click', function () { saveOverlayToObs(); });
        $('#ovSendLtBtn').on('click', function () {
            if (!$.trim($('#ovLtText').val())) {
                notify('Enter a banner message first.');
                return;
            }
            saveOverlayToObs({ ltDuration: 10 });
        });
        $('#ovClearLtBtn').on('click', function () {
            $('#ovLtText').val('');
            saveOverlayToObs({ clearLt: true });
        });
        $('#ovArchiveWinnerBtn').on('click', function () {
            if (!currentOverlayRows.length) {
                notify('Add at least one squad before archiving.');
                return;
            }
            var sorted = currentOverlayRows.slice().sort(function (a, b) {
                var ta = (a.totalPts != null) ? Number(a.totalPts) : (Number(a.kills || 0) + Number(a.placePts || 0));
                var tb = (b.totalPts != null) ? Number(b.totalPts) : (Number(b.kills || 0) + Number(b.placePts || 0));
                return tb - ta;
            });
            var top = sorted[0];
            broadcastArchivesState.unshift({
                id: 'ar-' + Date.now(),
                title: $.trim($('#ovTitle').val()) || 'ESPORTS CUP',
                game: $.trim($('#ovGame').val()) || 'BGMI',
                winnerTeam: String(top.teamName || 'CHAMPION').toUpperCase(),
                totalPts: Number(top.totalPts != null ? top.totalPts : (Number(top.kills || 0) + Number(top.placePts || 0))),
                kills: Number(top.kills || 0),
                vodUrl: '',
                dateLabel: new Date().toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })
            });
            renderBroadcastArchivesEditor();
            saveBroadcastSettings();
        });

        $('#cfgAddSocialBtn').on('click', function () {
            socialLinksState.push({ id: 'soc-' + Date.now(), platform: 'whatsapp', label: 'WhatsApp Channel', description: 'Match alerts & updates', url: '', enabled: true });
            renderSocialLinksEditor();
        });
        $('#cfgAddVideoBtn').on('click', function () {
            videoHighlightsState.push({ id: 'vid-' + Date.now(), title: 'Match Highlights', url: '', enabled: true });
            renderVideosEditor();
        });
        $('#uecCopyNewsletterBtn').on('click', function () {
            if (!newsletterState.length) {
                notify('No subscriber emails to copy.');
                return;
            }
            copyTextToClipboard(newsletterState.map(function (s) { return s.email; }).join(', '), 'Subscriber emails copied.');
        });
        $('#bcLiveToggle').on('change', function () {
            updateBroadcastLiveBadge($(this).is(':checked'));
        });
        $('#bcAddStreamBtn').on('click', function () {
            broadcastStreamsState.push({ id: 'st-' + Date.now(), label: 'Stream ' + (broadcastStreamsState.length + 1), url: '', enabled: true });
            renderBroadcastStreamsEditor();
        });
        $('#bcAddScheduleBtn').on('click', function () {
            broadcastScheduleState.push({ id: 'sc-' + Date.now(), matchLabel: 'Match ' + (broadcastScheduleState.length + 1), game: 'BGMI', timeLabel: '7:00 PM IST', casters: '', status: 'Upcoming', vodUrl: '' });
            renderBroadcastScheduleEditor();
        });
        $('#bcAddArchiveBtn').on('click', function () {
            broadcastArchivesState.unshift({ id: 'ar-' + Date.now(), title: 'Esports Cup', game: 'BGMI', winnerTeam: '', totalPts: 0, kills: 0, vodUrl: '', dateLabel: '' });
            renderBroadcastArchivesEditor();
        });
        $('#bcSaveBtn').on('click', saveBroadcastSettings);
        $('#cfgPopupEnabled').on('change', function () {
            var on = $(this).is(':checked');
            $('#cfgPopupBadge').toggleClass('is-on', on).toggleClass('is-off', !on).text(on ? 'ON' : 'OFF');
        });
        $('#cfgPopupImageUrl').on('input', function () {
            updatePopupThumbPreview($(this).val());
        });
        $('#cfgSavePopupBtn').on('click', function () {
            var payload = getPopupSettingsPayload();
            if (payload.announcementPopupEnabled && !payload.announcementPopupImageUrl && !payload.announcementPopupTitle && !payload.announcementPopupMessage) {
                notify('Add an Image URL, Title, or Message before enabling the pop-up.');
                $('#cfgPopupImageUrl').trigger('focus');
                return;
            }
            var $btn = $(this).prop('disabled', true).text('Saving...');
            window.UECAuth.apiFetch('/api/admin/settings', {
                method: 'PUT',
                body: JSON.stringify(payload)
            }).then(function (r) {
                return r.json().then(function (body) {
                    if (!r.ok) {
                        throw new Error((body && body.detail) || 'Could not save pop-up settings.');
                    }
                    return body;
                });
            }).then(function () {
                $('#uecNavBadgePopup').toggleClass('is-on', payload.announcementPopupEnabled).text(payload.announcementPopupEnabled ? 'ON' : 'OFF');
                notify(payload.announcementPopupEnabled ? 'Pop-up announcement saved and enabled.' : 'Pop-up announcement saved (OFF).');
                loadOverview();
            }).catch(function (err) {
                notify((err && err.message) || 'Could not save pop-up announcement.');
            }).finally(function () {
                $btn.prop('disabled', false).text('Save Popup');
            });
        });
        function closeAdminPopupPreview() {
            $('#uecAdminPopupPreviewBackdrop').removeClass('is-open');
        }
        $('#cfgPopupPreviewBtn').on('click', function () {
            var data = getPopupSettingsPayload();
            var $media = $('#uecAdminPopupPreviewMedia').empty().hide();
            if (data.announcementPopupImageUrl && (/^(https?:\/\/|\/)/i.test(data.announcementPopupImageUrl) || /^[a-z0-9._/-]+\.(png|jpe?g|webp|gif|svg)(\?.*)?$/i.test(data.announcementPopupImageUrl))) {
                $media.append($('<img>').attr({ src: data.announcementPopupImageUrl, alt: data.announcementPopupTitle || 'Popup preview' }).on('error', function () {
                    $media.hide();
                })).show();
            }
            var $body = $('#uecAdminPopupPreviewBody').empty();
            if (data.announcementPopupTitle || data.announcementPopupMessage || data.announcementPopupButtonText) {
                if (data.announcementPopupTitle) {
                    $body.append($('<h4></h4>').text(data.announcementPopupTitle));
                }
                if (data.announcementPopupMessage) {
                    $body.append($('<p></p>').text(data.announcementPopupMessage));
                }
                if (data.announcementPopupButtonText) {
                    $body.append($('<div class="mt-3"></div>').append($('<span class="uec-admin-btn uec-admin-btn-primary"></span>').text(data.announcementPopupButtonText)));
                }
                $body.show();
            } else if (!$media.is(':visible')) {
                $body.append($('<p class="uec-admin-muted mb-0">Add an Image URL, Title, or Message to preview the announcement pop-up.</p>')).show();
            } else {
                $body.hide();
            }
            $('#uecAdminPopupPreviewBackdrop').addClass('is-open');
        });
        $('#uecAdminPopupPreviewBackdrop').on('click', function (e) {
            if (e.target === this) {
                closeAdminPopupPreview();
            }
        });
        $('#uecAdminPopupPreviewCloseBtn, #uecAdminPopupPreviewOkBtn').on('click', closeAdminPopupPreview);

        function buildAdminUpiUri() {
            var upiId = $.trim($('#cfgUpiId').val() || '');
            if (!upiId) {
                return '';
            }
            var payee = $.trim($('#cfgUpiPayeeName').val() || '') || 'Unite Esports Community';
            var rawAmt = parseFloat($('#cfgUpiPreviewAmount').val());
            var amt = (isFinite(rawAmt) && rawAmt > 0) ? rawAmt : 50;
            var amountStr = amt.toFixed(2);
            return 'upi://pay?pa=' + encodeURIComponent(upiId) +
                '&pn=' + encodeURIComponent(payee) +
                '&am=' + encodeURIComponent(amountStr) +
                '&cu=INR&tn=' + encodeURIComponent('UEC Tournament Preview');
        }

        function updateUpiScannerPreview() {
            var $box = $('#cfgUpiPreviewQrBox');
            var $meta = $('#cfgUpiPreviewMeta');
            var $link = $('#cfgUpiPreviewTestLink');
            var $lbl = $('#cfgUpiPreviewLabel');
            if (!$box.length) {
                return;
            }
            var upiId = $.trim($('#cfgUpiId').val() || '');
            var payee = $.trim($('#cfgUpiPayeeName').val() || '') || 'Unite Esports Community';
            var rawAmt = parseFloat($('#cfgUpiPreviewAmount').val());
            var amt = (isFinite(rawAmt) && rawAmt > 0) ? rawAmt : 50;
            var amtDisplay = Number.isInteger(amt) ? String(amt) : amt.toFixed(2);
            $lbl.text('SCAN & PAY · ₹' + amtDisplay);

            var uri = buildAdminUpiUri();
            if (!uri) {
                $box.removeClass('has-qr').html('<span class="uec-admin-muted">Enter your UPI ID to preview scanner</span>');
                $meta.text('');
                $link.hide().attr('href', '#');
                return;
            }
            var svg = (window.UECQr && typeof window.UECQr.generateSvg === 'function')
                ? window.UECQr.generateSvg(uri, 'UPI Payment Scanner Preview')
                : '';
            if (svg) {
                $box.addClass('has-qr').html(svg);
            } else {
                $box.removeClass('has-qr').html('<span class="uec-admin-muted">Could not generate QR preview</span>');
            }
            $meta.text(payee + ' · ' + upiId);
            $link.attr('href', uri).show();
        }

        $('#cfgUpiId, #cfgUpiPayeeName, #cfgUpiPreviewAmount').on('input', updateUpiScannerPreview);
        $('#cfgCopyUpiUriBtn').on('click', function () {
            var uri = buildAdminUpiUri();
            if (!uri) {
                notify('Enter your UPI ID first.');
                return;
            }
            copyTextToClipboard(uri, 'UPI payment URI copied.');
        });

        $('#cfgUpiScannerEnabled').on('change', function () {
            var on = $(this).is(':checked');
            $('#cfgUpiBadge').toggleClass('is-on', on).toggleClass('is-off', !on).text(on ? 'ON' : 'OFF');
        });
        $('#cfgSaveUpiBtn').on('click', function () {
            var upiEnabled = $('#cfgUpiScannerEnabled').is(':checked');
            var upiId = $.trim($('#cfgUpiId').val());
            var upiName = $.trim($('#cfgUpiPayeeName').val()) || 'Unite Esports Community';
            if (upiEnabled && !upiId) {
                notify('Enter your UPI ID first.');
                $('#cfgUpiId').trigger('focus');
                return;
            }
            var $btn = $(this).prop('disabled', true).text('Saving...');
            window.UECAuth.apiFetch('/api/admin/settings', {
                method: 'PUT',
                body: JSON.stringify({
                    upiScannerEnabled: upiEnabled,
                    upiId: upiId,
                    upiPayeeName: upiName
                })
            }).then(function (r) {
                if (!r.ok) {
                    throw new Error('Failed');
                }
                $('#uecNavBadgeUpi').toggleClass('is-on', upiEnabled).text(upiEnabled ? 'ON' : 'OFF');
                notify(upiEnabled ? 'Temporary UPI Scanner enabled.' : 'Temporary UPI Scanner turned OFF.');
                loadOverview();
            }).catch(function () {
                notify('Could not save UPI Scanner settings.');
            }).finally(function () {
                $btn.prop('disabled', false).text('Save UPI Scanner');
            });
        });
        $('#ovQuickScenes').on('click', '[data-ov-scene]', function () {
            var targetScene = $(this).attr('data-ov-scene');
            if (targetScene) {
                $('#ovScene').val(targetScene);
                saveOverlayToObs();
            }
        });

        $('#uecAdminRefresh').on('click', loadOverview);
        $signInBtn.on('click', function () {
            if (window.UECAuth) {
                window.UECAuth.signInWithGoogle();
            }
        });
        $signOutBtn.on('click', function () {
            if (window.UECAuth) {
                window.UECAuth.signOut();
            }
        });

        if (window.UECAuth && typeof window.UECAuth.onAuthChange === 'function') {
            window.UECAuth.onAuthChange(function (user) {
                if (!user) {
                    $workspace.attr('hidden', 'hidden');
                    $gate.removeAttr('hidden');
                    $signOutBtn.attr('hidden', 'hidden');
                    $adminEmail.text('Not signed in');
                    $gateTitle.text('UEC Command Center');
                    $gateMessage.text('Sign in with an authorized Google admin account to manage the UEC public site.');
                    $signInBtn.show();
                    return;
                }
                $signOutBtn.removeAttr('hidden');
                $adminEmail.text(user.email || user.name);
                if (!user.isAdmin) {
                    $workspace.attr('hidden', 'hidden');
                    $gate.removeAttr('hidden');
                    $gateTitle.text('Access Restricted');
                    $gateMessage.text('Signed in as ' + (user.email || user.name) + '. Add this email to UEC_ADMIN_EMAILS in backend/.env to grant admin access.');
                    $signInBtn.hide();
                    return;
                }
                $gate.attr('hidden', 'hidden');
                $workspace.removeAttr('hidden');
                loadOverview();
                connectAdminWebSocket();
            });
        }
    })(jQuery);
});
