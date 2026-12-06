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

    function applySiteSettings(cfg) {
        if (!cfg) {
            return;
        }

        if (cfg.announcement) {
            if (!$('#uecAnnouncementBar').length) {
                $('body').prepend($('<div id="uecAnnouncementBar" class="uec-announcement-bar"></div>'));
            }
            $('#uecAnnouncementBar').text(cfg.announcement).show();
        } else {
            $('#uecAnnouncementBar').hide();
        }

        $('[data-uec-text]').each(function () {
            var key = $(this).attr('data-uec-text');
            if (typeof cfg[key] === 'string' && cfg[key].length) {
                $(this).text(cfg[key]);
            }
        });

        if (cfg.contactEmail) {
            $('[data-uec-email]').text('Email : ' + cfg.contactEmail);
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
    }

    var cachedTournaments = [];
    var myRegistrationsByTournament = {};
    var activeModalTournamentId = null;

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

    function isRazorpayActiveFor(t) {
        if (!t || !window.UECAuth || typeof window.UECAuth.getPaymentConfig !== 'function') {
            return false;
        }
        var payCfg = window.UECAuth.getPaymentConfig() || {};
        return Boolean(payCfg.razorpayEnabled && parseEntryFeePaise(t.entryFee) >= 100);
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
                    var okText = data.registration.paymentStatus === 'Paid'
                        ? 'Payment verified and squad slot confirmed.'
                        : 'Squad entry confirmed and queued as Pending review.';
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
                $btn.prop('disabled', false).text(idleLabel);
            });
    }

    function releaseSlotHold(tournamentId) {
        if (!window.UECAuth || typeof window.UECAuth.apiFetch !== 'function') {
            return;
        }
        window.UECAuth.apiFetch('/api/tournaments/' + encodeURIComponent(tournamentId) + '/razorpay-hold', {
            method: 'DELETE'
        }).catch(function () {});
    }

    function startRazorpayCheckout(t, payload, $btn, idleLabel) {
        var $feedback = $('#uecRegModalFeedback');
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
                            $btn.prop('disabled', false).text(idleLabel);
                        }
                    }
                });
                rzp.on('payment.failed', function (evt) {
                    releaseSlotHold(t.id);
                    var msg = (evt && evt.error && evt.error.description) || 'Payment failed or was cancelled.';
                    $feedback.addClass('is-error').text(msg).show();
                    $btn.prop('disabled', false).text(idleLabel);
                });
                rzp.open();
            })
            .catch(function (err) {
                $feedback
                    .addClass('is-error')
                    .text((err && err.message) || 'Payment initialization failed.')
                    .show();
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
            '            <input type="text" id="uecRegPaymentRef" class="uec-reg-input" maxlength="80" placeholder="UTR / Ref ID (optional)">' +
            '          </aside>' +
            '        </div>' +
            '        <div class="uec-reg-actions">' +
            '          <button type="button" class="uec-reg-btn-secondary uec-reg-cancel-btn">Cancel</button>' +
            '          <button type="submit" id="uecRegSubmitBtn" class="uec-reg-btn-primary">Confirm Registration</button>' +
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
            $('<span>').append(document.createTextNode('Entry: '), $('<strong>').text(t.entryFee || 'TBA')),
            $('<span>').addClass('uec-reg-head-sep').text('·'),
            $('<span>').text(slotsText)
        );
        $('#uecRegModalFeedback').hide().removeClass('is-error is-success').text('');

        var qrSrc = safeUrl(t.qrCodeUrl);
        var $qrBox = $('#uecRegQrBox');
        var useRazorpay = isRazorpayActiveFor(t);
        var feePaise = parseEntryFeePaise(t.entryFee);
        var showQrSide = !useRazorpay && (qrSrc !== '#' || feePaise > 0);
        var user = window.UECAuth && typeof window.UECAuth.getUser === 'function' ? window.UECAuth.getUser() : null;
        var existing = myRegistrationsByTournament[String(t.id)] || null;

        $('.uec-reg-modal').toggleClass('is-compact', !user || Boolean(existing) || !showQrSide);

        if (useRazorpay) {
            $('#uecRegPaymentRef').hide().val('');
            $('#uecRegRazorpayPowered').show();
            $('#uecRegSubmitBtn').text('Pay ' + formatRupees(feePaise) + ' & Register');
        } else if (showQrSide) {
            $('#uecRegRazorpayPowered').hide();
            $qrBox.empty().removeClass('has-img');
            $('#uecRegQrHeading').text(t.entryFee ? ('SCAN QR · ' + t.entryFee) : 'SCAN QR');
            $('#uecRegPaymentRef').show();
            $('#uecRegSubmitBtn').text('Confirm Registration');
            if (qrSrc !== '#') {
                $qrBox.addClass('has-img').append(
                    $('<img>').attr({ src: qrSrc, alt: 'Tournament Payment QR Code' })
                );
            } else {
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
            var payId = existing.razorpayPaymentId || existing.paymentRef || '';
            var $grid = $('<div>').addClass('uec-reg-summary-grid');
            $grid.append(
                $('<div>').append($('<small>').text('Team'), $('<strong>').text(existing.teamName)),
                $('<div>').append($('<small>').text('Status'), $('<span>').addClass('uec-reg-status-pill ' + regStatusClass(existing.status)).text(existing.status || 'Pending')),
                $('<div>').append($('<small>').text('Captain IGN'), $('<strong>').text(existing.captainIgn + (existing.inGameId ? ' · ' + existing.inGameId : ''))),
                $('<div>').append($('<small>').text('WhatsApp'), $('<strong>').text(existing.contact || '—'))
            );
            if (payId) {
                $grid.append($('<div>').append($('<small>').text('Payment ID'), $('<strong>').text(payId)));
            }
            if (existing.squadPlayers) {
                $grid.append($('<div>').append($('<small>').text('Teammates'), $('<strong>').text(existing.squadPlayers)));
            }
            var $actions = $('<div>').addClass('uec-reg-actions').append(
                $('<button>').attr('type', 'button').addClass('uec-reg-btn-secondary').text('Done').on('click', closeRegistrationModal)
            );
            $('#uecRegExistingView').append($grid, $actions).show();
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
                    $('<span>').addClass('uec-t-hl-label').text('Entry Fee'),
                    $('<div>').addClass('uec-t-hl-value').text(t.entryFee || 'TBA')
                )
            );
            $body.append($highlights);

            var $footer = $('<div>').addClass('mt-auto pt-3 d-flex align-items-center justify-content-between flex-wrap').css('gap', '10px');
            var existing = myRegistrationsByTournament[String(t.id)] || null;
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
                (data.registrations || []).forEach(function (reg) {
                    myRegistrationsByTournament[String(reg.tournamentId)] = reg;
                });
                renderAllTournaments(false);
                if (activeModalTournamentId) {
                    renderRegistrationModalBody();
                }
            })
            .catch(function () {});
    }

    function renderTeam(members) {
        var $grid = $('#uecTeamGrid');
        if (!$grid.length || !members || !members.length) {
            return;
        }
        $grid.empty();
        members.forEach(function (m) {
            var $col = $('<div>').addClass('col-sm-6 col-lg-3 mb-4');
            var $card = $('<div>').addClass('uec-team-card');
            var $avatar = $('<div>').addClass('uec-team-avatar').append(
                $('<i>').addClass(m.icon || 'fas fa-gamepad')
            );
            $card.append(
                $avatar,
                $('<h4>').text(m.name),
                $('<span>').addClass('uec-team-role').text(m.role),
                $('<p>').text(m.bio || '')
            );
            $col.append($card);
            $grid.append($col);
        });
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
        } catch (_err) {}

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
                } catch (_err) {}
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
    });
})(window, jQuery);
