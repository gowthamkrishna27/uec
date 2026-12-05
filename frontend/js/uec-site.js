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

    function renderTournaments(items) {
        var $grid = $('#uecTournamentsGrid');
        if (!$grid.length || !items || !items.length) {
            return;
        }
        $grid.empty();
        items.forEach(function (t) {
            var $col = $('<div>').addClass('col-lg-6 col-md-6 mb-4');
            var $card = $('<div>').addClass('h-100 d-flex flex-column p-4 uec-live-tournament-card');
            var $top = $('<div>').addClass('d-flex justify-content-between align-items-center mb-3');
            $top.append(
                $('<span>').addClass('uec-blog-tag mb-0').text(t.game || 'UEC'),
                $('<span>').addClass('uec-tournament-badge').text(t.status || 'Upcoming')
            );

            var $body = $('<div>');
            $body.append($('<h3>').addClass('text-white mb-2').text(t.title));
            if (t.schedule) {
                $body.append($('<p>').addClass('mb-1').css('color', '#bebebe').text('Schedule: ' + t.schedule));
            }
            if (t.prize) {
                $body.append($('<p>').addClass('mb-3').css('color', '#9aa0ad').text(t.prize));
            }

            var href = safeUrl(t.registerUrl);
            var $cta = $('<a>')
                .addClass('btn_1 mt-auto align-self-start')
                .attr('href', href === '#' ? 'chat.html' : href)
                .text(href === '#' ? 'JOIN VIA CHAT' : 'REGISTER');
            if (href !== '#' && /^https?:\/\//i.test(href)) {
                $cta.attr({ target: '_blank', rel: 'noopener noreferrer' });
            }

            $card.append($top, $body, $cta);
            $col.append($card);
            $grid.append($col);
        });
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

        var cachedPosts = [];

        window.UECAuth.apiFetch('/api/site-data')
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (data) {
                if (!data) {
                    return;
                }
                applySiteSettings(data.settings);
                renderTournaments(data.tournaments);
                renderTeam(data.team);
                cachedPosts = data.blog || [];
                renderBlogPosts(cachedPosts, '');
            })
            .catch(function () {});

        $('#uecBlogSearchForm').on('submit', function (e) {
            e.preventDefault();
            renderBlogPosts(cachedPosts, $('#uecBlogSearchInput').val());
        });

        $('#uecBlogSearchInput').on('input', function () {
            renderBlogPosts(cachedPosts, $(this).val());
        });
    });
})(window, jQuery);
