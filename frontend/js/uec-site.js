(function (window, $) {
    "use strict";

    function safeUrl(raw) {
        var val = $.trim(raw || '');
        if (!val || val === '#') {
            return '#';
        }
        if (/^(https?:\/\/|mailto:|\/)/i.test(val) || /^[a-z0-9._-]+\.html$/i.test(val)) {
            return val;
        }
        return '#';
    }

    function safePopupImageUrl(raw) {
        var val = $.trim(raw || '');
        if (!val) {
            return '';
        }
        if (/^(https?:\/\/|\/)/i.test(val) || /^[a-z0-9._/-]+\.(png|jpe?g|webp|gif|svg)(\?.*)?$/i.test(val)) {
            return val;
        }
        return '';
    }

    function syncAnnouncementNavbarOffset() {
        var $bar = $('#uecAnnouncementBar');
        if ($bar.length && $bar.is(':visible')) {
            var h = Math.ceil($bar.outerHeight() || 0);
            document.documentElement.style.setProperty('--uec-announce-h', h + 'px');
            $('body').addClass('uec-has-announcement');
        } else {
            document.documentElement.style.setProperty('--uec-announce-h', '0px');
            $('body').removeClass('uec-has-announcement');
        }
    }

    var announcementOffsetBound = false;
    function bindAnnouncementResizeSync() {
        if (announcementOffsetBound) {
            return;
        }
        announcementOffsetBound = true;
        $(window).on('resize orientationchange load', syncAnnouncementNavbarOffset);
        if (document.fonts && document.fonts.ready && typeof document.fonts.ready.then === 'function') {
            document.fonts.ready.then(syncAnnouncementNavbarOffset).catch(function () {});
        }
    }

    var popupEscBound = false;
    var activePopupSignature = '';

    function closeAnnouncementPopup(markDismissed) {
        var $backdrop = $('#uecAnnouncementPopupBackdrop');
        if ($backdrop.length) {
            $backdrop.removeClass('is-open');
        }
        if (markDismissed && activePopupSignature) {
            try {
                window.sessionStorage.setItem('uec_popup_dismissed', activePopupSignature);
            } catch (_e) {}
        }
    }

    function renderAnnouncementPopup(cfg) {
        if (!cfg || $('.uec-overlay-root').length || $('body').hasClass('uec-admin-page')) {
            return;
        }
        var enabled = Boolean(cfg.announcementPopupEnabled);
        var imageUrl = safePopupImageUrl(cfg.announcementPopupImageUrl);
        var title = $.trim(cfg.announcementPopupTitle || '');
        var message = $.trim(cfg.announcementPopupMessage || '');
        var btnText = $.trim(cfg.announcementPopupButtonText || '');
        var btnUrl = safeUrl(cfg.announcementPopupButtonUrl);

        if (!enabled || (!imageUrl && !title && !message)) {
            closeAnnouncementPopup(false);
            return;
        }

        var sig = [imageUrl, title, message, btnText, btnUrl].join('|');
        activePopupSignature = sig;
        try {
            if (window.sessionStorage.getItem('uec_popup_dismissed') === sig) {
                return;
            }
        } catch (_e) {}

        var $backdrop = $('#uecAnnouncementPopupBackdrop');
        if (!$backdrop.length) {
            $backdrop = $(
                '<div id="uecAnnouncementPopupBackdrop" class="uec-popup-backdrop" role="dialog" aria-modal="true" aria-labelledby="uecPopupTitle">' +
                    '<div class="uec-popup-modal">' +
                        '<button type="button" id="uecPopupCloseBtn" class="uec-popup-close" aria-label="Close announcement">&times;</button>' +
                        '<div id="uecPopupMedia" class="uec-popup-media"></div>' +
                        '<div id="uecPopupBody" class="uec-popup-body"></div>' +
                    '</div>' +
                '</div>'
            );
            $('body').append($backdrop);
            $backdrop.on('click', function (e) {
                if (e.target === this) {
                    closeAnnouncementPopup(true);
                }
            });
            $backdrop.on('click', '#uecPopupCloseBtn, #uecPopupDismissBtn', function () {
                closeAnnouncementPopup(true);
            });
            $backdrop.on('click', '#uecPopupCtaBtn', function () {
                closeAnnouncementPopup(true);
            });
            if (!popupEscBound) {
                popupEscBound = true;
                $(document).on('keydown.uecPopup', function (e) {
                    if (e.key === 'Escape' && $('#uecAnnouncementPopupBackdrop').hasClass('is-open')) {
                        closeAnnouncementPopup(true);
                    }
                });
            }
        }

        var $media = $('#uecPopupMedia').empty();
        if (imageUrl) {
            var $img = $('<img>').attr({
                src: imageUrl,
                alt: title || 'UEC Announcement'
            }).on('error', function () {
                $media.hide();
            });
            $media.append($img).show();
        } else {
            $media.hide();
        }

        var $body = $('#uecPopupBody').empty();
        var hasCta = Boolean(btnText && btnUrl && btnUrl !== '#');
        if (title || message || hasCta) {
            $body.append($('<span class="uec-popup-kicker">Announcement</span>'));
            if (title) {
                $body.append($('<h3 id="uecPopupTitle"></h3>').text(title));
            }
            if (message) {
                $body.append($('<p></p>').text(message));
            }
            var $actions = $('<div class="uec-popup-actions"></div>');
            $actions.append($('<button type="button" id="uecPopupDismissBtn" class="uec-popup-dismiss-btn">Dismiss</button>'));
            if (hasCta) {
                var $cta = $('<a id="uecPopupCtaBtn" class="btn_1"></a>').attr('href', btnUrl).text(btnText);
                if (/^https?:\/\//i.test(btnUrl)) {
                    $cta.attr({ target: '_blank', rel: 'noopener noreferrer' });
                }
                $actions.append($cta);
            }
            $body.append($actions).show();
        } else {
            $body.hide();
        }

        $backdrop.addClass('is-open');
    }

    var latestSiteSettings = {};

    function applySiteSettings(cfg) {
        if (!cfg) {
            return;
        }
        latestSiteSettings = cfg;

        bindAnnouncementResizeSync();
        if (cfg.announcement) {
            if (!$('#uecAnnouncementBar').length) {
                $('body').prepend($('<div id="uecAnnouncementBar" class="uec-announcement-bar"></div>'));
            }
            $('#uecAnnouncementBar').text(cfg.announcement).show();
        } else {
            $('#uecAnnouncementBar').hide();
        }
        syncAnnouncementNavbarOffset();
        renderAnnouncementPopup(cfg);

        $('[data-uec-text]').each(function () {
            var key = $(this).attr('data-uec-text');
            if (typeof cfg[key] === 'string' && cfg[key].length) {
                $(this).text(cfg[key]);
            }
        });

        if (cfg.contactEmail) {
            $('[data-uec-email]').text('Email : ' + cfg.contactEmail);
            $('[data-uec-email-plain]').each(function () {
                $(this).text(cfg.contactEmail);
                if (this.tagName === 'A') {
                    $(this).attr('href', 'mailto:' + cfg.contactEmail);
                }
            });
        }
        if (cfg.supportPhone) {
            $('[data-uec-phone]').text(cfg.supportPhone);
        }
        if (cfg.businessAddress) {
            $('[data-uec-address]').text(cfg.businessAddress);
        }

        var socialMap = {
            discord: safeUrl(cfg.discordUrl),
            instagram: safeUrl(cfg.instagramUrl),
            youtube: safeUrl(cfg.youtubeUrl)
        };

        Object.keys(socialMap).forEach(function (name) {
            var url = socialMap[name];
            var selector = '[data-uec-social="' + name + '"], a[aria-label="' + name.charAt(0).toUpperCase() + name.slice(1) + '"]';
            $(selector).each(function () {
                var $a = $(this);
                $a.attr('href', url);
                if (url === '#') {
                    $a.removeAttr('target').removeAttr('rel');
                } else {
                    $a.attr({ target: '_blank', rel: 'noopener noreferrer' });
                }
            });
        });

        renderSocialEnhancements(cfg);
        renderBroadcastSection(cfg);
    }

    var SOCIAL_ICON_MAP = {
        discord: 'fab fa-discord',
        instagram: 'fab fa-instagram',
        youtube: 'fab fa-youtube',
        whatsapp: 'fab fa-whatsapp',
        telegram: 'fab fa-telegram-plane',
        twitch: 'fab fa-twitch',
        twitter: 'fab fa-twitter',
        kick: 'fas fa-bolt',
        website: 'fas fa-globe'
    };

    var SOCIAL_DEFAULT_DESC = {
        discord: 'Join our server for scrims and squads',
        instagram: 'Match highlights and updates',
        youtube: 'Tournaments and replays',
        whatsapp: 'Official room alerts & updates',
        telegram: 'Community broadcasts & brackets',
        twitch: 'Watch live tournaments',
        twitter: 'Latest esports announcements',
        kick: 'Live tournament streams',
        website: 'Visit community hub'
    };

    function parseVideoEmbedUrl(rawUrl) {
        var url = $.trim(rawUrl || '');
        if (!url) {
            return '';
        }
        var ytMatch = url.match(/(?:youtube\.com\/(?:watch\?v=|shorts\/|live\/|embed\/)|youtu\.be\/)([a-zA-Z0-9_-]{6,16})/);
        if (ytMatch && ytMatch[1]) {
            return 'https://www.youtube.com/embed/' + encodeURIComponent(ytMatch[1]) + '?rel=0';
        }
        var twMatch = url.match(/twitch\.tv\/([a-zA-Z0-9_]{2,32})/i);
        if (twMatch && twMatch[1]) {
            var parentHost = (window.location && window.location.hostname) || 'localhost';
            return 'https://player.twitch.tv/?channel=' + encodeURIComponent(twMatch[1]) + '&parent=' + encodeURIComponent(parentHost);
        }
        return '';
    }

    function renderSocialEnhancements(cfg) {
        var $grid = $('#uecSocialGrid');
        if ($grid.length && Array.isArray(cfg.socialLinks) && cfg.socialLinks.length) {
            var enabledLinks = cfg.socialLinks.filter(function (item) {
                return item && item.enabled !== false;
            });
            $grid.empty();
            enabledLinks.forEach(function (item) {
                var plat = String(item.platform || 'website').toLowerCase();
                var iconClass = SOCIAL_ICON_MAP[plat] || 'fas fa-link';
                var href = safeUrl(item.url);
                var $a = $('<a>').addClass('uec-social-card').attr('href', href);
                if (href !== '#') {
                    $a.attr({ target: '_blank', rel: 'noopener noreferrer' });
                }
                $a.append(
                    $('<i>').addClass(iconClass),
                    $('<h4>').text(item.label || (plat.charAt(0).toUpperCase() + plat.slice(1))),
                    $('<p>').text(item.description || SOCIAL_DEFAULT_DESC[plat] || 'Connect with UEC')
                );
                $grid.append($('<div>').addClass('col-sm-6 col-lg-4 mb-4').append($a));
            });
        }

        var $discordWrap = $('#uecDiscordWidgetWrap');
        var $discordCard = $('#uecDiscordWidgetCard');
        var guildId = $.trim(cfg.discordServerId || '').replace(/[^0-9]/g, '');
        if ($discordWrap.length && guildId && !$discordWrap.attr('data-loaded')) {
            $discordWrap.attr('data-loaded', guildId);
            window.fetch('https://discord.com/api/guilds/' + encodeURIComponent(guildId) + '/widget.json')
                .then(function (r) { return r.ok ? r.json() : null; })
                .then(function (w) {
                    if (!w || !w.name) {
                        return;
                    }
                    $discordCard.empty().append(
                        $('<div>').append(
                            $('<strong>').addClass('text-white d-block').text(w.name + ' · Discord Scrims'),
                            $('<span>').css({ color: '#94a3b8', fontSize: '13px' }).text((w.presence_count || 0) + ' members online now')
                        ),
                        w.instant_invite
                            ? $('<a>').addClass('btn_1').attr({ href: safeUrl(w.instant_invite), target: '_blank', rel: 'noopener noreferrer' }).text('Join Server')
                            : ''
                    );
                    $discordWrap.removeClass('d-none');
                })
                .catch(function () {});
        }

        var $vidSec = $('#uecVideosSection');
        var $vidGrid = $('#uecVideosGrid');
        if ($vidSec.length && $vidGrid.length) {
            var vids = (Array.isArray(cfg.videoHighlights) ? cfg.videoHighlights : []).filter(function (v) {
                return v && v.enabled !== false && parseVideoEmbedUrl(v.url);
            });
            $vidGrid.empty();
            if (vids.length) {
                vids.slice(0, 6).forEach(function (v) {
                    var embedUrl = parseVideoEmbedUrl(v.url);
                    var $card = $('<div>').addClass('uec-video-card').append(
                        $('<div>').addClass('uec-video-frame-wrap').append(
                            $('<iframe>').attr({ src: embedUrl, title: v.title || 'UEC Replay', allowfullscreen: 'allowfullscreen', loading: 'lazy' })
                        ),
                        $('<div>').addClass('uec-video-title').text(v.title || 'UEC Replay')
                    );
                    $vidGrid.append($('<div>').addClass('col-md-6 col-lg-4 mb-4').append($card));
                });
                $vidSec.removeClass('d-none');
            } else {
                $vidSec.addClass('d-none');
            }
        }
    }

    var broadcastPollTimer = null;

    function loadPublicBroadcastStandings(overlayKey) {
        var $list = $('#uecPublicStandingsList');
        if (!$list.length || !window.UECAuth || typeof window.UECAuth.apiFetch !== 'function') {
            return;
        }
        window.UECAuth.apiFetch('/api/overlay/' + encodeURIComponent(overlayKey || 'default'))
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (data) {
                if (!data || !data.overlay) {
                    return;
                }
                var ov = data.overlay;
                $('#uecLiveMatchTitle').text((ov.title || 'UEC LIVE BROADCAST') + (ov.matchLabel ? ' · ' + ov.matchLabel : ''));
                $('#uecLiveGameBadge').text(String(ov.game || 'BGMI').toUpperCase());
                $list.empty();
                var rows = Array.isArray(ov.rows) ? ov.rows : [];
                if (!rows.length) {
                    $list.append($('<div>').css({ color: '#94a3b8', fontSize: '13px' }).text('Standings will appear here when scores update.'));
                    return;
                }
                rows.slice(0, 10).forEach(function (r, idx) {
                    var tot = r.totalPts != null ? Number(r.totalPts) : (Number(r.kills || 0) + Number(r.placePts || 0));
                    $list.append(
                        $('<div>').addClass('uec-pub-st-row' + (idx === 0 ? ' is-top' : '')).append(
                            $('<span>').addClass('uec-pub-st-rank').text('#' + (idx + 1)),
                            $('<span>').addClass('uec-pub-st-name').text(r.teamName || 'Squad'),
                            $('<span>').addClass('uec-pub-st-pts').text(tot + 'P')
                        )
                    );
                });
            })
            .catch(function () {});
    }

    function renderBroadcastSection(cfg) {
        var $sec = $('#uecBroadcastSection');
        if (!$sec.length) {
            return;
        }
        var activeStreams = (Array.isArray(cfg.broadcastStreams) ? cfg.broadcastStreams : []).filter(function (s) {
            return s && s.enabled !== false && parseVideoEmbedUrl(s.url);
        });
        var liveOn = Boolean(cfg.broadcastLiveEnabled) && activeStreams.length > 0;
        var schedule = Array.isArray(cfg.broadcastSchedule) ? cfg.broadcastSchedule : [];
        var archives = Array.isArray(cfg.broadcastArchives) ? cfg.broadcastArchives : [];

        if (!liveOn && !schedule.length && !archives.length) {
            $sec.addClass('d-none');
            return;
        }
        $sec.removeClass('d-none');

        var $liveBlock = $('#uecLivePlayerBlock');
        if (liveOn) {
            $liveBlock.removeClass('d-none');
            var $tabs = $('#uecStreamTabs').empty();
            var $embedBox = $('#uecLiveEmbedBox');
            function selectStream(idx) {
                var st = activeStreams[idx] || activeStreams[0];
                $tabs.find('.uec-stream-tab-btn').removeClass('is-active');
                $tabs.find('[data-stream-idx="' + idx + '"]').addClass('is-active');
                $embedBox.empty().append(
                    $('<iframe>').attr({ src: parseVideoEmbedUrl(st.url), title: st.label || 'UEC Live', allowfullscreen: 'allowfullscreen' })
                );
            }
            activeStreams.forEach(function (st, idx) {
                $tabs.append(
                    $('<button>').attr({ type: 'button', 'data-stream-idx': idx })
                        .addClass('uec-stream-tab-btn' + (idx === 0 ? ' is-active' : ''))
                        .text(st.label || ('Stream ' + (idx + 1)))
                        .on('click', function () { selectStream(idx); })
                );
            });
            selectStream(0);
            var ovKey = String(cfg.broadcastOverlayKey || 'default');
            loadPublicBroadcastStandings(ovKey);
            clearInterval(broadcastPollTimer);
            broadcastPollTimer = setInterval(function () { loadPublicBroadcastStandings(ovKey); }, 15000);
        } else {
            $liveBlock.addClass('d-none');
            clearInterval(broadcastPollTimer);
        }

        var $schedBlock = $('#uecScheduleBlock');
        var $schedGrid = $('#uecScheduleGrid').empty();
        if (schedule.length) {
            schedule.forEach(function (m) {
                $schedGrid.append(
                    $('<div>').addClass('col-md-6 col-lg-4 mb-3').append(
                        $('<div>').addClass('uec-schedule-card').append(
                            $('<div>').addClass('d-flex justify-content-between align-items-center mb-2').append(
                                $('<span>').css({ color: '#fc0002', fontWeight: 700, fontSize: '12px', textTransform: 'uppercase' }).text(m.game || 'BGMI'),
                                $('<span>').css({ color: '#cbd5e1', fontSize: '11px', fontWeight: 700 }).text(m.status || 'Upcoming')
                            ),
                            $('<h5>').addClass('text-white mb-1').text(m.matchLabel || 'Match'),
                            $('<div>').css({ color: '#94a3b8', fontSize: '13px' }).text((m.timeLabel || '') + (m.casters ? ' · Casters: ' + m.casters : ''))
                        )
                    )
                );
            });
            $schedBlock.removeClass('d-none');
        } else {
            $schedBlock.addClass('d-none');
        }

        var $archBlock = $('#uecArchivesBlock');
        var $archGrid = $('#uecArchivesGrid').empty();
        if (archives.length) {
            archives.forEach(function (a) {
                var vod = safeUrl(a.vodUrl);
                var $card = $('<div>').addClass('uec-archive-card').append(
                    $('<div>').css({ color: '#fc0002', fontWeight: 700, fontSize: '11px', letterSpacing: '1px', textTransform: 'uppercase' }).text((a.game || 'BGMI') + (a.dateLabel ? ' · ' + a.dateLabel : '')),
                    $('<h5>').addClass('text-white mt-1 mb-1').text(a.title || 'UEC Tournament'),
                    $('<div>').css({ color: '#fdfdfd', fontSize: '15px', fontWeight: 700 }).text('Winner: ' + (a.winnerTeam || 'Champion')),
                    $('<div>').css({ color: '#94a3b8', fontSize: '13px', marginTop: '4px' }).text((a.totalPts || 0) + ' PTS' + (a.kills ? ' · ' + a.kills + ' Kills' : ''))
                );
                if (vod !== '#') {
                    $card.append(
                        $('<a>').addClass('uec-admin-btn mt-3 d-inline-block').attr({ href: vod, target: '_blank', rel: 'noopener noreferrer' }).text('Watch Replay')
                    );
                }
                $archGrid.append($('<div>').addClass('col-md-6 col-lg-4 mb-3').append($card));
            });
            $archBlock.removeClass('d-none');
        } else {
            $archBlock.addClass('d-none');
        }
    }

    var cachedTournaments = [];
    var myRegistrationsByTournament = {};
    var activeModalTournamentId = null;
    var roomReleaseTimer = null;

    function regStatusClass(status) {
        var s = (status || 'Pending').toLowerCase();
        if (s === 'approved') {
            return 'is-approved';
        }
        if (s === 'rejected') {
            return 'is-rejected';
        }
        return 'is-pending';
    }

    function formatSlotsLabel(t) {
        var count = Number(t.registrationCount || 0);
        var max = Number(t.maxSlots || 0);
        if (max > 0) {
            return count + ' / ' + max + ' Slots';
        }
        return count === 1 ? '1 Squad Registered' : count + ' Squads Registered';
    }

    function parseEntryFeePaise(raw) {
        var str = $.trim(raw || '');
        if (!str || /\bfree\b/i.test(str)) {
            return 0;
        }
        var match = str.replace(/,/g, '').match(/(\d+(?:\.\d{1,2})?)/);
        if (!match) {
            return 0;
        }
        return Math.max(0, Math.round(parseFloat(match[1]) * 100));
    }

    function formatRupees(paise) {
        var rupees = paise / 100;
        return '₹' + (paise % 100 === 0 ? String(rupees) : rupees.toFixed(2));
    }

    var QR_ALIGN = [null, [], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34], [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50]];
    var QR_RS_M = [null, [1, 26, 16], [1, 44, 28], [1, 70, 44], [2, 50, 32], [2, 67, 43], [4, 43, 27], [4, 49, 31], [2, 60, 38, 2, 61, 39], [3, 58, 36, 2, 59, 37], [4, 69, 43, 1, 70, 44]];
    var QR_EXP = new Array(256);
    var QR_LOG = new Array(256);
    (function initQrTables() {
        var i;
        for (i = 0; i < 8; i++) { QR_EXP[i] = 1 << i; }
        for (i = 8; i < 256; i++) { QR_EXP[i] = QR_EXP[i - 4] ^ QR_EXP[i - 5] ^ QR_EXP[i - 6] ^ QR_EXP[i - 8]; }
        for (i = 0; i < 255; i++) { QR_LOG[QR_EXP[i]] = i; }
    })();

    function qrExp(n) {
        while (n < 0) { n += 255; }
        while (n >= 256) { n -= 255; }
        return QR_EXP[n];
    }

    function qrPolyMul(a, b) {
        var r = [];
        var i;
        var j;
        for (i = 0; i < a.length + b.length - 1; i++) { r.push(0); }
        for (i = 0; i < a.length; i++) {
            for (j = 0; j < b.length; j++) {
                r[i + j] ^= qrExp(QR_LOG[a[i]] + QR_LOG[b[j]]);
            }
        }
        return r;
    }

    function qrPolyMod(data, ecLen) {
        var gen = [1];
        var i;
        var j;
        for (i = 0; i < ecLen; i++) { gen = qrPolyMul(gen, [1, qrExp(i)]); }
        var buf = data.slice();
        for (i = 0; i < ecLen; i++) { buf.push(0); }
        for (i = 0; i < data.length; i++) {
            var c = buf[i];
            if (!c) { continue; }
            for (j = 0; j < gen.length; j++) {
                buf[i + j] ^= qrExp(QR_LOG[gen[j]] + QR_LOG[c]);
            }
        }
        return buf.slice(data.length);
    }

    function qrMsb(x) {
        var n = 0;
        while (x) { n++; x >>>= 1; }
        return n;
    }

    function qrBchTypeInfo(d) {
        var v = d << 10;
        var g = 0x537;
        while (qrMsb(v) - qrMsb(g) >= 0) { v ^= g << (qrMsb(v) - qrMsb(g)); }
        return ((d << 10) | v) ^ 0x5412;
    }

    function qrBchTypeNum(ver) {
        var d = ver << 12;
        var g = 0x1f25;
        while (qrMsb(d) - qrMsb(g) >= 0) { d ^= g << (qrMsb(d) - qrMsb(g)); }
        return (ver << 12) | d;
    }

    function utf8Bytes(str) {
        if (window.TextEncoder) {
            return Array.prototype.slice.call(new window.TextEncoder().encode(str));
        }
        var enc = unescape(encodeURIComponent(str));
        var out = [];
        for (var i = 0; i < enc.length; i++) { out.push(enc.charCodeAt(i)); }
        return out;
    }

    function generateQrSvg(text) {
        var bytes = utf8Bytes(String(text || ''));
        var ver = 1;
        var spec;
        var totalData;
        var i;
        var j;
        while (ver <= 10) {
            spec = QR_RS_M[ver];
            totalData = 0;
            for (i = 0; i < spec.length; i += 3) { totalData += spec[i] * spec[i + 2]; }
            var hdrBits = 4 + (ver < 10 ? 8 : 16);
            if (hdrBits + bytes.length * 8 <= totalData * 8) { break; }
            ver++;
        }
        if (ver > 10) { return ''; }

        var N = ver * 4 + 17;
        var m = [];
        for (i = 0; i < N; i++) {
            var rowArr = [];
            for (j = 0; j < N; j++) { rowArr.push(null); }
            m.push(rowArr);
        }

        function setFinder(r, c) {
            for (var dr = -1; dr <= 7; dr++) {
                for (var dc = -1; dc <= 7; dc++) {
                    var rr = r + dr;
                    var cc = c + dc;
                    if (rr < 0 || rr >= N || cc < 0 || cc >= N) { continue; }
                    m[rr][cc] = (dr >= 0 && dr <= 6 && (dc === 0 || dc === 6)) ||
                        (dc >= 0 && dc <= 6 && (dr === 0 || dr === 6)) ||
                        (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4);
                }
            }
        }
        setFinder(0, 0);
        setFinder(N - 7, 0);
        setFinder(0, N - 7);

        var pos = QR_ALIGN[ver];
        for (i = 0; i < pos.length; i++) {
            for (j = 0; j < pos.length; j++) {
                var ar = pos[i];
                var ac = pos[j];
                if (m[ar][ac] !== null) { continue; }
                for (var dr = -2; dr <= 2; dr++) {
                    for (var dc = -2; dc <= 2; dc++) {
                        m[ar + dr][ac + dc] = (dr === -2 || dr === 2 || dc === -2 || dc === 2 || (dr === 0 && dc === 0));
                    }
                }
            }
        }

        for (i = 8; i < N - 8; i++) {
            if (m[i][6] === null) { m[i][6] = (i % 2 === 0); }
            if (m[6][i] === null) { m[6][i] = (i % 2 === 0); }
        }

        var fmt = qrBchTypeInfo(0);
        for (i = 0; i < 15; i++) {
            var fb = ((fmt >> i) & 1) === 1;
            if (i < 6) { m[i][8] = fb; } else if (i < 8) { m[i + 1][8] = fb; } else { m[N - 15 + i][8] = fb; }
            if (i < 8) { m[8][N - 1 - i] = fb; } else if (i < 9) { m[8][15 - i] = fb; } else { m[8][15 - i - 1] = fb; }
        }
        m[N - 8][8] = true;

        if (ver >= 7) {
            var tv = qrBchTypeNum(ver);
            for (i = 0; i < 18; i++) {
                var tb = ((tv >> i) & 1) === 1;
                m[Math.floor(i / 3)][(i % 3) + N - 11] = tb;
                m[(i % 3) + N - 11][Math.floor(i / 3)] = tb;
            }
        }

        var blocks = [];
        for (i = 0; i < spec.length; i += 3) {
            for (j = 0; j < spec[i]; j++) {
                blocks.push({ total: spec[i + 1], data: spec[i + 2] });
            }
        }

        var bits = [];
        function pushBits(v, len) {
            for (var b = len - 1; b >= 0; b--) { bits.push((v >>> b) & 1); }
        }
        pushBits(4, 4);
        pushBits(bytes.length, ver < 10 ? 8 : 16);
        for (i = 0; i < bytes.length; i++) { pushBits(bytes[i], 8); }
        if (bits.length + 4 <= totalData * 8) { pushBits(0, 4); }
        while (bits.length % 8 !== 0) { bits.push(0); }
        var padIdx = 0;
        while (bits.length < totalData * 8) { pushBits((padIdx++ % 2 === 0) ? 0xEC : 0x11, 8); }

        var codewords = [];
        for (i = 0; i < bits.length; i += 8) {
            var cw = 0;
            for (j = 0; j < 8; j++) { cw = (cw << 1) | bits[i + j]; }
            codewords.push(cw);
        }

        var off = 0;
        var maxD = 0;
        var maxE = 0;
        var dcList = [];
        var ecList = [];
        for (i = 0; i < blocks.length; i++) {
            var blk = blocks[i];
            var dcArr = codewords.slice(off, off + blk.data);
            off += blk.data;
            var ecArr = qrPolyMod(dcArr, blk.total - blk.data);
            dcList.push(dcArr);
            ecList.push(ecArr);
            if (dcArr.length > maxD) { maxD = dcArr.length; }
            if (ecArr.length > maxE) { maxE = ecArr.length; }
        }

        var finalBytes = [];
        for (i = 0; i < maxD; i++) {
            for (j = 0; j < dcList.length; j++) {
                if (i < dcList[j].length) { finalBytes.push(dcList[j][i]); }
            }
        }
        for (i = 0; i < maxE; i++) {
            for (j = 0; j < ecList.length; j++) {
                if (i < ecList[j].length) { finalBytes.push(ecList[j][i]); }
            }
        }

        var dir = -1;
        var row = N - 1;
        var byteIdx = 0;
        var bitIdx = 7;
        for (var col = N - 1; col > 0; col -= 2) {
            if (col === 6) { col--; }
            while (true) {
                for (var c = 0; c < 2; c++) {
                    if (m[row][col - c] === null) {
                        var dark = false;
                        if (byteIdx < finalBytes.length) {
                            dark = ((finalBytes[byteIdx] >>> bitIdx) & 1) === 1;
                        }
                        if (((row + (col - c)) % 2) === 0) { dark = !dark; }
                        m[row][col - c] = dark;
                        bitIdx--;
                        if (bitIdx < 0) { byteIdx++; bitIdx = 7; }
                    }
                }
                row += dir;
                if (row < 0 || row >= N) { row -= dir; dir = -dir; break; }
            }
        }

        var pad = 2;
        var size = N + pad * 2;
        var paths = [];
        for (i = 0; i < N; i++) {
            for (j = 0; j < N; j++) {
                if (m[i][j]) {
                    paths.push('M' + (j + pad) + ',' + (i + pad) + 'h1v1h-1z');
                }
            }
        }
        return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + size + ' ' + size + '" shape-rendering="crispEdges" aria-label="UPI Payment QR Code">' +
            '<rect width="' + size + '" height="' + size + '" fill="#ffffff"/>' +
            '<path d="' + paths.join('') + '" fill="#0b0e18"/>' +
            '</svg>';
    }

    function isRazorpayActiveFor(t) {
        if (!t || !window.UECAuth || typeof window.UECAuth.getPaymentConfig !== 'function') {
            return false;
        }
        var payCfg = window.UECAuth.getPaymentConfig() || {};
        var keyId = $.trim(payCfg.razorpayKeyId || '');
        var hasValidKey = Boolean(keyId && !/^(null|none|undefined)$/i.test(keyId));
        return Boolean(payCfg.razorpayEnabled && hasValidKey && parseEntryFeePaise(t.entryFee) >= 100);
    }

    function isUpiScannerActiveFor(t) {
        if (!t || !latestSiteSettings || isRazorpayActiveFor(t)) {
            return false;
        }
        return Boolean(
            latestSiteSettings.upiScannerEnabled &&
            $.trim(latestSiteSettings.upiId || '') &&
            parseEntryFeePaise(t.entryFee) >= 100
        );
    }

    function buildUpiPaymentInfo(t) {
        var upiId = $.trim((latestSiteSettings && latestSiteSettings.upiId) || '');
        var payee = $.trim((latestSiteSettings && latestSiteSettings.upiPayeeName) || 'Unite Esports Community');
        var feePaise = parseEntryFeePaise(t && t.entryFee);
        var amountStr = (feePaise / 100).toFixed(2);
        var note = ('UEC ' + ((t && t.title) || 'Tournament')).replace(/[^a-zA-Z0-9 ._-]/g, '').slice(0, 40) || 'UEC Entry';
        var upiUrl = 'upi://pay?pa=' + encodeURIComponent(upiId) +
            '&pn=' + encodeURIComponent(payee) +
            '&am=' + encodeURIComponent(amountStr) +
            '&cu=INR&tn=' + encodeURIComponent(note);
        return { upiId: upiId, payee: payee, feePaise: feePaise, amountStr: amountStr, upiUrl: upiUrl };
    }

    function submitRegistrationPayload(tournamentId, payload, $btn, idleLabel) {
        return window.UECAuth.apiFetch('/api/tournaments/' + encodeURIComponent(tournamentId) + '/register', {
            method: 'POST',
            body: JSON.stringify(payload)
        })
            .then(function (r) {
                return r.json().then(function (body) {
                    if (!r.ok) {
                        throw new Error((body && body.detail) || 'Registration failed.');
                    }
                    return body;
                });
            })
            .then(function (data) {
                if (data && data.registration) {
                    myRegistrationsByTournament[String(data.registration.tournamentId)] = data.registration;
                    cachedTournaments = cachedTournaments.map(function (item) {
                        if (String(item.id) === String(data.registration.tournamentId)) {
                            item.registrationCount = Number(item.registrationCount || 0) + 1;
                        }
                        return item;
                    });
                    renderAllTournaments(true);
                    renderRegistrationModalBody();
                    var okText = data.registration.status === 'Approved'
                        ? 'Payment verified and squad slot confirmed.'
                        : 'Squad entry submitted and queued as Pending admin approval.';
                    $('#uecRegModalFeedback').addClass('is-success').text(okText).show();
                }
            })
            .catch(function (err) {
                $('#uecRegModalFeedback')
                    .addClass('is-error')
                    .text((err && err.message) || 'Could not submit registration.')
                    .show();
            })
            .finally(function () {
                setRazorpayWaitingState(false);
                $btn.prop('disabled', false).text(idleLabel);
            });
    }

    var isRazorpayAwaitingAck = false;

    function setRazorpayWaitingState(waiting) {
        isRazorpayAwaitingAck = Boolean(waiting);
        $('#uecRegModalBackdrop .uec-reg-cancel-btn, #uecRegModalBackdrop .uec-reg-modal-close')
            .toggle(!isRazorpayAwaitingAck);
    }

    function releaseSlotHold(tournamentId) {
        if (!window.UECAuth || typeof window.UECAuth.apiFetch !== 'function') {
            return;
        }
        window.UECAuth.apiFetch('/api/tournaments/' + encodeURIComponent(tournamentId) + '/razorpay-hold', {
            method: 'DELETE'
        }).catch(function () { });
    }

    function startRazorpayCheckout(t, payload, $btn, idleLabel) {
        var $feedback = $('#uecRegModalFeedback');
        setRazorpayWaitingState(true);
        Promise.all([
            window.UECAuth.ensureRazorpay(),
            window.UECAuth.apiFetch('/api/tournaments/' + encodeURIComponent(t.id) + '/razorpay-order', {
                method: 'POST',
                body: JSON.stringify(payload)
            }).then(function (r) {
                return r.json().then(function (body) {
                    if (!r.ok) {
                        throw new Error((body && body.detail) || 'Could not start payment.');
                    }
                    return body;
                });
            })
        ])
            .then(function (results) {
                var order = results[1];
                if (order.free) {
                    return submitRegistrationPayload(t.id, payload, $btn, idleLabel);
                }
                var user = (window.UECAuth.getUser && window.UECAuth.getUser()) || {};
                var rzp = new window.Razorpay({
                    key: order.keyId,
                    amount: order.amountPaise,
                    currency: order.currency || 'INR',
                    name: 'UNITE ESPORTS COMMUNITY',
                    description: order.tournamentTitle || t.title || 'Tournament Entry',
                    order_id: order.orderId,
                    prefill: {
                        name: payload.captainIgn || user.name || '',
                        email: user.email || '',
                        contact: payload.contact || ''
                    },
                    theme: { color: '#dc2626' },
                    handler: function (resp) {
                        $btn.prop('disabled', true).text('Verifying...');
                        var verifiedPayload = Object.assign({}, payload, {
                            razorpayOrderId: resp.razorpay_order_id || '',
                            razorpayPaymentId: resp.razorpay_payment_id || '',
                            razorpaySignature: resp.razorpay_signature || ''
                        });
                        submitRegistrationPayload(t.id, verifiedPayload, $btn, idleLabel);
                    },
                    modal: {
                        ondismiss: function () {
                            releaseSlotHold(t.id);
                            setRazorpayWaitingState(false);
                            $btn.prop('disabled', false).text(idleLabel);
                        }
                    }
                });
                rzp.on('payment.failed', function (evt) {
                    releaseSlotHold(t.id);
                    var msg = (evt && evt.error && evt.error.description) || 'Payment failed or was cancelled.';
                    $feedback.addClass('is-error').text(msg).show();
                    setRazorpayWaitingState(false);
                    $btn.prop('disabled', false).text(idleLabel);
                });
                rzp.open();
            })
            .catch(function (err) {
                $feedback
                    .addClass('is-error')
                    .text((err && err.message) || 'Payment initialization failed.')
                    .show();
                setRazorpayWaitingState(false);
                $btn.prop('disabled', false).text(idleLabel);
            });
    }

    function ensureRegistrationModal() {
        var $backdrop = $('#uecRegModalBackdrop');
        if ($backdrop.length) {
            return $backdrop;
        }
        var qrPlaceholderSvg =
            '<svg width="64" height="64" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
            '<rect x="3" y="3" width="7" height="7" rx="1"></rect>' +
            '<rect x="14" y="3" width="7" height="7" rx="1"></rect>' +
            '<rect x="3" y="14" width="7" height="7" rx="1"></rect>' +
            '<path d="M14 14h3v3h-3zM18 18h3v3h-3zM14 20h2M20 14v2"></path>' +
            '</svg>';

        $backdrop = $(
            '<div id="uecRegModalBackdrop" class="uec-reg-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="uecRegModalTitle">' +
            '  <div class="uec-reg-modal">' +
            '    <div class="uec-reg-modal-head">' +
            '      <div>' +
            '        <div class="uec-reg-modal-kicker" id="uecRegModalKicker">UEC · TOURNAMENT ENTRY</div>' +
            '        <h3 id="uecRegModalTitle">Tournament Registration</h3>' +
            '        <div class="uec-reg-head-meta" id="uecRegModalMeta"></div>' +
            '      </div>' +
            '      <button type="button" id="uecTicketPdfBtn" class="uec-ticket-pdf-btn" title="Download PDF" aria-label="Download ticket as PDF">' +
            '        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
            '          <path d="M12 4v11"></path>' +
            '          <path d="M7.5 10.5 12 15l4.5-4.5"></path>' +
            '          <path d="M5 19h14"></path>' +
            '        </svg>' +
            '      </button>' +
            '      <button type="button" class="uec-reg-modal-close" aria-label="Close registration modal">&times;</button>' +
            '    </div>' +
            '    <div class="uec-reg-modal-body">' +
            '      <div id="uecRegModalFeedback" class="uec-reg-feedback" style="display: none;"></div>' +
            '      <div id="uecRegAuthPrompt" style="display: none;">' +
            '        <p style="color: #9aa0ad; font-size: 13.5px; line-height: 1.6; margin-bottom: 16px;">Sign in with Google to verify your captain profile and register your squad.</p>' +
            '        <div class="uec-reg-actions">' +
            '          <button type="button" class="uec-reg-btn-secondary uec-reg-cancel-btn">Cancel</button>' +
            '          <button type="button" id="uecRegGoogleBtn" class="uec-reg-btn-primary">Sign In with Google</button>' +
            '        </div>' +
            '      </div>' +
            '      <div id="uecRegExistingView" style="display: none;"></div>' +
            '      <form id="uecRegForm" novalidate style="display: none;">' +
            '        <div class="uec-reg-split">' +
            '          <div class="uec-reg-form-col">' +
            '            <div class="mb-3">' +
            '              <label class="uec-reg-label" for="uecRegTeamName">Team / Squad Name <span>*</span></label>' +
            '              <input type="text" id="uecRegTeamName" class="uec-reg-input" maxlength="60" placeholder="Enter your squad name">' +
            '            </div>' +
            '            <div class="row">' +
            '              <div class="col-sm-6 mb-3">' +
            '                <label class="uec-reg-label" for="uecRegCaptainIgn">Captain IGN <span>*</span></label>' +
            '                <input type="text" id="uecRegCaptainIgn" class="uec-reg-input" maxlength="50" placeholder="In-game name">' +
            '              </div>' +
            '              <div class="col-sm-6 mb-3">' +
            '                <label class="uec-reg-label" for="uecRegInGameId">In-Game UID <span>*</span></label>' +
            '                <input type="text" id="uecRegInGameId" class="uec-reg-input" maxlength="50" placeholder="Numeric ID">' +
            '              </div>' +
            '            </div>' +
            '            <div class="mb-3">' +
            '              <label class="uec-reg-label" for="uecRegContact">WhatsApp Number <span>*</span></label>' +
            '              <input type="tel" id="uecRegContact" class="uec-reg-input" maxlength="80" placeholder="For custom room ID &amp; password">' +
            '            </div>' +
            '            <div class="mb-2">' +
            '              <button type="button" id="uecRegRosterToggle" class="uec-reg-roster-toggle">' +
            '                <span>+ Add Squad Teammates (Optional)</span>' +
            '              </button>' +
            '              <div id="uecRegRosterFields" class="uec-reg-roster-grid" style="display: none;">' +
            '                <input type="text" id="uecRegP2" class="uec-reg-input" maxlength="75" placeholder="Player 2 IGN">' +
            '                <input type="text" id="uecRegP3" class="uec-reg-input" maxlength="75" placeholder="Player 3 IGN">' +
            '                <input type="text" id="uecRegP4" class="uec-reg-input" maxlength="75" placeholder="Player 4 IGN">' +
            '              </div>' +
            '            </div>' +
            '          </div>' +
            '          <aside class="uec-reg-qr-side">' +
            '            <div class="uec-reg-qr-side-title" id="uecRegQrHeading">SCAN QR</div>' +
            '            <div class="uec-reg-qr-box" id="uecRegQrBox">' + qrPlaceholderSvg + '<span>QR CODE</span></div>' +
            '            <div id="uecRegUpiMeta" class="uec-upi-meta" style="display: none;"></div>' +
            '            <input type="text" id="uecRegPaymentRef" class="uec-reg-input" maxlength="80" placeholder="UTR / Ref ID (optional)">' +
            '          </aside>' +
            '        </div>' +
            '        <div class="uec-reg-actions">' +
            '          <button type="button" class="uec-reg-btn-secondary uec-reg-cancel-btn">Cancel</button>' +
            '          <button type="submit" id="uecRegSubmitBtn" class="uec-reg-btn-primary">Confirm Registration</button>' +
            '        </div>' +
            '        <div style="text-align: center; font-size: 11px; color: #8b94a7; margin-top: 8px;">' +
            '          By registering, you agree to our <a href="terms.html" target="_blank" style="color:#fca5a5;">Terms</a> &amp; <a href="refund-policy.html" target="_blank" style="color:#fca5a5;">Refund Policy</a>.' +
            '        </div>' +
            '        <div id="uecRegRazorpayPowered" class="uec-reg-rzp-powered" style="display: none;">' +
            '          <span>Secured by</span>' +
            '          <svg viewBox="0 0 112 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-label="Razorpay">' +
            '            <path d="M12.6 2L6.8 18.8h3.4l5.8-16.8h-3.4z" fill="#3395FF"/>' +
            '            <path d="M7.8 9.2L2 22h4.2l4.4-12.8H7.8z" fill="#072654"/>' +
            '            <path d="M10.4 9.2L6.2 22h4l5.2-12.8h-5z" fill="#3395FF" opacity="0.85"/>' +
            '            <text x="22" y="17" fill="#cbd5e1" font-family="Poppins, sans-serif" font-size="13.5" font-weight="700" letter-spacing="-0.2">Razorpay</text>' +
            '          </svg>' +
            '        </div>' +
            '      </form>' +
            '    </div>' +
            '  </div>' +
            '</div>'
        );

        $('body').append($backdrop);

        $backdrop.on('click', function (e) {
            if (e.target === $backdrop[0]) {
                closeRegistrationModal();
            }
        });
        $backdrop.find('.uec-reg-modal-close, .uec-reg-cancel-btn').on('click', closeRegistrationModal);
        $(document).on('keydown.uecRegModal', function (e) {
            if (e.key === 'Escape' && $backdrop.hasClass('is-open')) {
                closeRegistrationModal();
            }
        });

        $backdrop.find('#uecRegRosterToggle').on('click', function () {
            var $fields = $('#uecRegRosterFields');
            var open = $fields.is(':visible');
            $fields.toggle(!open);
            $(this).find('span').text(open ? '+ Add Squad Teammates (Optional)' : '− Hide Squad Teammates');
        });

        $backdrop.find('#uecRegForm').on('input', '.uec-reg-input', function () {
            $(this).removeClass('is-invalid');
        });

        $backdrop.find('#uecRegGoogleBtn').on('click', function () {
            if (window.UECAuth && typeof window.UECAuth.signInWithGoogle === 'function') {
                window.UECAuth.signInWithGoogle();
            }
        });

        $backdrop.find('#uecRegForm').on('submit', function (e) {
            e.preventDefault();
            if (!activeModalTournamentId) {
                return;
            }
            var $feedback = $('#uecRegModalFeedback').hide().removeClass('is-error is-success');
            $('#uecRegForm .uec-reg-input').removeClass('is-invalid');

            var requiredFields = [
                { id: '#uecRegTeamName', label: 'Team / Squad Name' },
                { id: '#uecRegCaptainIgn', label: 'Captain IGN' },
                { id: '#uecRegInGameId', label: 'In-Game UID' },
                { id: '#uecRegContact', label: 'WhatsApp Number' }
            ];
            var missing = [];
            requiredFields.forEach(function (f) {
                if (!$.trim($(f.id).val())) {
                    $(f.id).addClass('is-invalid');
                    missing.push(f.label);
                }
            });
            if (missing.length) {
                $feedback
                    .addClass('is-error')
                    .text('Please enter: ' + missing.join(', ') + '.')
                    .show();
                $(requiredFields.filter(function (f) { return $(f.id).hasClass('is-invalid'); })[0].id).trigger('focus');
                return;
            }

            var t = findTournamentById(activeModalTournamentId);
            var useRazorpay = isRazorpayActiveFor(t);
            var useUpi = !useRazorpay && isUpiScannerActiveFor(t);
            var utrVal = $.trim($('#uecRegPaymentRef').val());
            if (useUpi && !utrVal) {
                $('#uecRegPaymentRef').addClass('is-invalid').trigger('focus');
                $feedback.addClass('is-error').text('Scan the UPI QR code and enter your UTR / Transaction Ref ID.').show();
                return;
            }
            var idleLabel = useRazorpay
                ? ('Pay ' + formatRupees(parseEntryFeePaise(t.entryFee)) + ' & Register')
                : 'Confirm Registration';
            var $btn = $('#uecRegSubmitBtn').prop('disabled', true).text(useRazorpay ? 'Opening Razorpay...' : 'Registering...');
            var teammates = ['#uecRegP2', '#uecRegP3', '#uecRegP4']
                .map(function (sel) { return $.trim($(sel).val()); })
                .filter(Boolean)
                .join(', ');

            var payload = {
                teamName: $.trim($('#uecRegTeamName').val()),
                captainIgn: $.trim($('#uecRegCaptainIgn').val()),
                inGameId: $.trim($('#uecRegInGameId').val()),
                contact: $.trim($('#uecRegContact').val()),
                paymentRef: $.trim($('#uecRegPaymentRef').val()),
                squadPlayers: teammates.slice(0, 240)
            };

            if (useRazorpay) {
                startRazorpayCheckout(t, payload, $btn, idleLabel);
            } else {
                submitRegistrationPayload(activeModalTournamentId, payload, $btn, idleLabel);
            }
        });

        return $backdrop;
    }

    function closeRegistrationModal() {
        if (isRazorpayAwaitingAck) {
            return;
        }
        activeModalTournamentId = null;
        $('#uecRegModalBackdrop').removeClass('is-open');
    }

    function findTournamentById(tid) {
        var found = null;
        cachedTournaments.forEach(function (t) {
            if (String(t.id) === String(tid)) {
                found = t;
            }
        });
        return found;
    }

    function renderRegistrationModalBody() {
        var t = findTournamentById(activeModalTournamentId);
        if (!t) {
            return;
        }

        $('#uecRegModalKicker').text((t.game || 'UEC') + ' · ' + (t.status || 'Open').toUpperCase());
        $('#uecRegModalTitle').text(t.title || 'Tournament Registration');
        var count = Number(t.registrationCount || 0);
        var max = Number(t.maxSlots || 0);
        var slotsText = max > 0 ? (count + ' / ' + max + ' Squads') : formatSlotsLabel(t);
        var $meta = $('#uecRegModalMeta').empty();
        if (t.prize) {
            $meta.append(
                $('<span>').append(document.createTextNode('Prize Pool: '), $('<strong>').text(t.prize)),
                $('<span>').addClass('uec-reg-head-sep').text('·')
            );
        }
        $meta.append(
            $('<span>').append(document.createTextNode('Timings: '), $('<strong>').text(t.schedule || 'TBA')),
            $('<span>').addClass('uec-reg-head-sep').text('·'),
            $('<span>').append(document.createTextNode('Event Pass: '), $('<strong>').text(t.entryFee || 'TBA')),
            $('<span>').addClass('uec-reg-head-sep').text('·'),
            $('<span>').text(slotsText)
        );
        $('#uecRegModalFeedback').hide().removeClass('is-error is-success').text('');

        var qrSrc = safeUrl(t.qrCodeUrl);
        var $qrBox = $('#uecRegQrBox');
        var $upiMeta = $('#uecRegUpiMeta').hide().empty();
        var useUpiScanner = isUpiScannerActiveFor(t);
        var useRazorpay = isRazorpayActiveFor(t);
        var feePaise = parseEntryFeePaise(t.entryFee);
        var showQrSide = useUpiScanner || (!useRazorpay && (qrSrc !== '#' || feePaise > 0));
        var user = window.UECAuth && typeof window.UECAuth.getUser === 'function' ? window.UECAuth.getUser() : null;
        var existing = myRegistrationsByTournament[String(t.id)] || null;

        var isTicket = Boolean(user && existing);
        $('.uec-reg-modal')
            .toggleClass('is-ticket', isTicket)
            .toggleClass('is-compact', !isTicket && (!user || !showQrSide));

        if (useRazorpay) {
            $('#uecRegPaymentRef').hide().val('');
            $('#uecRegRazorpayPowered').show();
            $('#uecRegSubmitBtn').text('Pay ' + formatRupees(feePaise) + ' & Register');
        } else if (showQrSide) {
            $('#uecRegRazorpayPowered').hide();
            $qrBox.empty().removeClass('has-img');
            $('#uecRegPaymentRef')
                .attr('placeholder', useUpiScanner ? 'Enter UTR / Ref ID *' : 'UTR / Ref ID (optional)')
                .show();
            $('#uecRegSubmitBtn').text('Confirm Registration');
            if (useUpiScanner) {
                var upiInfo = buildUpiPaymentInfo(t);
                var qrSvg = generateQrSvg(upiInfo.upiUrl);
                $('#uecRegQrHeading').text('SCAN & PAY · ' + formatRupees(upiInfo.feePaise));
                $qrBox.addClass('has-img').html(qrSvg);
                $upiMeta.append(
                    $('<a>').addClass('uec-upi-app-link').attr('href', upiInfo.upiUrl).text('Pay ' + formatRupees(upiInfo.feePaise) + ' via UPI App')
                ).show();
            } else if (qrSrc !== '#') {
                $('#uecRegQrHeading').text(t.entryFee ? ('SCAN QR · ' + t.entryFee) : 'SCAN QR');
                $qrBox.addClass('has-img').append(
                    $('<img>').attr({ src: qrSrc, alt: 'Tournament Payment QR Code' })
                );
            } else {
                $('#uecRegQrHeading').text(t.entryFee ? ('SCAN QR · ' + t.entryFee) : 'SCAN QR');
                $qrBox.html(
                    '<svg width="68" height="68" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
                    '<rect x="3" y="3" width="7" height="7" rx="1"></rect>' +
                    '<rect x="14" y="3" width="7" height="7" rx="1"></rect>' +
                    '<rect x="3" y="14" width="7" height="7" rx="1"></rect>' +
                    '<path d="M14 14h3v3h-3zM18 18h3v3h-3zM14 20h2M20 14v2"></path>' +
                    '</svg><span>QR CODE</span>'
                );
            }
        } else {
            $('#uecRegRazorpayPowered').hide();
            $('#uecRegPaymentRef').hide().val('');
            $('#uecRegSubmitBtn').text('Confirm Registration');
        }

        $('#uecRegAuthPrompt').hide();
        $('#uecRegExistingView').hide().empty();
        $('#uecRegForm').hide();

        if (!user) {
            $('#uecRegAuthPrompt').show();
            return;
        }

        if (existing) {
            var payId = existing.razorpayPaymentId || existing.paymentRef || existing.id || 'UEC-PASS';
            var ticketSeed = String(payId + '|' + (existing.teamName || '') + '|' + (t.id || ''));
            var hash = 2166136261;
            for (var hi = 0; hi < ticketSeed.length; hi++) {
                hash ^= ticketSeed.charCodeAt(hi);
                hash = Math.imul(hash, 16777619);
            }
            var serialNum = String((hash >>> 0) % 1000000);
            while (serialNum.length < 6) {
                serialNum = '0' + serialNum;
            }
            var gameShort = (t.game || 'UEC').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 4) || 'UEC';
            var serialCode = 'UEC-' + gameShort + '-' + serialNum;

            var barSpecs = [];
            var barsSvg = '<svg class="uec-ticket-barcode" viewBox="0 0 260 34" preserveAspectRatio="none" aria-hidden="true">';
            var bx = 2;
            var seedBits = (hash >>> 0);
            while (bx < 254) {
                seedBits = (Math.imul(seedBits ^ (bx + 17), 1664525) + 1013904223) >>> 0;
                var bw = (seedBits % 4) + 1;
                var gap = ((seedBits >> 3) % 3) + 2;
                if (bx + bw > 258) {
                    bw = 258 - bx;
                }
                if (bw > 0) {
                    barSpecs.push([bx, bw]);
                    barsSvg += '<rect x="' + bx + '" y="0" width="' + bw + '" height="34" fill="#fdfdfd"></rect>';
                }
                bx += bw + gap;
            }
            barsSvg += '</svg>';

            function makePassCell(label, value, isFull) {
                return $('<div>').addClass('uec-min-cell' + (isFull ? ' is-full' : '')).append(
                    $('<span>').addClass('uec-min-lbl').text(label),
                    $('<strong>').addClass('uec-min-val').text(value)
                );
            }

            var statusText = existing.status || 'Pending';
            var isFreeFire = /free\s*fire|ff/i.test(t.game || '');
            var gamePhotoSrc = isFreeFire ? 'galleryimges/free%20fire/ff.jpg' : 'galleryimges/bgmi/bgmi3.jpg';

            var subParts = [];
            if (t.schedule) {
                subParts.push(t.schedule);
            }
            if (t.prize) {
                subParts.push('Prize ' + t.prize);
            }
            subParts.push('Entry ' + (t.entryFee || 'Free'));
            subParts.push(statusText);

            function formatReleaseTime(ms) {
                var d = new Date(Number(ms || 0));
                if (isNaN(d.getTime())) {
                    return '';
                }
                return d.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
            }

            var roomCreds = existing.roomCredentials || null;
            var roomPending = existing.roomReleasePending || null;

            var $grid = $('<div>').addClass('uec-min-grid').append(
                makePassCell('Team', existing.teamName || '—'),
                makePassCell('Captain IGN', (existing.captainIgn || '—') + (existing.inGameId ? ' · ' + existing.inGameId : '')),
                makePassCell('WhatsApp', existing.contact || '—'),
                makePassCell('Payment ID', payId)
            );
            if (roomCreds && roomCreds.roomId) {
                $grid.append(
                    $('<div>').addClass('uec-min-cell is-room').append(
                        $('<span>').addClass('uec-min-lbl is-room').text('Room ID'),
                        $('<strong>').addClass('uec-min-val').text(roomCreds.roomId)
                    ),
                    $('<div>').addClass('uec-min-cell is-room').append(
                        $('<span>').addClass('uec-min-lbl is-room').text('Password'),
                        $('<strong>').addClass('uec-min-val').text(roomCreds.roomPassword || '—')
                    )
                );
            } else if (roomPending && roomPending.releaseAt) {
                $grid.append(
                    makePassCell('Room Details', 'Unlocks ' + formatReleaseTime(roomPending.releaseAt), true)
                );
            }
            if (existing.squadPlayers) {
                $grid.append(makePassCell('Teammates', existing.squadPlayers, true));
            }

            var $topHalf = $('<div>').addClass('uec-min-top').append(
                $('<div>').addClass('uec-min-head').append(
                    $('<div>').addClass('uec-min-brand').append(
                        $('<img>').addClass('uec-min-logo').attr({ src: 'img/uec-icon.png', alt: 'UEC' }),
                        $('<span>').text('UNITE ESPORTS')
                    ),
                    $('<span>').addClass('uec-min-head-id').text('#UEC-' + serialNum)
                ),
                $('<div>').addClass('uec-min-photo-wrap').append(
                    $('<img>').addClass('uec-min-photo').attr({ src: gamePhotoSrc, alt: t.game || 'Game artwork' })
                ),
                $('<div>').addClass('uec-min-hero').append(
                    $('<div>').addClass('uec-min-kicker').text((t.game || 'UEC').toUpperCase() + ' · OFFICIAL PASS'),
                    $('<h4>').addClass('uec-min-title').text(t.title || 'Tournament'),
                    $('<div>').addClass('uec-min-sub').text(subParts.join(' · '))
                ),
                $grid
            );

            var $stub = $('<div>').addClass('uec-min-stub').append(
                $('<div>').addClass('uec-min-stub-top').append(
                    $('<span>').addClass('uec-min-badge').text('E-TICKET'),
                    $('<span>').addClass('uec-min-url').text('www.uec.pages.dev')
                ),
                $('<div>').addClass('uec-min-barcode-wrap').html(barsSvg),
                $('<div>').addClass('uec-min-serial').text(serialCode)
            );

            var $ticketCard = $('<div>').addClass('uec-eticket').append(
                $topHalf,
                $('<div>').addClass('uec-ticket-divider'),
                $stub
            );

            function downloadTicketPdf() {
                var $btn = $('#uecTicketPdfBtn');
                $btn.prop('disabled', true);

                function loadImgSafe(src) {
                    return new Promise(function (resolve) {
                        var img = new Image();
                        img.onload = function () { resolve(img); };
                        img.onerror = function () { resolve(null); };
                        img.src = src;
                    });
                }

                Promise.all([
                    loadImgSafe('img/uec-icon.png'),
                    loadImgSafe(gamePhotoSrc)
                ]).then(function (imgs) {
                    var logoImg = imgs[0];
                    var photoImg = imgs[1];
                    var scale = 3;
                    var pad = 20;
                    var cardW = 380;
                    var innerX = pad + 22;
                    var innerW = cardW - 44;

                    var gridRows = [
                        { pair: [['TEAM', existing.teamName || '—'], ['CAPTAIN IGN', (existing.captainIgn || '—') + (existing.inGameId ? ' · ' + existing.inGameId : '')]] },
                        { pair: [['WHATSAPP', existing.contact || '—'], ['PAYMENT ID', payId]] }
                    ];
                    if (roomCreds && roomCreds.roomId) {
                        gridRows.push({
                            pair: [
                                ['ROOM ID', roomCreds.roomId, '#fc0002'],
                                ['PASSWORD', roomCreds.roomPassword || '—', '#fc0002']
                            ]
                        });
                    }
                    if (existing.squadPlayers) {
                        gridRows.push({ full: ['TEAMMATES', existing.squadPlayers] });
                    }

                    var measureCanvas = document.createElement('canvas');
                    var mctx = measureCanvas.getContext('2d');
                    function wrapLines(ctx, text, font, maxW) {
                        ctx.font = font;
                        var words = String(text || '').split(/\s+/);
                        var lines = [];
                        var line = '';
                        for (var wi = 0; wi < words.length; wi++) {
                            var test = line ? (line + ' ' + words[wi]) : words[wi];
                            if (ctx.measureText(test).width > maxW && line) {
                                lines.push(line);
                                line = words[wi];
                            } else {
                                line = test;
                            }
                        }
                        if (line) {
                            lines.push(line);
                        }
                        return lines.length ? lines : [''];
                    }

                    var titleLines = wrapLines(mctx, t.title || 'Tournament', '700 23px Poppins, Arial, sans-serif', innerW);
                    var subLines = wrapLines(mctx, subParts.join(' · '), '500 11.5px Poppins, Arial, sans-serif', innerW);
                    var colW = (innerW - 16) / 2;
                    var totalGridH = 0;
                    for (var gi = 0; gi < gridRows.length; gi++) {
                        var gr = gridRows[gi];
                        if (gr.pair) {
                            gr.h = 16 + Math.max(
                                wrapLines(mctx, gr.pair[0][1], '600 13px Poppins, Arial, sans-serif', colW).length,
                                wrapLines(mctx, gr.pair[1][1], '600 13px Poppins, Arial, sans-serif', colW).length
                            ) * 17;
                        } else {
                            gr.h = 16 + wrapLines(mctx, gr.full[1], '600 13px Poppins, Arial, sans-serif', innerW).length * 17;
                        }
                        totalGridH += gr.h + (gi < gridRows.length - 1 ? 12 : 0);
                    }

                    var topHalfH = 20 + 34 + 12 + 102 + 12 + 16 + (titleLines.length * 26) + (subLines.length * 16) + 14 + 14 + totalGridH + 18;
                    var dividerY = pad + topHalfH;
                    var stubH = 114;
                    var cardH = topHalfH + 2 + stubH;
                    var totalW = cardW + pad * 2;
                    var totalH = cardH + pad * 2;

                    var canvas = document.createElement('canvas');
                    canvas.width = totalW * scale;
                    canvas.height = totalH * scale;
                    var ctx = canvas.getContext('2d');
                    ctx.scale(scale, scale);

                    // Backdrop
                    ctx.fillStyle = '#06080f';
                    ctx.fillRect(0, 0, totalW, totalH);

                    function roundRectPath(x, y, w, h, r) {
                        ctx.beginPath();
                        ctx.moveTo(x + r, y);
                        ctx.arcTo(x + w, y, x + w, y + h, r);
                        ctx.arcTo(x + w, y + h, x, y + h, r);
                        ctx.arcTo(x, y + h, x, y, r);
                        ctx.arcTo(x, y, x + w, y, r);
                        ctx.closePath();
                    }

                    // Card body + perforated side notches punched with backdrop color
                    ctx.save();
                    roundRectPath(pad, pad, cardW, cardH, 12);
                    ctx.fillStyle = '#0b0e15';
                    ctx.fill();
                    ctx.strokeStyle = 'rgba(255, 255, 255, 0.14)';
                    ctx.lineWidth = 1;
                    ctx.stroke();
                    ctx.clip();

                    // Header
                    var hy = pad + 20;
                    if (logoImg) {
                        var lw = 20;
                        var lh = lw * (logoImg.height / logoImg.width);
                        ctx.drawImage(logoImg, innerX, hy + (22 - lh) / 2, lw, lh);
                    }
                    ctx.fillStyle = '#fdfdfd';
                    ctx.font = '700 11px Poppins, Arial, sans-serif';
                    ctx.textAlign = 'left';
                    ctx.textBaseline = 'middle';
                    ctx.fillText('UNITE ESPORTS', innerX + 28, hy + 11);

                    ctx.fillStyle = '#7d8699';
                    ctx.font = '600 10.5px Poppins, Arial, sans-serif';
                    ctx.textAlign = 'right';
                    ctx.fillText('#UEC-' + serialNum, innerX + innerW, hy + 11);

                    ctx.strokeStyle = 'rgba(255, 255, 255, 0.08)';
                    ctx.beginPath();
                    ctx.moveTo(innerX, hy + 34);
                    ctx.lineTo(innerX + innerW, hy + 34);
                    ctx.stroke();

                    // Game Photo Banner
                    var py = hy + 46;
                    var ph = 102;
                    ctx.save();
                    roundRectPath(innerX, py, innerW, ph, 8);
                    ctx.clip();
                    if (photoImg) {
                        var scaleFit = Math.max(innerW / photoImg.width, ph / photoImg.height);
                        var dw = photoImg.width * scaleFit;
                        var dh = photoImg.height * scaleFit;
                        ctx.drawImage(photoImg, innerX + (innerW - dw) / 2, py + (ph - dh) * 0.22, dw, dh);
                    } else {
                        ctx.fillStyle = '#141926';
                        ctx.fillRect(innerX, py, innerW, ph);
                    }
                    var grad = ctx.createLinearGradient(0, py + ph * 0.5, 0, py + ph);
                    grad.addColorStop(0, 'rgba(11, 14, 21, 0)');
                    grad.addColorStop(1, 'rgba(11, 14, 21, 0.72)');
                    ctx.fillStyle = grad;
                    ctx.fillRect(innerX, py, innerW, ph);
                    ctx.restore();

                    ctx.save();
                    roundRectPath(innerX, py, innerW, ph, 8);
                    ctx.strokeStyle = 'rgba(255, 255, 255, 0.1)';
                    ctx.lineWidth = 1;
                    ctx.stroke();
                    ctx.restore();

                    // Centered Hero Title
                    var curY = py + ph + 16;
                    ctx.textAlign = 'center';
                    ctx.fillStyle = '#fc0002';
                    ctx.font = '700 10.5px Poppins, Arial, sans-serif';
                    ctx.fillText((t.game || 'UEC').toUpperCase() + ' · OFFICIAL PASS', cardW / 2 + pad, curY);
                    curY += 16;

                    ctx.fillStyle = '#fdfdfd';
                    ctx.font = '700 23px Poppins, Arial, sans-serif';
                    titleLines.forEach(function (tl) {
                        ctx.fillText(tl, cardW / 2 + pad, curY + 10);
                        curY += 26;
                    });

                    ctx.fillStyle = '#8b94a7';
                    ctx.font = '500 11.5px Poppins, Arial, sans-serif';
                    subLines.forEach(function (sl) {
                        ctx.fillText(sl, cardW / 2 + pad, curY + 6);
                        curY += 16;
                    });

                    curY += 10;
                    ctx.strokeStyle = 'rgba(255, 255, 255, 0.08)';
                    ctx.beginPath();
                    ctx.moveTo(innerX, curY);
                    ctx.lineTo(innerX + innerW, curY);
                    ctx.stroke();
                    curY += 16;

                    // Dynamic 2-column & optional full-width rows
                    function drawCell(cx, cy, label, value, w, labelColor) {
                        ctx.textAlign = 'center';
                        ctx.fillStyle = labelColor || '#7d8699';
                        ctx.font = (labelColor ? '700 ' : '500 ') + '10px Poppins, Arial, sans-serif';
                        ctx.fillText(label, cx, cy + 5);
                        ctx.fillStyle = '#fdfdfd';
                        ctx.font = '600 13px Poppins, Arial, sans-serif';
                        var vLines = wrapLines(ctx, value, ctx.font, w);
                        for (var li = 0; li < vLines.length; li++) {
                            ctx.fillText(vLines[li], cx, cy + 21 + li * 17);
                        }
                    }

                    var c1X = innerX + colW / 2;
                    var c2X = innerX + colW + 16 + colW / 2;
                    for (var ri = 0; ri < gridRows.length; ri++) {
                        var rowObj = gridRows[ri];
                        if (rowObj.pair) {
                            drawCell(c1X, curY, rowObj.pair[0][0], rowObj.pair[0][1], colW, rowObj.pair[0][2]);
                            drawCell(c2X, curY, rowObj.pair[1][0], rowObj.pair[1][1], colW, rowObj.pair[1][2]);
                        } else {
                            drawCell(pad + cardW / 2, curY, rowObj.full[0], rowObj.full[1], innerW, rowObj.full[2]);
                        }
                        curY += rowObj.h + (ri < gridRows.length - 1 ? 12 : 0);
                    }

                    // Stub Section
                    var stubY = dividerY + 16;
                    ctx.save();
                    roundRectPath(innerX, stubY, 72, 22, 3);
                    ctx.fillStyle = '#fc0002';
                    ctx.fill();
                    ctx.restore();

                    ctx.fillStyle = '#fdfdfd';
                    ctx.font = '700 10px Poppins, Arial, sans-serif';
                    ctx.textAlign = 'center';
                    ctx.fillText('E-TICKET', innerX + 36, stubY + 11.5);

                    ctx.fillStyle = '#7d8699';
                    ctx.font = '500 10.5px Poppins, Arial, sans-serif';
                    ctx.textAlign = 'right';
                    ctx.fillText('www.uec.pages.dev', innerX + innerW, stubY + 11.5);

                    // Barcode
                    var bcY = stubY + 34;
                    var bcScaleX = innerW / 260;
                    ctx.fillStyle = 'rgba(253, 253, 253, 0.92)';
                    for (var bi = 0; bi < barSpecs.length; bi++) {
                        ctx.fillRect(innerX + barSpecs[bi][0] * bcScaleX, bcY, barSpecs[bi][1] * bcScaleX, 32);
                    }

                    ctx.fillStyle = '#8b94a7';
                    ctx.font = '600 10px Poppins, Arial, sans-serif';
                    ctx.textAlign = 'center';
                    ctx.fillText(serialCode.split('').join(' '), pad + cardW / 2, bcY + 46);
                    ctx.restore();

                    // Dashed tear line & side notches
                    ctx.save();
                    ctx.strokeStyle = 'rgba(255, 255, 255, 0.22)';
                    ctx.lineWidth = 1.5;
                    ctx.setLineDash([5, 5]);
                    ctx.beginPath();
                    ctx.moveTo(pad + 12, dividerY + 1);
                    ctx.lineTo(pad + cardW - 12, dividerY + 1);
                    ctx.stroke();
                    ctx.restore();

                    ctx.fillStyle = '#06080f';
                    ctx.beginPath();
                    ctx.arc(pad, dividerY + 1, 10, -Math.PI / 2, Math.PI / 2);
                    ctx.fill();
                    ctx.beginPath();
                    ctx.arc(pad + cardW, dividerY + 1, 10, Math.PI / 2, -Math.PI / 2);
                    ctx.fill();

                    // Wrap JPEG in pure-JS single-page PDF
                    var jpegDataUrl = canvas.toDataURL('image/jpeg', 0.96);
                    var b64 = jpegDataUrl.split(',')[1] || '';
                    var raw = window.atob(b64);
                    var jpegBytes = new Uint8Array(raw.length);
                    for (var ri = 0; ri < raw.length; ri++) {
                        jpegBytes[ri] = raw.charCodeAt(ri);
                    }
                    function toBytes(str) {
                        var arr = new Uint8Array(str.length);
                        for (var si = 0; si < str.length; si++) {
                            arr[si] = str.charCodeAt(si) & 0xff;
                        }
                        return arr;
                    }
                    var pageW = totalW.toFixed(2);
                    var pageH = totalH.toFixed(2);
                    var streamCmd = 'q\n' + pageW + ' 0 0 ' + pageH + ' 0 0 cm\n/Im0 Do\nQ\n';
                    var parts = [];
                    var offsets = [0];
                    var pos = 0;
                    function pushStr(s) {
                        var b = toBytes(s);
                        parts.push(b);
                        pos += b.length;
                    }
                    function startObj(id) {
                        offsets[id] = pos;
                        pushStr(id + ' 0 obj\n');
                    }
                    pushStr('%PDF-1.4\n%\xE2\xE3\xCF\xD3\n');
                    startObj(1); pushStr('<< /Type /Catalog /Pages 2 0 R >>\nendobj\n');
                    startObj(2); pushStr('<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n');
                    startObj(3); pushStr('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ' + pageW + ' ' + pageH + '] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>\nendobj\n');
                    startObj(4);
                    pushStr('<< /Type /XObject /Subtype /Image /Width ' + canvas.width + ' /Height ' + canvas.height + ' /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ' + jpegBytes.length + ' >>\nstream\n');
                    parts.push(jpegBytes);
                    pos += jpegBytes.length;
                    pushStr('\nendstream\nendobj\n');
                    startObj(5);
                    pushStr('<< /Length ' + streamCmd.length + ' >>\nstream\n' + streamCmd + 'endstream\nendobj\n');
                    var xrefPos = pos;
                    pushStr('xref\n0 6\n0000000000 65535 f \n');
                    for (var oi = 1; oi <= 5; oi++) {
                        var offStr = String(offsets[oi]);
                        while (offStr.length < 10) {
                            offStr = '0' + offStr;
                        }
                        pushStr(offStr + ' 00000 n \n');
                    }
                    pushStr('trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n' + xrefPos + '\n%%EOF\n');

                    var pdfBlob = new Blob(parts, { type: 'application/pdf' });
                    var url = URL.createObjectURL(pdfBlob);
                    var dl = document.createElement('a');
                    dl.href = url;
                    dl.download = serialCode + '.pdf';
                    document.body.appendChild(dl);
                    dl.click();
                    document.body.removeChild(dl);
                    setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
                }).catch(function () {
                    window.print();
                }).then(function () {
                    $btn.prop('disabled', false);
                });
            }

            $('#uecTicketPdfBtn').off('click').on('click', downloadTicketPdf);
            $('#uecRegExistingView').append($ticketCard).show();
            return;
        }

        if (!$('#uecRegCaptainIgn').val()) {
            $('#uecRegCaptainIgn').val(user.name || '');
        }
        $('#uecRegForm').show();
    }

    function openRegistrationModal(tournamentId) {
        activeModalTournamentId = String(tournamentId);
        ensureRegistrationModal();
        if ($('#uecRegForm').length) {
            $('#uecRegForm')[0].reset();
            $('#uecRegForm .uec-reg-input').removeClass('is-invalid');
            $('#uecRegRosterFields').hide();
            $('#uecRegRosterToggle span').text('+ Add Squad Teammates (Optional)');
        }
        renderRegistrationModalBody();
        $('#uecRegModalBackdrop').addClass('is-open');
    }

    function renderTournamentsInto($grid, items, hideWhenEmpty) {
        if (!$grid.length) {
            return;
        }
        if (!items || !items.length) {
            if (hideWhenEmpty) {
                $grid.addClass('d-none').empty();
            }
            return;
        }
        $grid.removeClass('d-none').empty();
        items.forEach(function (t) {
            var $col = $('<div>').addClass('col-lg-6 col-md-6 mb-4');
            var $card = $('<div>').addClass('h-100 d-flex flex-column p-4 uec-live-tournament-card');
            var $top = $('<div>').addClass('d-flex justify-content-between align-items-center flex-wrap mb-3').css('gap', '8px');
            var $badges = $('<div>').addClass('d-flex align-items-center flex-wrap').css('gap', '8px');
            $badges.append(
                $('<span>').addClass('uec-blog-tag mb-0').text(t.game || 'UEC'),
                $('<span>').addClass('uec-tournament-badge').text(t.status || 'Upcoming')
            );
            $top.append($badges, $('<span>').addClass('uec-tournament-slots').text(formatSlotsLabel(t)));

            var $body = $('<div>');
            $body.append($('<h3>').addClass('text-white mb-2').text(t.title));
            var $highlights = $('<div>').addClass('uec-t-highlights').append(
                $('<div>').addClass('uec-t-hl-box is-prize').append(
                    $('<span>').addClass('uec-t-hl-label').text('Prize Pool'),
                    $('<div>').addClass('uec-t-hl-value').text(t.prize || 'TBA')
                ),
                $('<div>').addClass('uec-t-hl-box').append(
                    $('<span>').addClass('uec-t-hl-label').text('Timings'),
                    $('<div>').addClass('uec-t-hl-value').text(t.schedule || 'TBA')
                ),
                $('<div>').addClass('uec-t-hl-box').append(
                    $('<span>').addClass('uec-t-hl-label').text('Event Pass Fee'),
                    $('<div>').addClass('uec-t-hl-value').text(t.entryFee || 'TBA')
                )
            );
            $body.append($highlights);

            var $footer = $('<div>').addClass('mt-auto pt-3 d-flex align-items-center justify-content-between flex-wrap').css('gap', '10px');
            var existing = myRegistrationsByTournament[String(t.id)] || null;
            if (existing && existing.roomCredentials && existing.roomCredentials.roomId) {
                $body.append(
                    $('<div>').addClass('uec-card-room-box').append(
                        $('<div>').addClass('uec-card-room-head').text('CUSTOM ROOM CREDENTIALS'),
                        $('<div>').addClass('uec-card-room-vals').append(
                            $('<div>').append($('<span>').text('Room ID'), $('<strong>').text(existing.roomCredentials.roomId)),
                            $('<div>').append($('<span>').text('Password'), $('<strong>').text(existing.roomCredentials.roomPassword || '—'))
                        )
                    )
                );
            } else if (existing && existing.roomReleasePending && existing.roomReleasePending.releaseAt) {
                var unlockAtStr = new Date(Number(existing.roomReleasePending.releaseAt)).toLocaleString([], {
                    month: 'short',
                    day: 'numeric',
                    hour: '2-digit',
                    minute: '2-digit'
                });
                $body.append(
                    $('<div>').addClass('uec-card-room-note').text('Room ID & Password unlock at ' + unlockAtStr + ' (WhatsApp + Dashboard)')
                );
            } else if (existing && existing.status !== 'Approved') {
                $body.append(
                    $('<div>').addClass('uec-card-room-note').text('Room ID & Password unlock after Admin approval.')
                );
            }
            var href = safeUrl(t.registerUrl);
            var statusLower = (t.status || '').toLowerCase();
            var maxSlots = Number(t.maxSlots || 0);
            var regCount = Number(t.registrationCount || 0);
            var reservedCount = Number(t.reservedCount || 0);
            var isFull = maxSlots > 0 && regCount >= maxSlots;
            var isHeldFull = maxSlots > 0 && !isFull && (regCount + reservedCount) >= maxSlots;

            if (existing) {
                $footer.append(
                    $('<span>')
                        .addClass('uec-reg-status-pill ' + regStatusClass(existing.status))
                        .text('Registered · ' + (existing.status || 'Pending')),
                    $('<button>')
                        .attr('type', 'button')
                        .addClass('uec-card-cta-btn is-ghost')
                        .text('View Entry')
                        .on('click', function () {
                            openRegistrationModal(t.id);
                        })
                );
            } else if (href !== '#') {
                var $ext = $('<a>').addClass('uec-card-cta-btn').attr('href', href).text('Register');
                if (/^https?:\/\//i.test(href)) {
                    $ext.attr({ target: '_blank', rel: 'noopener noreferrer' });
                }
                $footer.append($ext);
            } else if (statusLower === 'open' && !isFull && !isHeldFull) {
                $footer.append(
                    $('<button>')
                        .attr('type', 'button')
                        .addClass('uec-card-cta-btn')
                        .text('Register Squad')
                        .on('click', function () {
                            openRegistrationModal(t.id);
                        })
                );
            } else if (statusLower === 'open' && (isFull || isHeldFull)) {
                $footer.append(
                    $('<button>')
                        .attr('type', 'button')
                        .addClass('uec-card-cta-btn is-ghost')
                        .prop('disabled', true)
                        .css('opacity', 0.55)
                        .text(isFull ? 'Slots Full' : 'Slots Reserved')
                );
            } else {
                var closedLabel = statusLower === 'live'
                    ? 'MATCHES LIVE'
                    : (statusLower === 'completed' ? 'COMPLETED' : 'OPENING SOON');
                $footer.append(
                    $('<span>').css({ color: '#8b92a1', fontSize: '12px', fontWeight: 600, letterSpacing: '0.8px' }).text(closedLabel)
                );
            }

            $card.append($top, $body, $footer);
            $col.append($card);
            $grid.append($col);
        });
    }

    function renderAllTournaments(loaded) {
        var hasItems = Boolean(cachedTournaments && cachedTournaments.length);
        renderTournamentsInto($('#uecTournamentsGrid'), cachedTournaments, true);
        renderTournamentsInto($('#uecHomeTournamentsGrid'), cachedTournaments, true);
        if (loaded) {
            $('#uecTournamentsEmpty').toggleClass('d-none', hasItems);
            $('#uecHomeTournamentsStatus').toggleClass('d-none', hasItems);
        }
    }

    function fetchMyRegistrations() {
        var user = window.UECAuth && typeof window.UECAuth.getUser === 'function' ? window.UECAuth.getUser() : null;
        if (!user) {
            myRegistrationsByTournament = {};
            renderAllTournaments(false);
            if (activeModalTournamentId) {
                renderRegistrationModalBody();
            }
            return Promise.resolve();
        }
        return window.UECAuth.apiFetch('/api/tournaments/my-registrations')
            .then(function (r) { return r.ok ? r.json() : { registrations: [] }; })
            .then(function (data) {
                myRegistrationsByTournament = {};
                if (roomReleaseTimer) {
                    clearTimeout(roomReleaseTimer);
                    roomReleaseTimer = null;
                }
                var earliestReleaseAt = 0;
                var nowMs = Date.now();
                (data.registrations || []).forEach(function (reg) {
                    myRegistrationsByTournament[String(reg.tournamentId)] = reg;
                    if (reg.roomReleasePending && reg.roomReleasePending.releaseAt) {
                        var relAt = Number(reg.roomReleasePending.releaseAt);
                        if (relAt > nowMs && (!earliestReleaseAt || relAt < earliestReleaseAt)) {
                            earliestReleaseAt = relAt;
                        }
                    }
                });
                if (earliestReleaseAt > nowMs && (earliestReleaseAt - nowMs) <= 6 * 60 * 60 * 1000) {
                    roomReleaseTimer = setTimeout(function () {
                        fetchMyRegistrations();
                    }, (earliestReleaseAt - nowMs) + 1200);
                }
                renderAllTournaments(false);
                if (activeModalTournamentId) {
                    renderRegistrationModalBody();
                }
            })
            .catch(function () { });
    }

    function buildTeamCardCol(m) {
        var $col = $('<div>').addClass('col-sm-6 col-lg-3 mb-4');
        var $card = $('<div>').addClass('uec-team-card');
        var photoSrc = $.trim(m.photoUrl || '');
        var hasPhoto = /^(https?:\/\/|img\/)/i.test(photoSrc);
        var $media = $('<div>').addClass('uec-team-media' + (hasPhoto ? '' : ' is-icon'));
        if (hasPhoto) {
            var $img = $('<img>').attr({ src: photoSrc, alt: m.name || 'Core Team', loading: 'lazy' });
            $img.on('error', function () {
                $media.addClass('is-icon').empty().append(
                    $('<div>').addClass('uec-team-avatar').append($('<i>').addClass(m.icon || 'fas fa-gamepad'))
                );
            });
            $media.append($img);
        } else {
            $media.append(
                $('<div>').addClass('uec-team-avatar').append($('<i>').addClass(m.icon || 'fas fa-gamepad'))
            );
        }
        var $body = $('<div>').addClass('uec-team-body');
        $body.append(
            $('<span>').addClass('uec-team-role').text(m.role || ''),
            $('<h4>').text(m.name || '')
        );
        if ($.trim(m.bio || '')) {
            $body.append($('<p>').text(m.bio));
        }
        var linkHref = safeUrl(m.linkUrl || '');
        if (linkHref !== '#') {
            $body.append(
                $('<div>').addClass('uec-team-link-wrap').append(
                    $('<a>')
                        .addClass('uec-team-link')
                        .attr({ href: linkHref, target: '_blank', rel: 'noopener noreferrer' })
                        .html('View Profile <i class="fas fa-arrow-right ml-1"></i>')
                )
            );
        }
        $card.append($media, $body);
        $col.append($card);
        return $col;
    }

    function renderTeam(members) {
        var list = Array.isArray(members) ? members : [];
        var $grid = $('#uecTeamGrid');
        if ($grid.length) {
            $grid.empty();
            if (!list.length) {
                $grid.append(
                    $('<div>').addClass('col-12 text-center').append(
                        $('<p>').addClass('text-white-50 mb-0').text('Core team members will appear here once added in Admin.')
                    )
                );
            } else {
                list.forEach(function (m) {
                    $grid.append(buildTeamCardCol(m));
                });
            }
        }

        var $homeSection = $('#uecHomeTeamSection');
        var $homeGrid = $('#uecHomeTeamGrid');
        if ($homeSection.length && $homeGrid.length) {
            $homeGrid.empty();
            if (!list.length) {
                $homeSection.addClass('d-none');
            } else {
                list.forEach(function (m) {
                    $homeGrid.append(buildTeamCardCol(m));
                });
                $homeSection.removeClass('d-none');
            }
        }
    }

    function renderBlogPosts(posts, query) {
        var $list = $('#uecBlogList');
        if (!$list.length) {
            return;
        }

        var list = posts || [];
        var q = $.trim(query || '').toLowerCase();
        var filtered = list.filter(function (p) {
            if (!q) {
                return true;
            }
            return (p.title || '').toLowerCase().indexOf(q) !== -1 ||
                (p.category || '').toLowerCase().indexOf(q) !== -1 ||
                (p.summary || '').toLowerCase().indexOf(q) !== -1;
        });

        // Update category counts
        var counts = { BGMI: 0, 'Free Fire MAX': 0, Tournaments: 0, Community: 0 };
        list.forEach(function (p) {
            if (Object.prototype.hasOwnProperty.call(counts, p.category)) {
                counts[p.category] += 1;
            }
        });
        $('[data-uec-cat]').each(function () {
            var cat = $(this).attr('data-uec-cat');
            $(this).text('(' + (counts[cat] || 0) + ')');
        });

        // Update recent posts widget
        var $recent = $('#uecBlogRecent');
        if ($recent.length) {
            $recent.empty();
            if (!list.length) {
                $recent.append($('<p>').addClass('mb-0').text('No recent posts yet.'));
            } else {
                list.slice(0, 4).forEach(function (p) {
                    var $item = $('<div>').addClass('media post_item');
                    var $body = $('<div>').addClass('media-body');
                    var dateStr = p.createdAt ? new Date(p.createdAt).toLocaleDateString() : '';
                    $body.append(
                        $('<a>').attr('href', '#').append($('<h3>').text(p.title)),
                        $('<p>').text(dateStr)
                    );
                    $item.append($body);
                    $recent.append($item);
                });
            }
        }

        if (!list.length && !q) {
            return;
        }

        $list.empty();
        if (!filtered.length) {
            $list.append(
                $('<article>').addClass('blog_item').append(
                    $('<div>').addClass('blog_details').append(
                        $('<h2>').text('No matching posts'),
                        $('<p>').text('Try another keyword.')
                    )
                )
            );
            return;
        }

        filtered.forEach(function (p) {
            var $article = $('<article>').addClass('blog_item');
            if (p.imageUrl) {
                var d = p.createdAt ? new Date(p.createdAt) : new Date();
                var day = String(d.getDate());
                var month = d.toLocaleString('en-US', { month: 'short' });
                var $imgWrap = $('<div>').addClass('blog_item_img').append(
                    $('<img>').addClass('card-img rounded-0').attr({ src: p.imageUrl, alt: p.title }),
                    $('<a>').addClass('blog_item_date').attr('href', '#').append(
                        $('<h3>').text(day),
                        $('<p>').text(month)
                    )
                );
                $article.append($imgWrap);
            }
            var $details = $('<div>').addClass('blog_details').append(
                $('<h2>').text(p.title),
                $('<p>').text(p.summary),
                $('<ul>').addClass('blog-info-link').append(
                    $('<li>').append($('<span>').text(p.category || 'Community'))
                )
            );
            $article.append($details);
            $list.append($article);
        });
    }

    $(document).ready(function () {
        if (!window.UECAuth || typeof window.UECAuth.apiFetch !== 'function') {
            return;
        }

        var SITE_DATA_CACHE_KEY = 'uec_site_data_v1';
        var SITE_DATA_CACHE_TTL_MS = 5 * 60 * 1000;
        var cachedPosts = [];
        var renderedFromCache = false;

        function applySitePayload(data, fetchRegs) {
            if (!data) {
                return;
            }
            applySiteSettings(data.settings);
            cachedTournaments = data.tournaments || [];
            renderAllTournaments(true);
            if (fetchRegs) {
                fetchMyRegistrations();
            }
            renderTeam(data.team);
            cachedPosts = data.blog || [];
            renderBlogPosts(cachedPosts, '');
        }

        try {
            var rawCached = window.sessionStorage.getItem(SITE_DATA_CACHE_KEY);
            if (rawCached) {
                var parsedCache = JSON.parse(rawCached);
                if (parsedCache && parsedCache.data && (Date.now() - Number(parsedCache.ts || 0)) <= SITE_DATA_CACHE_TTL_MS) {
                    applySitePayload(parsedCache.data, false);
                    renderedFromCache = true;
                }
            }
        } catch (_err) { }

        window.UECAuth.apiFetch('/api/site-data')
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (data) {
                if (!data) {
                    if (!renderedFromCache) {
                        renderAllTournaments(true);
                    }
                    return;
                }
                try {
                    window.sessionStorage.setItem(SITE_DATA_CACHE_KEY, JSON.stringify({ ts: Date.now(), data: data }));
                } catch (_err) { }
                applySitePayload(data, true);
            })
            .catch(function () {
                if (!renderedFromCache) {
                    renderAllTournaments(true);
                }
            });

        if (typeof window.UECAuth.onAuthChange === 'function') {
            window.UECAuth.onAuthChange(function () {
                fetchMyRegistrations();
            });
        }
        $(window).on('uec:config-loaded', function () {
            if (activeModalTournamentId) {
                renderRegistrationModalBody();
            }
        });

        $('#uecBlogSearchForm').on('submit', function (e) {
            e.preventDefault();
            renderBlogPosts(cachedPosts, $('#uecBlogSearchInput').val());
        });

        $('#uecBlogSearchInput').on('input', function () {
            renderBlogPosts(cachedPosts, $(this).val());
        });

        $('.subscribe_form').on('submit', function (e) {
            e.preventDefault();
            var $form = $(this);
            var $inp = $form.find('input[type="email"]');
            var $info = $form.find('.info');
            var email = $.trim($inp.val() || '');
            if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
                $info.text('Please enter a valid email address.').css('color', '#f87171');
                return;
            }
            $info.text('Subscribing...').css('color', '#cbd5e1');
            window.UECAuth.apiFetch('/api/newsletter', {
                method: 'POST',
                body: JSON.stringify({ email: email, source: window.location.pathname || 'site' })
            }).then(function (r) {
                if (!r.ok) {
                    throw new Error('Failed');
                }
                $inp.val('');
                $info.text('Subscribed! You will receive UEC tournament alerts.').css('color', '#34d399');
            }).catch(function () {
                $info.text('Could not subscribe right now.').css('color', '#f87171');
            });
        });

        $('#uecShareInviteBtn').on('click', function () {
            var shareUrl = window.location.origin ? (window.location.origin + '/index.html') : window.location.href;
            if (navigator.share) {
                navigator.share({
                    title: 'Unite Esports Community (UEC)',
                    text: 'Join UEC for college BGMI & Free Fire MAX tournaments!',
                    url: shareUrl
                }).catch(function () {});
                return;
            }
            if (navigator.clipboard && shareUrl) {
                navigator.clipboard.writeText(shareUrl).then(function () {
                    $('#uecShareInviteBtn').text('Invite Link Copied!');
                    setTimeout(function () {
                        $('#uecShareInviteBtn').html('<i class="fas fa-share-alt mr-2"></i>Share UEC Community Pass');
                    }, 2200);
                }).catch(function () {});
            }
        });
    });
})(window, jQuery);
