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
                title: 'Team Roster',
                sub: 'Manage leadership and division cards displayed on team.html.'
            },
            moderation: {
                title: 'Members & Chat',
                sub: 'Manage signed-in UEC accounts and moderate #global-chat live.'
            }
        };

        var cachedOverview = null;
        var memberFilter = 'all';
        var clearConfirmArmed = false;
        var clearConfirmTimer = null;
        var toastTimer = null;
        var socket = null;
        var reconnectTimer = null;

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
            $sidebar.removeClass('is-open');
            $backdrop.removeClass('is-open');
        }

        $('.uec-admin-nav-btn').on('click', function () {
            switchTab($(this).data('tab'));
        });

        $(document).on('click', '[data-jump-tab]', function () {
            switchTab($(this).data('jump-tab'));
        });

        $('#uecAdminSidebarToggle').on('click', function () {
            $sidebar.toggleClass('is-open');
            $backdrop.toggleClass('is-open');
        });

        $backdrop.on('click', function () {
            $sidebar.removeClass('is-open');
            $backdrop.removeClass('is-open');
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

        function populateSettingsForm(cfg) {
            cfg = cfg || {};
            var enabled = cfg.chatEnabled !== false;
            $('#cfgAnnouncement').val(cfg.announcement || '');
            $('#uecQuickAnnouncementInput').val(cfg.announcement || '');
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
            $('#cfgDiscordUrl').val(cfg.discordUrl || '');
            $('#cfgInstagramUrl').val(cfg.instagramUrl || '');
            $('#cfgYoutubeUrl').val(cfg.youtubeUrl || '');
            $('#uecOverviewChatState').text(enabled ? 'Active for signed-in members' : 'Paused by admins');
            updateHeroPreview();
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
                $info.append($titleLine, $('<span>').text(meta || 'No schedule set'));

                var $actions = $('<div>').addClass('uec-admin-row-actions');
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
                        window.UECAuth.apiFetch('/api/admin/tournaments/' + encodeURIComponent(t.id), { method: 'DELETE' })
                            .then(function () {
                                notify('Tournament removed.');
                                loadOverview();
                            });
                    });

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

        function renderRegistrations() {
            var $list = $('#uecAdminRegistrationsList').empty();
            var filtered = getFilteredRegistrations();
            if (!filtered.length) {
                $list.append($('<div>').addClass('uec-admin-empty').text('No tournament registrations match the current filter.'));
                return;
            }
            filtered.forEach(function (reg) {
                var $row = $('<div>').addClass('uec-admin-row');
                var $info = $('<div>').addClass('uec-admin-row-info');
                var $head = $('<div>').addClass('d-flex align-items-center flex-wrap').css('gap', '8px');
                $head.append(
                    $('<strong>').text(reg.teamName || 'Unnamed Squad'),
                    $('<span>').addClass('uec-status-pill ' + regStatusPillClass(reg.status)).text(reg.status || 'Pending')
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
                $info.append($head, $('<span>').text(line1));
                if (line2Parts.length) {
                    $info.append($('<span>').css('opacity', 0.8).text(line2Parts.join(' · ')));
                }

                var $actions = $('<div>').addClass('uec-admin-row-actions');
                var $select = $('<select>').addClass('uec-admin-select');
                ['Pending', 'Approved', 'Rejected'].forEach(function (st) {
                    $select.append($('<option>').val(st).text(st).prop('selected', (reg.status || 'Pending') === st));
                });
                $select.on('change', function () {
                    window.UECAuth.apiFetch('/api/admin/registrations/' + encodeURIComponent(reg.id), {
                        method: 'PATCH',
                        body: JSON.stringify({ status: $select.val() })
                    }).then(function () {
                        notify('Registration updated to ' + $select.val() + '.');
                        loadOverview();
                    });
                });

                var $del = $('<button>')
                    .attr('type', 'button')
                    .addClass('uec-admin-btn uec-admin-btn-danger')
                    .text('Delete')
                    .on('click', function () {
                        window.UECAuth.apiFetch('/api/admin/registrations/' + encodeURIComponent(reg.id), { method: 'DELETE' })
                            .then(function () {
                                notify('Registration deleted.');
                                loadOverview();
                            });
                    });

                $actions.append($select, $del);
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
                        window.UECAuth.apiFetch('/api/admin/blog/' + encodeURIComponent(p.id), { method: 'DELETE' })
                            .then(function () {
                                notify('Blog post deleted.');
                                loadOverview();
                            });
                    });
                $row.append($left, $del);
                $list.append($row);
            });
        }

        function renderTeam(members) {
            var $list = $('#uecAdminTeamList').empty();
            if (!members || !members.length) {
                $list.append($('<div>').addClass('uec-admin-empty').text('No team cards yet.'));
                return;
            }
            members.forEach(function (m) {
                var $row = $('<div>').addClass('uec-admin-row');
                var $left = $('<div>').addClass('d-flex align-items-center').css({ gap: '12px', minWidth: 0 });
                $left.append(
                    $('<div>').addClass('uec-admin-mini-icon').append($('<i>').addClass(m.icon || 'fas fa-gamepad'))
                );
                var $info = $('<div>').addClass('uec-admin-row-info');
                $info.append(
                    $('<strong>').text(m.name + ' · ' + m.role),
                    $('<span>').text(m.bio || m.division || '')
                );
                $left.append($info);

                var $del = $('<button>')
                    .attr('type', 'button')
                    .addClass('uec-admin-btn uec-admin-btn-danger')
                    .text('Remove')
                    .on('click', function () {
                        window.UECAuth.apiFetch('/api/admin/team/' + encodeURIComponent(m.id), { method: 'DELETE' })
                            .then(function () {
                                notify('Team member removed.');
                                loadOverview();
                            });
                    });
                $row.append($left, $del);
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
                        window.UECAuth.apiFetch('/api/admin/messages/' + encodeURIComponent(msg.id), {
                            method: 'DELETE'
                        }).then(function () {
                            notify('Message deleted.');
                            loadOverview();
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
                    renderRegistrations();
                    renderBlogPosts(data.blog);
                    renderTeam(data.team);
                    renderMembers(data.members, user.uid);
                    renderChatFeed($('#uecAdminMessages'), data.messages, 0);
                    renderChatFeed($('#uecOverviewRecentChat'), data.messages, 6);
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
            var payload = {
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
                discordUrl: $.trim($('#cfgDiscordUrl').val()),
                instagramUrl: $.trim($('#cfgInstagramUrl').val()),
                youtubeUrl: $.trim($('#cfgYoutubeUrl').val())
            };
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
                notify(text ? 'Site announcement updated.' : 'Announcement cleared.');
            });
        });

        $('#uecRegFilterTournament, #uecRegFilterStatus').on('change', renderRegistrations);
        $('#uecRegSearch').on('input', renderRegistrations);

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
                if (!r.ok) {
                    throw new Error('Failed');
                }
                $('#uecTournamentForm')[0].reset();
                notify('Tournament added.');
                loadOverview();
            }).catch(function () {
                notify('Could not add tournament.');
            });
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
                if (!r.ok) {
                    throw new Error('Failed');
                }
                $('#uecBlogForm')[0].reset();
                $('#bSummaryCount').text('0 / 500');
                notify('Blog post published.');
                loadOverview();
            }).catch(function () {
                notify('Could not publish post.');
            });
        });

        $('#uecTeamForm').on('submit', function (e) {
            e.preventDefault();
            var payload = {
                name: $.trim($('#tmName').val()),
                role: $.trim($('#tmRole').val()),
                icon: $('#tmIcon').val(),
                bio: $.trim($('#tmBio').val())
            };
            window.UECAuth.apiFetch('/api/admin/team', {
                method: 'POST',
                body: JSON.stringify(payload)
            }).then(function (r) {
                if (!r.ok) {
                    throw new Error('Failed');
                }
                $('#uecTeamForm')[0].reset();
                notify('Team member added.');
                loadOverview();
            }).catch(function () {
                notify('Could not add team member.');
            });
        });

        $('#uecAdminClearChat').on('click', function () {
            var $btn = $(this);
            if (!clearConfirmArmed) {
                clearConfirmArmed = true;
                $btn.text('Confirm Clear?');
                clearTimeout(clearConfirmTimer);
                clearConfirmTimer = setTimeout(function () {
                    clearConfirmArmed = false;
                    $btn.text('Clear All');
                }, 3500);
                return;
            }
            clearConfirmArmed = false;
            clearTimeout(clearConfirmTimer);
            $btn.text('Clear All');
            window.UECAuth.apiFetch('/api/admin/messages', { method: 'DELETE' })
                .then(function () {
                    notify('All chat messages cleared.');
                    loadOverview();
                });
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
