(function (window) {
    "use strict";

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

    function generateQrSvg(text, ariaLabel) {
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
        var label = String(ariaLabel || 'UPI Payment QR Code').replace(/"/g, '&quot;');
        return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + size + ' ' + size + '" shape-rendering="crispEdges" aria-label="' + label + '">' +
            '<rect width="' + size + '" height="' + size + '" fill="#ffffff"/>' +
            '<path d="' + paths.join('') + '" fill="#0b0e18"/>' +
            '</svg>';
    }

    window.UECQr = {
        generateSvg: generateQrSvg
    };
})(window);
