// Pictures of the cards, and the ways out for them. render.py puts this file
// into the page's script.
//
// A picture is drawn with canvas 2D from a card's finished content: the same
// elements the page shows, read for their text and laid out again at 1080 by
// 1920, over the card's own gradient. Nothing is loaded, and nothing leaves the
// page except through the button that was pressed.
function createPictures() {
  var WIDTH = 1080;
  var HEIGHT = 1920;
  var UNIT = WIDTH / 24; // the card's em, as in the page
  var SIDE = 1.8 * UNIT;
  var TOP = 2.4 * UNIT;
  var BOTTOM = 3.4 * UNIT; // room for the signature
  var INK = "#141018";
  var CYAN = "#7df9ff";
  var FAMILY = 'system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", ' +
    'Roboto, Helvetica, Arial, sans-serif, "Apple Color Emoji", ' +
    '"Segoe UI Emoji", "Noto Color Emoji"';
  var RIGHT_TO_LEFT = /[֐-ࣿיִ-﷿ﹰ-ﻼ]/;

  var context = null; // of the picture being drawn

  function use(style) {
    context.font = style.weight + " " + style.size.toFixed(2) + "px " + FAMILY;
    if ("letterSpacing" in context) {
      context.letterSpacing = ((style.spacing || 0) * style.size).toFixed(2) + "px";
    }
  }

  function width(text) { return context.measureText(text).width; }

  // What a reader sees as characters, so that no emoji is cut in two.
  function characters(text) {
    if (window.Intl && Intl.Segmenter) {
      return Array.from(new Intl.Segmenter().segment(text), function (part) {
        return part.segment;
      });
    }
    return Array.from(text);
  }

  // [what goes before it on the same line, piece]: words, and the parts of
  // hyphenated words, which a line may also end between.
  function pieces(text) {
    var found = [];
    text.split(/\s+/).filter(Boolean).forEach(function (word) {
      word.match(/-*[^-]+-*|-+/g).forEach(function (part, i) {
        found.push([i ? "" : " ", part]);
      });
    });
    return found;
  }

  // Break text into lines no wider than max, inside words only if need be.
  function wrap(text, max) {
    var lines = [];
    var line = "";
    pieces(text).forEach(function (piece) {
      var word = piece[1];
      var joined = line ? line + piece[0] + word : word;
      if (width(joined) <= max) {
        line = joined;
        return;
      }
      if (line) { lines.push(line); }
      line = "";
      if (width(word) <= max) {
        line = word;
        return;
      }
      characters(word).forEach(function (character) {
        if (line && width(line + character) > max) {
          lines.push(line);
          line = "";
        }
        line += character;
      });
    });
    if (line) { lines.push(line); }
    return lines;
  }

  function cut(lines, count, max) {
    if (lines.length <= count) { return lines; }
    var kept = lines.slice(0, count);
    var last = characters(kept[count - 1]);
    while (last.length && width(last.join("") + "…") > max) { last.pop(); }
    kept[count - 1] = last.join("") + "…";
    return kept;
  }

  // A block of text: shrunk to fit its lines if "fit", and only then cut.
  function text(value, max, style) {
    var size = style.size;
    var lines;
    var shrink = 1;
    for (;;) {
      use({ weight: style.weight, size: size * shrink, spacing: style.spacing });
      lines = wrap(value, max);
      var whole = lines.length <= style.lines &&
        (style.lines > 1 || width(value) <= max);
      if (whole || !style.fit || shrink <= .7) { break; }
      shrink -= .07;
    }
    size *= shrink;
    lines = cut(lines, style.lines, max);
    var step = size * style.leading;
    var used = {
      weight: style.weight, size: size, spacing: style.spacing
    };
    return {
      height: step * lines.length,
      width: lines.reduce(function (most, line) { return Math.max(most, width(line)); }, 0),
      paint: function (x, y, color, align) {
        use(used);
        context.fillStyle = color || "#fff";
        context.globalAlpha = style.alpha || 1;
        context.textBaseline = "middle";
        context.textAlign = align || "left";
        lines.forEach(function (line, i) {
          var right = RIGHT_TO_LEFT.test(line);
          context.direction = right ? "rtl" : "ltr";
          var at = x;
          // Right-to-left lines of a left-aligned block keep to its right.
          if (right && !align) {
            context.textAlign = "right";
            at = x + max;
          } else {
            context.textAlign = align || "left";
          }
          context.fillText(line, at, y + step * (i + .5));
        });
        context.direction = "ltr";
        context.globalAlpha = 1;
      }
    };
  }

  function rounded(x, y, w, h, radius) {
    var r = Math.min(radius, w / 2, h / 2);
    context.beginPath();
    context.moveTo(x + r, y);
    context.arcTo(x + w, y, x + w, y + h, r);
    context.arcTo(x + w, y + h, x, y + h, r);
    context.arcTo(x, y + h, x, y, r);
    context.arcTo(x, y, x + w, y, r);
    context.closePath();
  }

  function box(x, y, w, h, radius, color) {
    rounded(x, y, w, h, radius);
    context.fillStyle = color;
    context.fill();
  }

  // ----------------------------------------------------------------- blocks

  // One kind of line of text, in ems of the card.
  var STYLES = {
    kicker: { size: .8, weight: 800, leading: 1.3, spacing: .16, alpha: .85, lines: 3, upper: true },
    title: { size: 2.2, weight: 900, leading: 1.08, spacing: -.03, lines: 6 },
    verdict: { size: 1.05, weight: 600, leading: 1.35, alpha: .94, lines: 6 },
    big: { size: 1.5, weight: 800, leading: 1.2, lines: 4 },
    note: { size: .95, weight: 400, leading: 1.4, alpha: .88, lines: 4 },
    "hero-name": { size: 3, weight: 900, leading: 1.12, spacing: -.03, lines: 3, fit: true },
    huge: { size: 5.4, weight: 900, leading: 1, spacing: -.05, lines: 1, fit: true }
  };

  function scaled(style, u, size) {
    var made = {};
    Object.keys(style).forEach(function (key) { made[key] = style[key]; });
    made.size = (size || style.size) * u;
    return made;
  }

  function line(node, kind, u, max) {
    var style = STYLES[kind];
    var value = node.textContent;
    var size = null;
    if (kind === "huge") {
      size = node.classList.contains("long") ? 4
        : node.classList.contains("mid") ? 4.2 : null;
    }
    var made = text(style.upper ? value.toUpperCase() : value, max, scaled(style, u, size));
    return { height: made.height, paint: function (x, y) { made.paint(x, y); } };
  }

  function row(node, first, u, max) {
    var color = first ? INK : "#fff";
    var padX = .8 * u;
    var padY = (first ? .75 : .5) * u;
    var gap = .7 * u;
    var rankWidth = (first ? 1.3 : 1.3) * u;
    var rank = text(node.querySelector(".rank").textContent, rankWidth,
      { size: (first ? 1.75 : 1.3) * u, weight: 900, leading: 1.2, lines: 1, fit: true });
    var value = text(node.querySelector(".value").textContent, max * .4,
      { size: (first ? 1.2 : 1.05) * u, weight: first ? 900 : 800, leading: 1.2, lines: 1, fit: true });
    var room = max - 2 * padX - rankWidth - value.width - 2 * gap;
    var parts = [];
    var emoji = node.querySelector(".emoji");
    var label = node.querySelector(".label");
    var sub = node.querySelector(".sub");
    if (emoji) {
      parts.push(text(emoji.textContent, room,
        { size: (first ? 1.85 : 1.55) * u, weight: 400, leading: 1.3, lines: 1 }));
    } else if (label) {
      parts.push(text(label.textContent, room, {
        size: (first ? 1.22 : 1.1) * u, weight: first ? 900 : 800, leading: 1.25,
        lines: label.classList.contains("clamp") ? 2 : 1, fit: true
      }));
    }
    if (sub) {
      parts.push(text(sub.textContent, room,
        { size: .72 * u, weight: 400, leading: 1.4, alpha: .78, lines: 2 }));
    }
    var inner = parts.reduce(function (sum, part) { return sum + part.height; }, 0);
    var height = 2 * padY + Math.max(inner, rank.height, value.height);
    return {
      height: height,
      paint: function (x, y) {
        if (first) {
          context.shadowColor = "rgba(0, 0, 0, .3)";
          context.shadowBlur = 1.4 * u;
          context.shadowOffsetY = .5 * u;
        }
        box(x, y, max, height, .9 * u, first ? "#fff" : "rgba(0, 0, 0, .26)");
        context.shadowColor = "transparent";
        context.shadowBlur = context.shadowOffsetY = 0;
        var middle = y + height / 2;
        rank.paint(x + padX + rankWidth / 2, middle - rank.height / 2, color, "center");
        var at = middle - inner / 2;
        parts.forEach(function (part) {
          part.paint(x + padX + rankWidth + gap, at, color);
          at += part.height;
        });
        value.paint(x + max - padX, middle - value.height / 2, color, "right");
      }
    };
  }

  // Blocks one under another, "gap" apart.
  function column(blocks, gap) {
    return {
      height: blocks.reduce(function (sum, block, i) {
        return sum + block.height + (i ? gap : 0) + (block.after || 0);
      }, 0),
      paint: function (x, y) {
        blocks.forEach(function (block) {
          block.paint(x, y);
          y += block.height + gap + (block.after || 0);
        });
      }
    };
  }

  function list(node, u, max) {
    return column(Array.from(node.children, function (item, i) {
      var made = row(item, !i, u, max);
      made.after = i ? 0 : .15 * u;
      return made;
    }), .45 * u);
  }

  function tile(node, u, max) {
    var padX = .8 * u;
    var padY = .65 * u;
    var label = node.querySelector(".sub");
    var value = node.querySelector(".label");
    var name = text(label.textContent.toUpperCase(), max - 2 * padX,
      { size: .72 * u, weight: 700, leading: 1.4, spacing: .1, alpha: .78, lines: 2, fit: true });
    var main = text(value.textContent, max - 2 * padX, {
      size: 1.35 * u, weight: 800, leading: 1.25,
      lines: value.classList.contains("clamp") ? 2 : 1, fit: true
    });
    var natural = 2 * padY + name.height + main.height;
    return {
      height: natural,
      paint: function (x, y, height) {
        box(x, y, max, height, .9 * u, "rgba(0, 0, 0, .3)");
        var edge = node.classList.contains("sent") ? "#fff"
          : node.classList.contains("received") ? CYAN : null;
        if (edge) {
          context.save();
          rounded(x, y, max, height, .9 * u);
          context.clip();
          context.fillStyle = edge;
          context.fillRect(x, y + height - .22 * u, max, .22 * u);
          context.restore();
        }
        name.paint(x + padX, y + padY);
        main.paint(x + padX, y + padY + name.height);
      }
    };
  }

  function pair(node, u, max) {
    var gap = .55 * u;
    var half = (max - gap) / 2;
    var rows = [];
    var open = null; // a row with its right half free
    Array.from(node.children).forEach(function (child) {
      if (child.classList.contains("wide")) {
        rows.push([[0, tile(child, u, max)]]);
        open = null;
      } else if (open) {
        open.push([half + gap, tile(child, u, half)]);
        open = null;
      } else {
        open = [[0, tile(child, u, half)]];
        rows.push(open);
      }
    });
    return column(rows.map(function (cells) {
      var height = Math.max.apply(null, cells.map(function (cell) { return cell[1].height; }));
      return {
        height: height,
        paint: function (x, y) {
          cells.forEach(function (cell) { cell[1].paint(x + cell[0], y, height); });
        }
      };
    }), gap);
  }

  function split(node, u, max) {
    var share = parseFloat(node.querySelector(".out").style.width) / 100;
    var height = 1.1 * u;
    return {
      height: height,
      paint: function (x, y) {
        context.save();
        rounded(x, y, max, height, height / 2);
        context.clip();
        context.fillStyle = "rgba(0, 0, 0, .3)";
        context.fillRect(x, y, max, height);
        var sent = max * share;
        if (sent > 0) { box(x, y, sent, height, height / 2, "#fff"); }
        var rest = max - sent - .15 * u;
        if (rest > 0) { box(x + max - rest, y, rest, height, height / 2, CYAN); }
        context.restore();
      }
    };
  }

  function hero(node, u, max) {
    var emoji = text(node.querySelector(".hero-emoji").textContent, max,
      { size: 5.4 * u, weight: 400, leading: 1.15, lines: 1 });
    return {
      height: emoji.height,
      paint: function (x, y) { emoji.paint(x + max / 2, y, "#fff", "center"); }
    };
  }

  // The finished content of a card, block by block. Teasers and hints are only
  // for watching, and a "brand" heading would repeat the label under the picture.
  function blocks(content, u, max) {
    var made = [];
    Array.from(content.children).forEach(function (node) {
      var has = function (name) { return node.classList.contains(name); };
      if (has("swap")) { node = node.querySelector(".title:not(.teaser)"); }
      if (has("hint") || has("brand")) { return; }
      if (has("list")) {
        made.push(list(node, u, max));
      } else if (has("pair")) {
        made.push(pair(node, u, max));
      } else if (has("split")) {
        made.push(split(node, u, max));
      } else if (has("hero")) {
        made.push(hero(node, u, max));
      } else {
        var kind = ["kicker", "hero-name", "huge", "title", "verdict", "big", "note"]
          .filter(function (name) { return node.classList.contains(name); })[0];
        if (kind) { made.push(line(node, kind, u, max)); }
      }
    });
    return made;
  }

  // ------------------------------------------------------------- background

  // A computed CSS linear-gradient, drawn as CSS would draw it.
  function gradient(css) {
    var turned = /linear-gradient\(\s*(-?[\d.]+)deg/.exec(css);
    var angle = (turned ? Number(turned[1]) : 180) * Math.PI / 180;
    var x = Math.sin(angle);
    var y = -Math.cos(angle);
    var half = (Math.abs(WIDTH * x) + Math.abs(HEIGHT * y)) / 2;
    var made = context.createLinearGradient(
      WIDTH / 2 - x * half, HEIGHT / 2 - y * half,
      WIDTH / 2 + x * half, HEIGHT / 2 + y * half);
    var pattern = /(rgba?\([^)]*\))(?:\s+([\d.]+)%)?/g;
    var stops = [];
    var found;
    while ((found = pattern.exec(css))) {
      stops.push([found[1], found[2] === undefined ? null : found[2] / 100]);
    }
    stops.forEach(function (stop, i) {
      var at = stop[1];
      if (at === null) { at = stops.length > 1 ? i / (stops.length - 1) : 0; }
      made.addColorStop(at, stop[0]);
    });
    return stops.length ? made : "#0b0b0f";
  }

  // The three soft shapes every card has.
  function shapes() {
    function circle(x, y, radius) {
      context.beginPath();
      context.arc(x * UNIT, y * UNIT, radius * UNIT, 0, 2 * Math.PI);
    }
    circle(22, 2, 9);
    context.fillStyle = "rgba(255, 255, 255, .11)";
    context.fill();
    circle(2, 41.7, 5.9);
    context.strokeStyle = "rgba(0, 0, 0, .13)";
    context.lineWidth = 2.2 * UNIT;
    context.stroke();
    circle(23.5, 29, 2.5);
    context.fillStyle = "rgba(255, 255, 255, .07)";
    context.fill();
  }

  return {
    width: WIDTH,
    height: HEIGHT,

    // content is a card's finished .content element, background the card's
    // computed gradient.
    draw: function (content, background, signature) {
      var canvas = document.createElement("canvas");
      canvas.width = WIDTH;
      canvas.height = HEIGHT;
      context = canvas.getContext("2d");
      context.fillStyle = gradient(background);
      context.fillRect(0, 0, WIDTH, HEIGHT);
      shapes();
      var max = WIDTH - 2 * SIDE;
      var room = HEIGHT - TOP - BOTTOM;
      var all;
      for (var zoom = 1; ; zoom -= .04) {
        all = column(blocks(content, UNIT * zoom, max), .95 * UNIT * zoom);
        if (all.height <= room || zoom <= .6) { break; }
      }
      all.paint(SIDE, TOP + Math.max(0, (room - all.height) / 2));
      text(signature, max, { size: .75 * UNIT, weight: 800, leading: 1.3, spacing: .1, alpha: .7, lines: 1, fit: true })
        .paint(WIDTH / 2, HEIGHT - 2.4 * UNIT, "#fff", "center");
      context = null;
      return canvas;
    }
  };
}

// The ways out for a picture: the macOS app if the page is in it, else whatever
// the browser offers. Saving always works.
function createSharer() {
  var app = window.webkit && window.webkit.messageHandlers &&
    window.webkit.messageHandlers.imageExport;
  var FAILED = "That didn't work. Save PNG may still.";
  var DONE = { copied: "Copied.", saved: "Saved.", shared: "Shared.", cancelled: "" };

  function canCopy() {
    return !!(window.isSecureContext && navigator.clipboard &&
      navigator.clipboard.write && window.ClipboardItem);
  }

  function canShare() {
    try {
      return !!(navigator.share && navigator.canShare &&
        navigator.canShare({ files: [new File([""], "card.png", { type: "image/png" })] }));
    } catch (error) {
      return false;
    }
  }

  var can = { copy: !!app || canCopy(), save: true, share: !!app || canShare() };
  var missing = [can.copy ? null : "copy", can.share ? null : "share"].filter(Boolean);

  // Made at once, not in a callback, so that the click still counts for the
  // clipboard and the share sheet.
  function bytes(base64) {
    var binary = atob(base64);
    var made = new Uint8Array(binary.length);
    for (var i = 0; i < binary.length; i++) { made[i] = binary.charCodeAt(i); }
    return made;
  }

  function download(blob, name) {
    var address = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = address;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(function () { URL.revokeObjectURL(address); }, 60000);
  }

  function browser(action, base64, name) {
    var blob = new Blob([bytes(base64)], { type: "image/png" });
    if (action === "save") {
      download(blob, name);
      return Promise.resolve("Saved to your downloads.");
    }
    if (action === "copy") {
      return navigator.clipboard.write([new ClipboardItem({ "image/png": blob })])
        .then(function () { return DONE.copied; },
          function () { return "Copying was blocked. Save PNG still works."; });
    }
    var file = new File([blob], name, { type: "image/png" });
    return navigator.share({ files: [file] }).then(function () { return DONE.shared; },
      function (error) { return error && error.name === "AbortError" ? "" : FAILED; });
  }

  return {
    can: can,
    note: missing.length
      ? "This browser can't " + missing.join(" or ") + " pictures; Save PNG works."
      : "",
    // Whether an action leaves something open until it is done.
    opens: function (action) { return app ? action !== "copy" : action === "share"; },
    // action is "copy", "save" or "share". Resolves to a line to show.
    send: function (action, canvas, name) {
      try {
        var base64 = canvas.toDataURL("image/png").split(",")[1];
        if (!app) { return browser(action, base64, name); }
        return app.postMessage({ action: action, png: base64 })
          .then(function (reply) { return DONE[reply] || ""; },
            function () { return FAILED; });
      } catch (error) {
        return Promise.resolve(FAILED);
      }
    }
  };
}
