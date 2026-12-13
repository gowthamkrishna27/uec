(function (window, document) {
    "use strict";

    function resolveApiBase() {
        if (window.UEC_API_BASE) {
            return String(window.UEC_API_BASE).replace(/\/+$/, '');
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

    var API_BASE = resolveApiBase();
    var params = new URLSearchParams(window.location.search || '');
    var overlayKey = (params.get('t') || params.get('tournament') || 'default').trim() || 'default';
    var forcedScene = (params.get('scene') || '').trim().toLowerCase();
    var forcedTheme = (params.get('theme') || '').trim().toLowerCase();
    var forcedLinkId = (params.get('link') || '').trim();

    var stageEl = document.getElementById('uecObsStage');
    var ws = null;
    var reconnectTimer = null;
    var activeCountdownEndsAt = 0;
    var activeLowerThirdExpiresAt = 0;

    function updateLowerThirdDisplay() {
        var box = document.getElementById('obsLowerThird');
        var textEl = document.getElementById('obsLowerThirdText');
        if (!box) {
            return;
        }
        var hasText = Boolean(textEl && textEl.textContent);
        var active = hasText && activeLowerThirdExpiresAt > Date.now();
        box.classList.toggle('is-active', active);
    }

    function updateCountdownDisplay() {
        updateLowerThirdDisplay();
        var el = document.getElementById('startingCountdown');
        if (!el) {
            return;
        }
        if (!activeCountdownEndsAt || activeCountdownEndsAt <= Date.now()) {
            el.textContent = '00:00';
            return;
        }
        var totalSec = Math.max(0, Math.floor((activeCountdownEndsAt - Date.now()) / 1000));
        var mins = Math.floor(totalSec / 60);
        var secs = totalSec % 60;
        el.textContent = (mins < 10 ? '0' : '') + mins + ':' + (secs < 10 ? '0' : '') + secs;
    }

    function scaleStageToViewport() {
        if (!stageEl) {
            return;
        }
        var scale = Math.min(window.innerWidth / 1920, window.innerHeight / 1080);
        if (!scale || !isFinite(scale) || scale <= 0) {
            scale = 1;
        }
        stageEl.style.transform = 'translate3d(-50%, -50%, 0) scale(' + scale.toFixed(6) + ')';
    }

    function escapeText(el, text) {
        if (el) {
            el.textContent = text;
        }
    }

    function findCustomLink(data, linkId) {
        if (!linkId || !data || !Array.isArray(data.customLinks)) {
            return null;
        }
        for (var i = 0; i < data.customLinks.length; i++) {
            if (String(data.customLinks[i] && data.customLinks[i].id || '') === linkId) {
                return data.customLinks[i];
            }
        }
        return null;
    }

    function renderOverlay(data) {
        if (!data || !stageEl) {
            return;
        }
        var customLink = findCustomLink(data, forcedLinkId);
        var linkScene = (customLink && customLink.scene && customLink.scene !== 'auto') ? String(customLink.scene).toLowerCase() : '';
        var linkTheme = (customLink && customLink.theme) ? String(customLink.theme).toLowerCase() : '';
        var scene = forcedScene || linkScene || String(data.scene || 'standings').toLowerCase();
        var theme = forcedTheme || linkTheme || String(data.theme || 'transparent').toLowerCase();
        var sceneToggles = (data.sceneToggles && typeof data.sceneToggles === 'object') ? data.sceneToggles : {};
        var sceneEnabled = sceneToggles[scene] !== false;
        var linkEnabled = forcedLinkId ? (customLink ? customLink.enabled !== false : false) : true;
        var visible = Boolean(data.visible) && scene !== 'hidden' && sceneEnabled && linkEnabled;

        stageEl.className = 'uec-obs-stage theme-' + theme + ' scene-' + scene + (visible ? '' : ' is-hidden');

        var title = String(data.title || 'ESPORTS CUP').toUpperCase();
        var subtitle = String(data.subtitle || 'STANDINGS').toUpperCase();
        var matchLabel = String(data.matchLabel || 'LIVE MATCH').toUpperCase();
        var game = String(data.game || 'BGMI').toUpperCase();
        var ticker = String(data.ticker || 'UNITE ESPORTS COMMUNITY · WWW.UEC.PAGES.DEV');

        escapeText(document.getElementById('obsTitle'), title);
        escapeText(document.getElementById('obsSubtitle'), subtitle);
        escapeText(document.getElementById('obsMatchChip'), matchLabel);
        escapeText(document.getElementById('obsGameChip'), game);
        var tickerSep = ticker + '   ★   ';
        var tickerLoop = tickerSep + tickerSep + tickerSep;
        escapeText(document.getElementById('obsTickerText'), tickerLoop);
        escapeText(document.getElementById('obsTickerTextClone'), tickerLoop);

        escapeText(document.getElementById('hudTitle'), title);
        escapeText(document.getElementById('hudMatch'), matchLabel + ' · ' + game);
        escapeText(document.getElementById('hudTicker'), tickerLoop);
        escapeText(document.getElementById('hudTickerClone'), tickerLoop);

        var rows = Array.isArray(data.rows) ? data.rows.slice() : [];
        rows.sort(function (a, b) {
            var ta = Number(a.totalPts != null ? a.totalPts : (Number(a.kills || 0) + Number(a.placePts || 0)));
            var tb = Number(b.totalPts != null ? b.totalPts : (Number(b.kills || 0) + Number(b.placePts || 0)));
            if (tb !== ta) {
                return tb - ta;
            }
            return Number(b.placePts || 0) - Number(a.placePts || 0);
        });

        // Scene 1: Standings List (Top 10 single-col, up to 16 crisp two-col on 1080p)
        var listEl = document.getElementById('obsLeaderboardList');
        if (listEl) {
            listEl.innerHTML = '';
            var displayRows = rows.slice(0, 16);
            var isTwoCol = displayRows.length > 9;
            listEl.classList.toggle('is-two-col', isTwoCol);
            listEl.classList.toggle('is-compact', displayRows.length > 6 && !isTwoCol);
            if (!displayRows.length) {
                var emptyDiv = document.createElement('div');
                emptyDiv.className = 'obs-row-empty';
                emptyDiv.textContent = 'Add squads or points in Admin → Stream Overlay';
                listEl.appendChild(emptyDiv);
            } else {
                displayRows.forEach(function (r, idx) {
                    var total = r.totalPts != null ? Number(r.totalPts) : (Number(r.kills || 0) + Number(r.placePts || 0));
                    var kills = Number(r.kills || 0);
                    var rowEl = document.createElement('div');
                    rowEl.className = 'obs-row' + (idx === 0 ? ' is-first' : '');
                    rowEl.style.setProperty('--row-idx', String(idx));

                    var mainEl = document.createElement('div');
                    mainEl.className = 'obs-row-main';

                    var rankEl = document.createElement('span');
                    rankEl.className = 'obs-row-rank';
                    rankEl.textContent = '#' + (idx + 1);

                    var nameEl = document.createElement('span');
                    nameEl.className = 'obs-row-name';
                    nameEl.textContent = String(r.teamName || 'SQUAD').toUpperCase();

                    mainEl.appendChild(rankEl);
                    mainEl.appendChild(nameEl);

                    if (kills > 0) {
                        var killsEl = document.createElement('span');
                        killsEl.className = 'obs-row-kills';
                        killsEl.textContent = kills + 'K';
                        mainEl.appendChild(killsEl);
                    }

                    var scoreEl = document.createElement('div');
                    scoreEl.className = 'obs-row-score';
                    scoreEl.textContent = total + 'P';

                    rowEl.appendChild(mainEl);
                    rowEl.appendChild(scoreEl);
                    listEl.appendChild(rowEl);
                });
            }
        }

        // Leader spotlight under trophy
        var spotEl = document.getElementById('obsLeaderSpotlight');
        if (spotEl) {
            spotEl.innerHTML = '';
            if (rows.length) {
                var topTeam = rows[0];
                var topTotal = topTeam.totalPts != null ? Number(topTeam.totalPts) : (Number(topTeam.kills || 0) + Number(topTeam.placePts || 0));
                var kSpan = document.createElement('span');
                kSpan.textContent = '#1 CURRENT LEADER · ' + topTotal + ' PTS';
                var kStrong = document.createElement('strong');
                kStrong.textContent = String(topTeam.teamName || '—').toUpperCase();
                spotEl.appendChild(kSpan);
                spotEl.appendChild(kStrong);
                spotEl.style.display = 'block';
            } else {
                spotEl.style.display = 'none';
            }
        }

        // Scene 2: Mini HUD top 6 ladder
        var hudEl = document.getElementById('hudLadderList');
        if (hudEl) {
            hudEl.innerHTML = '';
            rows.slice(0, 6).forEach(function (r, idx) {
                var total = r.totalPts != null ? Number(r.totalPts) : (Number(r.kills || 0) + Number(r.placePts || 0));
                var row = document.createElement('div');
                row.className = 'hud-ladder-row';

                var nameBox = document.createElement('div');
                nameBox.className = 'hud-ladder-name';
                var idxTag = document.createElement('i');
                idxTag.textContent = String(idx + 1);
                nameBox.appendChild(idxTag);
                nameBox.appendChild(document.createTextNode(String(r.teamName || 'SQUAD').toUpperCase()));

                var ptsBox = document.createElement('div');
                ptsBox.className = 'hud-ladder-pts';
                ptsBox.textContent = total + 'P';

                row.appendChild(nameBox);
                row.appendChild(ptsBox);
                hudEl.appendChild(row);
            });
        }

        // Scene 3: #1 Winner card
        var winner = rows[0] || { teamName: 'CHAMPION SQUAD', kills: 0, placePts: 0, totalPts: 0 };
        var wKills = Number(winner.kills || 0);
        var wPlace = Number(winner.placePts || 0);
        var wTotal = winner.totalPts != null ? Number(winner.totalPts) : (wKills + wPlace);
        escapeText(document.getElementById('winnerTeamName'), String(winner.teamName || '—').toUpperCase());
        escapeText(document.getElementById('winnerKills'), String(wKills));
        escapeText(document.getElementById('winnerPlace'), String(wPlace));
        escapeText(document.getElementById('winnerTotal'), wTotal + 'P');
        escapeText(document.getElementById('winnerKicker'), game + ' · ' + matchLabel);
        escapeText(document.getElementById('winnerEventTitle'), title + ' · UNITE ESPORTS COMMUNITY');

        // Scenes 4-7: Starting Soon / Paused / BRB / Ended
        activeCountdownEndsAt = Number(data.countdownEndsAt || 0);
        updateCountdownDisplay();

        escapeText(document.getElementById('startGameChip'), game);
        escapeText(document.getElementById('startMatchChip'), matchLabel);
        escapeText(document.getElementById('startEventTitle'), title + ' · UNITE ESPORTS');
        escapeText(document.getElementById('startTicker'), ticker);

        escapeText(document.getElementById('pauseGameChip'), game);
        escapeText(document.getElementById('pauseSubMsg'), matchLabel + ' · WILL RESUME SHORTLY');
        escapeText(document.getElementById('pauseTicker'), ticker);

        escapeText(document.getElementById('brbMatchChip'), matchLabel);
        escapeText(document.getElementById('brbEventTitle'), title + ' · ' + game);
        escapeText(document.getElementById('brbTicker'), ticker);

        var brbEl = document.getElementById('brbTopPreview');
        if (brbEl) {
            brbEl.innerHTML = '';
            rows.slice(0, 3).forEach(function (r, idx) {
                var tot = r.totalPts != null ? Number(r.totalPts) : (Number(r.kills || 0) + Number(r.placePts || 0));
                var pill = document.createElement('div');
                pill.className = 'status-mini-pill';
                pill.appendChild(document.createTextNode('#' + (idx + 1) + ' ' + String(r.teamName || 'SQUAD').toUpperCase()));
                var ptsSpan = document.createElement('span');
                ptsSpan.textContent = tot + 'P';
                pill.appendChild(ptsSpan);
                brbEl.appendChild(pill);
            });
        }

        escapeText(document.getElementById('endedEventTitle'), title + ' · ' + game);
        escapeText(
            document.getElementById('endedChampionLine'),
            rows.length
                ? ('CHAMPION: ' + String(winner.teamName || '').toUpperCase() + ' (' + wTotal + 'P)')
                : 'SEE YOU AT THE NEXT TOURNAMENT'
        );
        escapeText(document.getElementById('endedTicker'), ticker);

        escapeText(document.getElementById('obsLowerThirdTitle'), String(data.lowerThirdTitle || 'LIVE ALERT').toUpperCase());
        escapeText(document.getElementById('obsLowerThirdText'), String(data.lowerThirdText || '').toUpperCase());
        activeLowerThirdExpiresAt = Number(data.lowerThirdExpiresAt || 0);
        updateLowerThirdDisplay();
    }

    function fetchOverlay() {
        var path = '/api/overlay/' + encodeURIComponent(overlayKey);
        var req = (window.UECBalancer && typeof window.UECBalancer.fetch === 'function')
            ? window.UECBalancer.fetch(path, { cache: 'no-store' })
            : window.fetch(API_BASE + path, { cache: 'no-store' });
        return req
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (data) {
                if (data && data.overlay) {
                    renderOverlay(data.overlay);
                }
            })
            .catch(function () {});
    }

    function getActiveHttpBase() {
        if (window.UECBalancer && typeof window.UECBalancer.getActiveBase === 'function') {
            return window.UECBalancer.getActiveBase();
        }
        return API_BASE;
    }

    function getWsUrl(httpBase) {
        if (window.UECBalancer && typeof window.UECBalancer.getWsBase === 'function') {
            return window.UECBalancer.getWsBase(httpBase) + '/ws/overlay';
        }
        if (httpBase) {
            return httpBase.replace(/^http/i, 'ws') + '/ws/overlay';
        }
        var proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        return proto + '//' + window.location.host + '/ws/overlay';
    }

    function connectWs() {
        if (!window.WebSocket) {
            return;
        }
        if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
            return;
        }
        var usedBase = getActiveHttpBase();
        var opened = false;
        try {
            ws = new WebSocket(getWsUrl(usedBase));
        } catch (_err) {
            return;
        }
        ws.onopen = function () {
            opened = true;
        };
        ws.onmessage = function (evt) {
            try {
                var msg = JSON.parse(evt.data || '{}');
                if (msg && msg.type === 'overlay_update' && msg.overlay) {
                    if (String(msg.tournamentId || 'default') === overlayKey) {
                        renderOverlay(msg.overlay);
                    }
                }
            } catch (_err) {}
        };
        ws.onclose = function () {
            if (!opened && window.UECBalancer && typeof window.UECBalancer.reportFailure === 'function') {
                window.UECBalancer.reportFailure(usedBase, 'ws-close');
            }
            clearTimeout(reconnectTimer);
            reconnectTimer = setTimeout(connectWs, 3000);
        };
    }

    window.addEventListener('message', function (evt) {
        if (evt && evt.data && evt.data.type === 'uec_overlay_preview' && evt.data.overlay) {
            renderOverlay(evt.data.overlay);
        }
    });
    window.addEventListener('resize', scaleStageToViewport);
    scaleStageToViewport();
    fetchOverlay();
    connectWs();
    setInterval(updateCountdownDisplay, 1000);
    setInterval(fetchOverlay, 30000);
})(window, document);
