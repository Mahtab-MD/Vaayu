/* Vaayu Minimal Zero-CDN QR Code Generator (ISO/IEC 18004 Byte Mode, ECC-L, V1–V10)
 * Self-contained pure JS — zero external dependencies, works 100% offline.
 * Exposes window.VaayuQR = { encode, renderToCanvas, renderToSvg }.
 */
(function (global) {
  "use strict";

  // ISO/IEC 18004 Table 9 — ECC Level L for Versions 1..10
  // [ecPerBlock, g1Blocks, g1DataCW, g2Blocks, g2DataCW]
  var VERSIONS = {
    1:  [7,  1, 19,  0, 0],
    2:  [10, 1, 34,  0, 0],
    3:  [15, 1, 55,  0, 0],
    4:  [20, 1, 80,  0, 0],
    5:  [26, 1, 108, 0, 0],
    6:  [18, 2, 68,  0, 0],
    7:  [20, 2, 78,  0, 0],
    8:  [24, 2, 97,  0, 0],
    9:  [30, 2, 116, 0, 0],
    10: [18, 2, 68,  2, 69],
  };

  // ISO/IEC 18004 Table E.1 — Alignment pattern center coordinates
  var ALIGN = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
  };

  // GF(256) exp/log tables with primitive polynomial 0x11D
  var GF_EXP = new Uint8Array(512);
  var GF_LOG = new Uint8Array(256);
  (function initGF() {
    var x = 1;
    for (var i = 0; i < 255; i++) {
      GF_EXP[i] = x;
      GF_LOG[x] = i;
      x <<= 1;
      if (x & 0x100) x ^= 0x11d;
    }
    for (var j = 255; j < 512; j++) GF_EXP[j] = GF_EXP[j - 255];
  })();

  function gfMul(a, b) {
    if (a === 0 || b === 0) return 0;
    return GF_EXP[GF_LOG[a] + GF_LOG[b]];
  }

  function rsGeneratorPoly(degree) {
    var poly = [1];
    for (var i = 0; i < degree; i++) {
      var next = new Array(poly.length + 1).fill(0);
      var factor = GF_EXP[i];
      for (var j = 0; j < poly.length; j++) {
        next[j] ^= poly[j];
        next[j + 1] ^= gfMul(poly[j], factor);
      }
      poly = next;
    }
    return poly;
  }

  function rsEncode(data, ecCount) {
    var gen = rsGeneratorPoly(ecCount);
    var res = new Uint8Array(ecCount);
    for (var i = 0; i < data.length; i++) {
      var factor = data[i] ^ res[0];
      for (var j = 0; j < ecCount - 1; j++) {
        res[j] = res[j + 1] ^ gfMul(gen[j + 1], factor);
      }
      res[ecCount - 1] = gfMul(gen[ecCount], factor);
    }
    return res;
  }

  function toUtf8Bytes(str) {
    var s = String(str || "");
    if (typeof TextEncoder !== "undefined") {
      return Array.from(new TextEncoder().encode(s));
    }
    var out = [];
    for (var i = 0; i < s.length; i++) {
      var c = s.charCodeAt(i);
      if (c < 0x80) out.push(c);
      else if (c < 0x800) {
        out.push(0xc0 | (c >> 6), 0x80 | (c & 0x3f));
      } else if (c >= 0xd800 && c <= 0xdbff && i + 1 < s.length) {
        var c2 = s.charCodeAt(++i);
        var cp = 0x10000 + (((c & 0x3ff) << 10) | (c2 & 0x3ff));
        out.push(
          0xf0 | (cp >> 18),
          0x80 | ((cp >> 12) & 0x3f),
          0x80 | ((cp >> 6) & 0x3f),
          0x80 | (cp & 0x3f)
        );
      } else {
        out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 0x3f), 0x80 | (c & 0x3f));
      }
    }
    return out;
  }

  function chooseVersion(byteLen) {
    for (var v = 1; v <= 10; v++) {
      var spec = VERSIONS[v];
      var dataCW = spec[1] * spec[2] + spec[3] * spec[4];
      var countBits = v <= 9 ? 8 : 16;
      var maxBytes = Math.floor((dataCW * 8 - 4 - countBits) / 8);
      if (byteLen <= maxBytes) return v;
    }
    return 0;
  }

  function buildDataCodewords(bytes, version) {
    var spec = VERSIONS[version];
    var totalDataCW = spec[1] * spec[2] + spec[3] * spec[4];
    var totalBits = totalDataCW * 8;
    var countBits = version <= 9 ? 8 : 16;

    var bits = [];
    function pushBits(val, len) {
      for (var i = len - 1; i >= 0; i--) bits.push((val >>> i) & 1);
    }

    pushBits(0b0100, 4); // Byte mode
    pushBits(bytes.length, countBits);
    for (var i = 0; i < bytes.length; i++) pushBits(bytes[i], 8);

    // Terminator (up to 4 zero bits)
    var term = Math.min(4, totalBits - bits.length);
    pushBits(0, term);

    // Pad to byte boundary
    while (bits.length % 8 !== 0) bits.push(0);

    var codewords = [];
    for (var b = 0; b < bits.length; b += 8) {
      var cw = 0;
      for (var k = 0; k < 8; k++) cw = (cw << 1) | bits[b + k];
      codewords.push(cw);
    }

    // Pad codewords alternating 0xEC, 0x11
    var pads = [0xec, 0x11];
    var pIdx = 0;
    while (codewords.length < totalDataCW) {
      codewords.push(pads[pIdx & 1]);
      pIdx++;
    }
    return codewords;
  }

  function interleaveBlocks(dataCW, version) {
    var spec = VERSIONS[version];
    var ecCount = spec[0];
    var g1Blocks = spec[1], g1Len = spec[2];
    var g2Blocks = spec[3], g2Len = spec[4];

    var dataBlocks = [];
    var ecBlocks = [];
    var offset = 0;

    for (var i = 0; i < g1Blocks; i++) {
      var b1 = dataCW.slice(offset, offset + g1Len);
      offset += g1Len;
      dataBlocks.push(b1);
      ecBlocks.push(rsEncode(b1, ecCount));
    }
    for (var j = 0; j < g2Blocks; j++) {
      var b2 = dataCW.slice(offset, offset + g2Len);
      offset += g2Len;
      dataBlocks.push(b2);
      ecBlocks.push(rsEncode(b2, ecCount));
    }

    var out = [];
    var maxDataLen = Math.max(g1Len, g2Len);
    for (var c = 0; c < maxDataLen; c++) {
      for (var d = 0; d < dataBlocks.length; d++) {
        if (c < dataBlocks[d].length) out.push(dataBlocks[d][c]);
      }
    }
    for (var e = 0; e < ecCount; e++) {
      for (var f = 0; f < ecBlocks.length; f++) {
        out.push(ecBlocks[f][e]);
      }
    }
    return out;
  }

  function bchFormatInfo(mask) {
    // ECC-L = 01 (2 bits) + mask (3 bits)
    var data = (0b01 << 3) | (mask & 7);
    var d = data << 10;
    for (var i = 4; i >= 0; i--) {
      if ((d >>> (i + 10)) & 1) d ^= 0x537 << i;
    }
    return ((data << 10) | d) ^ 0x5412;
  }

  function bchVersionInfo(version) {
    var d = version << 12;
    for (var i = 5; i >= 0; i--) {
      if ((d >>> (i + 12)) & 1) d ^= 0x1f25 << i;
    }
    return (version << 12) | d;
  }

  function maskFn(mask, r, c) {
    switch (mask) {
      case 0: return (r + c) % 2 === 0;
      case 1: return r % 2 === 0;
      case 2: return c % 3 === 0;
      case 3: return (r + c) % 3 === 0;
      case 4: return (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0;
      case 5: return ((r * c) % 2) + ((r * c) % 3) === 0;
      case 6: return (((r * c) % 2) + ((r * c) % 3)) % 2 === 0;
      default: return (((r + c) % 2) + ((r * c) % 3)) % 2 === 0;
    }
  }

  function createMatrix(size) {
    var m = new Array(size);
    var isFunc = new Array(size);
    for (var r = 0; r < size; r++) {
      m[r] = new Uint8Array(size);
      isFunc[r] = new Uint8Array(size);
    }
    return { m: m, isFunc: isFunc, size: size };
  }

  function setFunc(ctx, r, c, val) {
    if (r < 0 || c < 0 || r >= ctx.size || c >= ctx.size) return;
    ctx.m[r][c] = val ? 1 : 0;
    ctx.isFunc[r][c] = 1;
  }

  function drawFinder(ctx, top, left) {
    for (var r = -1; r <= 7; r++) {
      for (var c = -1; c <= 7; c++) {
        var dark = false;
        if (r >= 0 && r <= 6 && c >= 0 && c <= 6) {
          var border = r === 0 || r === 6 || c === 0 || c === 6;
          var inner = r >= 2 && r <= 4 && c >= 2 && c <= 4;
          dark = border || inner;
        }
        setFunc(ctx, top + r, left + c, dark);
      }
    }
  }

  function drawAlignment(ctx, cr, cc) {
    for (var r = -2; r <= 2; r++) {
      for (var c = -2; c <= 2; c++) {
        var dist = Math.max(Math.abs(r), Math.abs(c));
        setFunc(ctx, cr + r, cc + c, dist !== 1);
      }
    }
  }

  function placeFunctionPatterns(ctx, version) {
    var n = ctx.size;
    drawFinder(ctx, 0, 0);
    drawFinder(ctx, 0, n - 7);
    drawFinder(ctx, n - 7, 0);

    // Timing patterns
    for (var i = 8; i < n - 8; i++) {
      var t = i % 2 === 0;
      setFunc(ctx, 6, i, t);
      setFunc(ctx, i, 6, t);
    }

    // Alignment patterns
    var centers = ALIGN[version];
    for (var a = 0; a < centers.length; a++) {
      for (var b = 0; b < centers.length; b++) {
        var r = centers[a], c = centers[b];
        if ((r === 6 && c === 6) || (r === 6 && c === n - 7) || (r === n - 7 && c === 6)) continue;
        drawAlignment(ctx, r, c);
      }
    }

    // Reserve format info cells
    for (var f = 0; f <= 8; f++) {
      if (f !== 6) {
        setFunc(ctx, 8, f, false);
        setFunc(ctx, f, 8, false);
      }
    }
    for (var g = 0; g < 8; g++) {
      setFunc(ctx, 8, n - 1 - g, false);
      if (g < 7) setFunc(ctx, n - 1 - g, 8, false);
    }
    // Dark module
    setFunc(ctx, n - 8, 8, true);

    // Version info for V7+
    if (version >= 7) {
      var vBits = bchVersionInfo(version);
      for (var vi = 0; vi < 18; vi++) {
        var bit = ((vBits >>> vi) & 1) === 1;
        var row = n - 11 + (vi % 3);
        var col = Math.floor(vi / 3);
        setFunc(ctx, row, col, bit);
        setFunc(ctx, col, row, bit);
      }
    }
  }

  function writeFormatInfo(ctx, mask) {
    var n = ctx.size;
    var bits = bchFormatInfo(mask);
    // Top-left around finder
    for (var i = 0; i <= 5; i++) setFunc(ctx, 8, i, ((bits >>> (14 - i)) & 1) === 1);
    setFunc(ctx, 8, 7, ((bits >>> 8) & 1) === 1);
    setFunc(ctx, 8, 8, ((bits >>> 7) & 1) === 1);
    setFunc(ctx, 7, 8, ((bits >>> 6) & 1) === 1);
    for (var j = 0; j <= 5; j++) setFunc(ctx, 5 - j, 8, ((bits >>> (5 - j)) & 1) === 1);
    // Mirror copies
    for (var k = 0; k < 7; k++) setFunc(ctx, n - 1 - k, 8, ((bits >>> (14 - k)) & 1) === 1);
    for (var p = 0; p < 8; p++) setFunc(ctx, 8, n - 8 + p, ((bits >>> (7 - p)) & 1) === 1);
    setFunc(ctx, n - 8, 8, true);
  }

  function placeData(ctx, allCodewords, mask) {
    var n = ctx.size;
    var bitIdx = 0;
    var totalBits = allCodewords.length * 8;
    var upward = true;

    for (var right = n - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      for (var step = 0; step < n; step++) {
        var r = upward ? n - 1 - step : step;
        for (var dx = 0; dx < 2; dx++) {
          var c = right - dx;
          if (ctx.isFunc[r][c]) continue;
          var bit = false;
          if (bitIdx < totalBits) {
            bit = ((allCodewords[bitIdx >>> 3] >>> (7 - (bitIdx & 7))) & 1) === 1;
            bitIdx++;
          }
          if (maskFn(mask, r, c)) bit = !bit;
          ctx.m[r][c] = bit ? 1 : 0;
        }
      }
      upward = !upward;
    }
  }

  function penaltyScore(m, n) {
    var score = 0;
    var r, c, run, prev, val;

    // Rule 1: runs of 5+ same color in rows and cols
    for (r = 0; r < n; r++) {
      prev = m[r][0]; run = 1;
      for (c = 1; c < n; c++) {
        val = m[r][c];
        if (val === prev) run++;
        else { if (run >= 5) score += 3 + (run - 5); prev = val; run = 1; }
      }
      if (run >= 5) score += 3 + (run - 5);
    }
    for (c = 0; c < n; c++) {
      prev = m[0][c]; run = 1;
      for (r = 1; r < n; r++) {
        val = m[r][c];
        if (val === prev) run++;
        else { if (run >= 5) score += 3 + (run - 5); prev = val; run = 1; }
      }
      if (run >= 5) score += 3 + (run - 5);
    }

    // Rule 2: 2x2 blocks of same color
    for (r = 0; r < n - 1; r++) {
      for (c = 0; c < n - 1; c++) {
        var sum = m[r][c] + m[r][c + 1] + m[r + 1][c] + m[r + 1][c + 1];
        if (sum === 0 || sum === 4) score += 3;
      }
    }

    // Rule 4: dark module balance
    var dark = 0;
    for (r = 0; r < n; r++) {
      for (c = 0; c < n; c++) dark += m[r][c];
    }
    var pct = (dark * 100) / (n * n);
    score += Math.floor(Math.abs(pct - 50) / 5) * 10;
    return score;
  }

  function encode(text) {
    var bytes = toUtf8Bytes(text);
    var version = chooseVersion(bytes.length);
    if (!version) {
      throw new Error("QR payload too long (max 271 UTF-8 bytes for V10-L).");
    }
    var dataCW = buildDataCodewords(bytes, version);
    var allCW = interleaveBlocks(dataCW, version);
    var size = version * 4 + 17;

    var bestMask = 0;
    var bestScore = Infinity;
    var bestMatrix = null;

    for (var mask = 0; mask < 8; mask++) {
      var ctx = createMatrix(size);
      placeFunctionPatterns(ctx, version);
      writeFormatInfo(ctx, mask);
      placeData(ctx, allCW, mask);
      var sc = penaltyScore(ctx.m, size);
      if (sc < bestScore) {
        bestScore = sc;
        bestMask = mask;
        bestMatrix = ctx.m;
      }
    }
    return { version: version, mask: bestMask, size: size, modules: bestMatrix };
  }

  function renderToCanvas(canvas, text, opts) {
    opts = opts || {};
    var qr = encode(text);
    var margin = typeof opts.margin === "number" ? opts.margin : 4;
    var totalMods = qr.size + margin * 2;
    var targetPx = typeof opts.size === "number" ? opts.size : 220;
    var scale = Math.max(2, Math.floor(targetPx / totalMods));
    var px = totalMods * scale;

    canvas.width = px;
    canvas.height = px;
    var ctx = canvas.getContext("2d");
    ctx.fillStyle = opts.bg || "#FFFFFF";
    ctx.fillRect(0, 0, px, px);
    ctx.fillStyle = opts.fg || "#0B3D5C";
    for (var r = 0; r < qr.size; r++) {
      for (var c = 0; c < qr.size; c++) {
        if (qr.modules[r][c]) {
          ctx.fillRect((c + margin) * scale, (r + margin) * scale, scale, scale);
        }
      }
    }
    return qr;
  }

  function renderToSvg(text, opts) {
    opts = opts || {};
    var qr = encode(text);
    var margin = typeof opts.margin === "number" ? opts.margin : 4;
    var totalMods = qr.size + margin * 2;
    var fg = opts.fg || "#0B3D5C";
    var bg = opts.bg || "#FFFFFF";
    var path = [];
    for (var r = 0; r < qr.size; r++) {
      for (var c = 0; c < qr.size; c++) {
        if (qr.modules[r][c]) {
          path.push("M" + (c + margin) + "," + (r + margin) + "h1v1h-1z");
        }
      }
    }
    return (
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + totalMods + " " + totalMods +
      '" shape-rendering="crispEdges">' +
      '<rect width="100%" height="100%" fill="' + bg + '"/>' +
      '<path d="' + path.join("") + '" fill="' + fg + '"/>' +
      "</svg>"
    );
  }

  global.VaayuQR = {
    encode: encode,
    renderToCanvas: renderToCanvas,
    renderToSvg: renderToSvg,
  };
})(typeof window !== "undefined" ? window : globalThis);
