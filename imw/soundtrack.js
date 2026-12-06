// The story's soundtrack: original music, made on the spot with the Web Audio
// API. Nothing is recorded or loaded. render.py puts this file into the page's
// script.
//
// A card's music is a list of events, timed in seconds on the card's own clock.
// While the story plays, they are handed to the audio clock a little ahead of
// time. Pausing throws away whatever is sounding or waiting, and resuming
// schedules afresh from wherever the card's clock stands, so the two stay
// together.
//
// "Context" is the AudioContext constructor, or nothing: then, or if audio fails
// in any way, every call here does nothing and the story plays silently.
function createSoundtrack(Context) {
  var CARD = 10; // seconds of music a card can have
  var AHEAD = .2; // how far ahead events are scheduled
  var EVERY = 30; // milliseconds between looks at the clock
  var DRIFT = .15; // how far the two clocks may part before starting over
  var WIND = .34; // the tape sound; a new card's music waits for it
  var LEVEL = .5; // output, after the limiter

  var SCALES = {
    major: [0, 2, 4, 5, 7, 9, 11],
    minor: [0, 2, 3, 5, 7, 8, 10],
    dorian: [0, 2, 3, 5, 7, 9, 10],
    lydian: [0, 2, 4, 6, 7, 9, 11],
    mixolydian: [0, 2, 4, 5, 7, 9, 10]
  };

  // One song a card. Drum, bass and stab patterns are one bar of sixteenths; in
  // the bass, r is the chord's root, o its octave and 5 its fifth. A melody is
  // two bars of [sixteenth, scale degree, length in sixteenths].
  var SONGS = {
    intro: {
      bpm: 112, root: 60, scale: "major", chords: [0, 5, 3, 4], lead: "pluck",
      kick: "x.......x.x.....", clap: "....x.......x...", hat: "..x...x...x...x.",
      bass: "r.....r.o.....r.", stab: "......x.......x.",
      melody: [[0, 7, 2], [3, 9, 2], [6, 11, 3], [10, 9, 2], [13, 8, 3],
        [16, 7, 2], [19, 11, 2], [22, 12, 4], [28, 9, 3]]
    },
    total: {
      bpm: 120, root: 62, scale: "major", chords: [0, 3, 5, 4], lead: "square",
      kick: "x...x...x...x...", clap: "....x.......x...", hat: "..x...x...x...x.",
      bass: "r.r...o.r.r..5o.", stab: "...x.....x......",
      melody: [[0, 11, 3], [4, 9, 2], [6, 7, 2], [11, 9, 4],
        [16, 12, 3], [20, 11, 2], [22, 9, 2], [26, 8, 5]]
    },
    contacts: {
      bpm: 124, root: 57, scale: "mixolydian", chords: [0, 6, 3, 0], lead: "pluck",
      kick: "x..x..x...x.x...", clap: "....x.......x...", hat: "x.x.x.x.x.x.x.xx",
      bass: "r..r..o...r.5.r.", stab: "..x.....x.....x.",
      melody: [[2, 7, 2], [4, 9, 2], [7, 11, 3], [12, 14, 3],
        [18, 13, 2], [20, 11, 2], [23, 9, 3], [28, 11, 4]]
    },
    groups: {
      bpm: 116, root: 55, scale: "major", chords: [0, 2, 3, 4], lead: "square",
      swing: .22,
      kick: "x.....x.x...x...", clap: "....x..x....x..x", hat: "..x...x...x...xx",
      bass: "r..r..5.r..r..o.", stab: ".....x.......x..",
      melody: [[0, 9, 1], [2, 9, 1], [4, 11, 3], [10, 12, 2], [13, 11, 3],
        [16, 8, 1], [18, 8, 1], [20, 9, 3], [26, 7, 5]]
    },
    emojis: {
      bpm: 128, root: 64, scale: "lydian", chords: [0, 1, 0, 4], lead: "square",
      kick: "x...x...x...x..x", clap: "....x.......x...", hat: "x.xxx.x.x.xxx.x.",
      bass: "r.o.r.o.r.o.r.o.", stab: "..x...x...x...x.",
      melody: [[0, 14, 1], [3, 11, 1], [6, 14, 1], [8, 15, 2], [12, 11, 2],
        [16, 12, 1], [19, 10, 1], [22, 12, 1], [24, 14, 3], [29, 9, 2]]
    },
    words: {
      bpm: 100, root: 53, scale: "dorian", chords: [0, 3, 6, 3], lead: "bell",
      swing: .3,
      kick: "x......x..x.....", snare: "........x.......", hat: "x.x.x.x.x.x.x.x.",
      bass: "r.....r...5...o.", stab: "....x........x..",
      melody: [[0, 11, 4], [6, 9, 2], [10, 7, 4], [18, 8, 3], [22, 10, 2], [26, 9, 6]]
    },
    style: {
      bpm: 114, root: 61, scale: "mixolydian", chords: [0, 3, 4, 6], lead: "pluck",
      swing: .12,
      kick: "x.....x.x.....x.", clap: "....x.......x...", hat: "x.xxx.x.x.xxx.xx",
      bass: "r...o.r...5.r.o.", stab: "..x......x....x.",
      melody: [[0, 9, 2], [2, 11, 1], [3, 9, 1], [6, 13, 3], [12, 11, 3],
        [16, 10, 2], [18, 12, 1], [19, 10, 1], [22, 9, 3], [27, 7, 4]]
    },
    early_bird: {
      bpm: 104, root: 58, scale: "major", chords: [3, 0, 4, 5], lead: "bell",
      kick: "x.......x.......", clap: "............x...", hat: "x.x.x.x.x.x.x.x.",
      bass: "r.......5...o...", stab: "..x...x...x...x.",
      melody: [[0, 9, 2], [2, 11, 2], [4, 14, 4], [12, 13, 4],
        [16, 11, 2], [18, 12, 2], [20, 16, 4], [28, 14, 4]]
    },
    three_am: {
      bpm: 72, root: 52, scale: "minor", chords: [0, 5, 2, 6], lead: "bell",
      calm: true,
      kick: "x.........x.....", rim: "........x.......", hat: "....x.......x...",
      bass: "r...............", stab: "................",
      melody: [[2, 11, 6], [10, 9, 6], [20, 13, 4], [26, 11, 6]]
    },
    reply: {
      bpm: 108, root: 56, scale: "dorian", chords: [0, 6, 3, 4], lead: "pluck",
      swing: .18,
      kick: "x...x.....x.x...", clap: "....x.......x...", hat: "x.x.x.xxx.x.x.x.",
      bass: "r..o..r...r.5.o.", stab: "...x......x..x..",
      melody: [[0, 11, 2], [3, 11, 2], [6, 13, 3], [10, 10, 4],
        [16, 9, 2], [19, 9, 2], [22, 11, 3], [26, 14, 5]]
    },
    initiator: {
      bpm: 126, root: 59, scale: "major", chords: [5, 3, 0, 4], lead: "pluck",
      kick: "x...x...x...x...", clap: "....x.......x...", hat: "..xx..x...xx..x.",
      bass: "r.rr..r.o.rr..5.", stab: "x.....x.....x...",
      melody: [[0, 12, 2], [2, 11, 2], [6, 9, 3], [12, 12, 2],
        [16, 10, 2], [18, 9, 2], [22, 7, 3], [28, 11, 4]]
    },
    busiest_day: {
      bpm: 134, root: 54, scale: "minor", chords: [0, 5, 6, 4], lead: "saw",
      kick: "x...x...x...x.x.", clap: "....x.......x...", hat: "xxxxxxxxxxxxxxxx",
      bass: "r.r.r.r.o.r.r.o.", stab: "..x..x....x..x..",
      melody: [[0, 7, 2], [3, 7, 2], [6, 11, 2], [8, 12, 3], [12, 9, 3],
        [16, 7, 2], [19, 7, 2], [22, 13, 2], [24, 14, 6]]
    },
    summary: {
      bpm: 124, root: 60, scale: "major", chords: [0, 4, 5, 3], lead: "square",
      finale: true,
      kick: "x...x...x...x...", clap: "....x.......x...", hat: "x.x.x.x.x.x.x.xx",
      bass: "r.o.r.5.r.o.r.5.", stab: "..x...x...x..x..",
      melody: [[0, 14, 3], [4, 11, 2], [6, 12, 2], [8, 14, 2], [12, 16, 4],
        [16, 15, 3], [20, 13, 2], [22, 11, 2], [24, 12, 8]]
    }
  };

  var context = null;
  var master = null; // everything goes in here, into the limiter
  var output = null; // the volume after it, and the mute
  var noiseBuffer = null;
  var broken = !Context;
  var failure = null;
  var muted = false;
  var wanted = null; // the card whose music should be playing
  var music = null; // the scene playing it
  var tape = null; // the scene of the tape sound
  var dying = []; // scenes fading out
  var quietUntil = 0; // audio time before which no music starts
  var starts = 0; // scenes of music begun, for the tests
  var timer = 0;

  function mod(value, size) { return ((value % size) + size) % size; }

  // A fixed pseudo-random number in [0, 1).
  function chance(index) {
    var value = Math.sin(index * 91.7 + 3.1) * 24634.6345;
    return value - Math.floor(value);
  }

  function pitch(midi) { return 440 * Math.pow(2, (midi - 69) / 12); }

  function note(song, degree) {
    return song.root + 12 * Math.floor(degree / 7) + SCALES[song.scale][mod(degree, 7)];
  }

  function chord(song, degree) {
    var notes = [note(song, degree), note(song, degree + 2), note(song, degree + 4)];
    if (song.calm) { notes.push(note(song, degree + 6)); }
    return notes;
  }

  // ------------------------------------------------------------------ nodes

  // A scene is a group of sounds with a volume of its own, so that they can all
  // be silenced and thrown away together.
  function newScene() {
    var bus = context.createGain();
    bus.connect(master);
    return { bus: bus, voices: [] };
  }

  function unplug(node) {
    try { node.disconnect(); } catch (error) { /* already unplugged */ }
  }

  // A voice is one sound: its sources, and the nodes that go when they end.
  function voice(scene, sources, others, from, until) {
    var item = { sources: sources, nodes: sources.concat(others), left: sources.length };
    scene.voices.push(item);
    sources.forEach(function (source) {
      source.onended = function () {
        if (--item.left) { return; }
        item.nodes.forEach(unplug);
        var index = scene.voices.indexOf(item);
        if (index >= 0) { scene.voices.splice(index, 1); }
        if (scene.once && !scene.voices.length) { unplug(scene.bus); }
      };
      source.start(from);
      source.stop(until);
    });
  }

  function drop(scene, fade) {
    if (!scene) { return; }
    var now = context.currentTime;
    scene.bus.gain.cancelScheduledValues(now);
    scene.bus.gain.setValueAtTime(1, now);
    scene.bus.gain.linearRampToValueAtTime(0, now + fade);
    scene.voices.forEach(function (item) {
      item.sources.forEach(function (source) { source.stop(now + fade + .005); });
    });
    dying.push(scene);
    window.setTimeout(function () {
      scene.voices.forEach(function (item) { item.nodes.forEach(unplug); });
      scene.voices = [];
      unplug(scene.bus);
      dying.splice(dying.indexOf(scene), 1);
    }, fade * 1000 + 60);
  }

  function oscillator(type, frequency, when) {
    var node = context.createOscillator();
    node.type = type;
    node.frequency.setValueAtTime(frequency, when);
    return node;
  }

  function noise() {
    var node = context.createBufferSource();
    node.buffer = noiseBuffer;
    node.loop = true;
    return node;
  }

  function filter(type, frequency, q) {
    var node = context.createBiquadFilter();
    node.type = type;
    node.frequency.value = frequency;
    node.Q.value = q || .7;
    return node;
  }

  function chain() {
    for (var i = 1; i < arguments.length; i++) { arguments[i - 1].connect(arguments[i]); }
  }

  // A volume that rises to "peak" in "attack" seconds and has died away after
  // "length".
  function envelope(when, peak, attack, length) {
    var node = context.createGain();
    node.gain.setValueAtTime(0, when);
    node.gain.linearRampToValueAtTime(peak, when + attack);
    node.gain.exponentialRampToValueAtTime(.0001, when + length);
    return node;
  }

  // A volume that rises, stays, and is let go at the end.
  function sustained(when, peak, attack, length, release) {
    var node = context.createGain();
    var rise = Math.min(attack, length / 2);
    var fall = Math.min(release, length / 2);
    node.gain.setValueAtTime(0, when);
    node.gain.linearRampToValueAtTime(peak, when + rise);
    node.gain.setValueAtTime(peak, when + length - fall);
    node.gain.linearRampToValueAtTime(0, when + length);
    return node;
  }

  // ------------------------------------------------------------ instruments

  function thud(scene, when, peak, from, to, fall, length) {
    var body = oscillator("sine", from, when);
    body.frequency.exponentialRampToValueAtTime(to, when + fall);
    var level = envelope(when, peak, .003, length);
    chain(body, level, scene.bus);
    voice(scene, [body], [level], when, when + length + .02);
  }

  function kick(scene, when, peak) { thud(scene, when, .75 * peak, 155, 46, .11, .28); }

  function boom(scene, when, peak) { thud(scene, when, .7 * peak, 105, 33, .55, .85); }

  function hiss(scene, when, peak, type, frequency, q, attack, length) {
    var source = noise();
    var shape = filter(type, frequency, q);
    var level = envelope(when, peak, attack, length);
    chain(source, shape, level, scene.bus);
    voice(scene, [source], [shape, level], when, when + length + .02);
  }

  function snare(scene, when, peak) {
    hiss(scene, when, .34 * peak, "bandpass", 1900, .8, .002, .16);
    thud(scene, when, .2 * peak, 205, 130, .06, .09);
  }

  function clap(scene, when, peak) {
    [0, .012, .026].forEach(function (offset, i) {
      hiss(scene, when + offset, .26 * peak, "bandpass", 1350, 1.2, .001, i < 2 ? .03 : .17);
    });
  }

  function hat(scene, when, peak) { hiss(scene, when, .13 * peak, "highpass", 7600, .7, .001, .05); }

  function crash(scene, when, peak, length) {
    hiss(scene, when, .2 * peak, "highpass", 4200, .6, .004, length || 1.3);
  }

  // One short note: a filtered wave that dies away.
  function blip(scene, when, type, frequency, peak, length, cutoff) {
    var source = oscillator(type, frequency, when);
    var shape = filter("lowpass", cutoff || 5000);
    var level = envelope(when, peak, .005, length);
    chain(source, shape, level, scene.bus);
    voice(scene, [source], [shape, level], when, when + length + .02);
  }

  function pluck(scene, when, midi, peak, length) {
    blip(scene, when, "triangle", pitch(midi), .2 * peak, length || .26, 4200);
    blip(scene, when, "square", pitch(midi), .045 * peak, (length || .26) * .6, 2600);
  }

  function bell(scene, when, midi, peak, length) {
    blip(scene, when, "sine", pitch(midi), .13 * peak, length || .7, 9000);
    blip(scene, when, "sine", pitch(midi) * 2.76, .035 * peak, (length || .7) * .45, 12000);
  }

  function stab(scene, when, notes, peak) {
    notes.forEach(function (midi) {
      blip(scene, when, "sawtooth", pitch(midi), .055 * peak, .2, 2700);
    });
  }

  function lead(scene, when, song, midi, length) {
    if (song.lead === "bell") {
      bell(scene, when, midi, song.calm ? .6 : .75, length + (song.calm ? .8 : .3));
    } else if (song.lead === "pluck") {
      pluck(scene, when, midi, .7, length + .12);
    } else {
      blip(scene, when, song.lead === "saw" ? "sawtooth" : "square", pitch(midi),
        .065, length + .08, 3000);
    }
  }

  function pad(scene, when, notes, length, calm) {
    var shape = filter("lowpass", calm ? 850 : 1500);
    var level = sustained(when, 1, calm ? .45 : .06, length, calm ? .5 : .12);
    var sources = [];
    var others = [shape, level];
    notes.forEach(function (midi) {
      [-7, 7].forEach(function (cents) {
        var source = oscillator(calm ? "triangle" : "sawtooth", pitch(midi), when);
        source.detune.value = cents;
        var quiet = context.createGain();
        quiet.gain.value = calm ? .011 : .018;
        chain(source, quiet, shape);
        sources.push(source);
        others.push(quiet);
      });
    });
    chain(shape, level, scene.bus);
    voice(scene, sources, others, when, when + length + .02);
  }

  function bass(scene, when, midi, length, calm) {
    var sine = oscillator("sine", pitch(midi), when);
    var saw = oscillator("sawtooth", pitch(midi), when);
    var shape = filter("lowpass", calm ? 220 : 520, 1.1);
    var grit = context.createGain();
    grit.gain.value = .45;
    var level = sustained(when, calm ? .065 : .25, calm ? .2 : .008, length, calm ? .4 : .05);
    chain(saw, shape, grit, level);
    chain(sine, level, scene.bus);
    voice(scene, [sine, saw], [shape, grit, level], when, when + length + .02);
  }

  function whoosh(scene, when, peak, length) {
    var source = noise();
    var shape = filter("bandpass", 500, 1.4);
    shape.frequency.setValueAtTime(500, when);
    shape.frequency.exponentialRampToValueAtTime(4800, when + length);
    var level = envelope(when, .13 * peak, length * .75, length);
    chain(source, shape, level, scene.bus);
    voice(scene, [source], [shape, level], when, when + length + .02);
  }

  // Noise and a tone climbing towards a hit. "done" is the part of the climb
  // already over, when it is picked up half way.
  function riser(scene, when, length, done, peak) {
    var air = noise();
    var tone = oscillator("sawtooth", 110 * Math.pow(4, done), when);
    var shape = filter("bandpass", 350 * Math.pow(16, done), 1.6);
    shape.frequency.setValueAtTime(350 * Math.pow(16, done), when);
    shape.frequency.exponentialRampToValueAtTime(5600, when + length);
    tone.frequency.exponentialRampToValueAtTime(440, when + length);
    var thin = context.createGain();
    thin.gain.value = .25;
    var level = context.createGain();
    level.gain.setValueAtTime(.19 * peak * done, when);
    level.gain.linearRampToValueAtTime(.19 * peak, when + length - .02);
    level.gain.linearRampToValueAtTime(0, when + length);
    chain(air, shape, level, scene.bus);
    chain(tone, thin, level);
    voice(scene, [air, tone], [shape, thin, level], when, when + length + .02);
  }

  // Tape winding: forward climbs and fades out, back falls and swells in.
  function winding(scene, when, way) {
    var length = WIND - .02;
    var low = way > 0 ? 240 : 2100;
    var high = way > 0 ? 2100 : 240;
    var tone = oscillator("sawtooth", low, when);
    tone.frequency.exponentialRampToValueAtTime(high, when + length);
    var air = noise();
    var shape = filter("bandpass", low * 2.5, 2.2);
    shape.frequency.setValueAtTime(low * 2.5, when);
    shape.frequency.exponentialRampToValueAtTime(high * 2.5, when + length);
    // The chatter of the reels, speeding up or slowing down.
    var reels = oscillator("square", way > 0 ? 22 : 46, when);
    reels.frequency.linearRampToValueAtTime(way > 0 ? 46 : 22, when + length);
    var flutter = context.createGain();
    flutter.gain.value = .65;
    var depth = context.createGain();
    depth.gain.value = .35;
    var thin = context.createGain();
    thin.gain.value = .35;
    var level = sustained(when, .22, way > 0 ? .02 : length * .7, length, way > 0 ? .1 : .02);
    chain(reels, depth, flutter.gain);
    chain(tone, thin, flutter);
    chain(air, shape, flutter);
    chain(flutter, level, scene.bus);
    voice(scene, [tone, air, reels], [shape, flutter, depth, thin, level], when, when + length);
  }

  // ------------------------------------------------------------------ score

  // The events of one card: the backing track, and an accent for each thing the
  // cues say is seen. The track is lighter until the card's high point, holds its
  // breath while the build-up runs, and lands on a downbeat with it.
  function score(id, cues) {
    var song = SONGS[id] || SONGS.intro;
    var soft = song.calm ? .5 : 1;
    var events = [];

    function at(time, play) {
      if (time >= 0 && time < CARD) { events.push({ t: time, len: 0, play: play }); }
    }
    // A long sound: if the card is picked up in its middle, the rest is played.
    function over(time, length, play) {
      if (time >= 0 && time < CARD) { events.push({ t: time, len: length, play: play }); }
    }
    function find(kind) { return cues.filter(function (cue) { return cue.kind === kind; }); }

    var slam = find("slam")[0];
    var lands = find("land");
    var reveal = find("reveal")[0];
    var high = slam ? slam.at : lands.length ? lands[lands.length - 1].at
      : reveal ? reveal.at : 0;
    var climb = find("build")[0];
    var breath = climb ? climb.at : high;
    var end = song.finale ? 8.4 : CARD;

    function backing() {
      var beat = 60 / song.bpm;
      var step = beat / 4;
      var bar = beat * 4;
      var origin = high - Math.ceil(high / bar) * bar;
      for (var start = origin; start < end - .05; start += bar) {
        var index = Math.round((start - high) / bar);
        var root = song.chords[mod(index, song.chords.length)];
        harmony(Math.max(0, start), Math.min(end, start + bar), chord(song, root));
        for (var s = 0; s < 16; s++) {
          var time = start + s * step + (s % 2 ? (song.swing || 0) * step : 0);
          if (time < -.001 || time >= end - .02) { continue; }
          if (time >= breath - .02 && time < high - .02) { continue; }
          sixteenth(Math.max(0, time), s, mod(index, 2) * 16 + s, root,
            time >= high - .02, step, beat);
        }
      }
    }

    function harmony(from, to, notes) {
      if (to - from < .05) { return; }
      over(from, to - from, function (scene, when, length) {
        pad(scene, when, notes, length, song.calm);
      });
    }

    function sixteenth(time, s, place, root, full, step, beat) {
      var strength = full ? 1 : .6;
      if (song.kick.charAt(s) === "x" && (full || s % 8 === 0)) {
        at(time, function (scene, when) { kick(scene, when, strength * (song.calm ? .3 : 1)); });
      }
      if (song.hat.charAt(s) === "x") {
        at(time, function (scene, when) {
          hat(scene, when, strength * soft * (s % 4 === 2 ? 1 : .7));
        });
      }
      if (song.rim && song.rim.charAt(s) === "x") {
        at(time, function (scene, when) { blip(scene, when, "triangle", 1750, .06, .04); });
      }
      var low = song.bass.charAt(s);
      if (full && low !== ".") {
        var midi = note(song, root + (low === "5" ? 4 : 0)) - 24 + (low === "o" ? 12 : 0);
        var length = song.calm ? beat * 3.8 : step * 1.7;
        over(time, length, function (scene, when, left) {
          bass(scene, when, midi, left, song.calm);
        });
      } else if (!full && s === 0) {
        over(time, beat * 1.8, function (scene, when, left) {
          bass(scene, when, note(song, root) - 24, left, song.calm);
        });
      }
      if (!full) { return; }
      if (song.snare && song.snare.charAt(s) === "x") {
        at(time, function (scene, when) { snare(scene, when, .8); });
      }
      if (song.clap && song.clap.charAt(s) === "x") {
        at(time, function (scene, when) { clap(scene, when, .85); });
      }
      if (song.stab.charAt(s) === "x") {
        at(time, function (scene, when) { stab(scene, when, chord(song, root + 7), .7); });
      }
      song.melody.forEach(function (tune) {
        if (tune[0] !== place) { return; }
        at(time, function (scene, when) {
          lead(scene, when, song, note(song, tune[1]), tune[2] * step);
        });
      });
    }

    function bigHit(scene, when) {
      if (song.calm) { // night: a swell of bells, not a slam
        boom(scene, when, .28);
        crash(scene, when, .25, 2.2);
        [0, 2, 4, 6, 9].forEach(function (degree, i) {
          bell(scene, when + i * .09, note(song, 7 + degree), .9, 2);
        });
        return;
      }
      kick(scene, when, 1.15);
      boom(scene, when, 1);
      crash(scene, when, 1.2, 1.6);
      stab(scene, when, chord(song, 0).concat(chord(song, 7)), 1.3);
      bell(scene, when, note(song, 14), 1.1, 1.2);
      bell(scene, when + .08, note(song, 18), .9, 1.1);
    }

    var accents = {
      headline: function (cue) {
        at(cue.at - .18, function (scene, when) { whoosh(scene, when, soft, .2); });
        at(cue.at, function (scene, when) {
          stab(scene, when, chord(song, 7), 1.1 * soft);
          bell(scene, when, note(song, 14), .8 * soft, .6);
        });
      },
      word: function (cue) {
        at(cue.at, function (scene, when) {
          pluck(scene, when, note(song, [7, 8, 9, 11, 12, 14][cue.step % 6]), .4 * soft, .12);
        });
      },
      row: function (cue) { // climbing the list, climbing in pitch
        at(cue.at - .2, function (scene, when) { whoosh(scene, when, .9 * soft, .22); });
        at(cue.at, function (scene, when) {
          kick(scene, when, .45 * soft);
          pluck(scene, when, note(song, 7 + 2 * (cue.of - cue.rank)), 1.2 * soft, .35);
        });
      },
      build: function (cue) {
        var length = cue.until - cue.at;
        over(cue.at, length, function (scene, when, left) {
          riser(scene, when, left, 1 - left / length, soft);
        });
        if (song.calm) { return; }
        for (var time = cue.at; time < cue.until - .03;) {
          var part = (time - cue.at) / length;
          roll(time, .2 + .65 * part);
          time += .125 - .08 * part;
        }
      },
      slam: function (cue) { at(cue.at, bigHit); },
      reveal: function (cue) {
        at(cue.at, function (scene, when) {
          kick(scene, when, .85 * soft);
          crash(scene, when, .45 * soft, .8);
          stab(scene, when, chord(song, 7), soft);
          bell(scene, when, note(song, 11), soft, .8);
        });
      },
      tick: function (cue) {
        at(cue.at, function (scene, when) {
          blip(scene, when, "square", 950 + 1100 * cue.step / cue.of, .06 * soft, .035, 6000);
        });
      },
      land: function (cue) {
        at(cue.at, function (scene, when) {
          kick(scene, when, soft);
          boom(scene, when, .65 * soft);
          crash(scene, when, .75 * soft, 1.1);
          chord(song, 14).forEach(function (midi) { bell(scene, when, midi, .8 * soft, 1); });
        });
      },
      pop: function (cue) {
        at(cue.at, function (scene, when) {
          pluck(scene, when, note(song, 9 + cue.step), .8, .2);
        });
      },
      burst: function (cue) {
        [0, 4, 2, 7, 5, 9].forEach(function (degree, i) {
          at(cue.at + i * .04, function (scene, when) {
            pluck(scene, when, note(song, 11 + degree), .65, .14);
          });
        });
      },
      confetti: function (cue) { // a fanfare, then glitter while it falls
        at(cue.at, function (scene, when) { crash(scene, when, 1, 1.8); });
        [0, 2, 4, 7, 9, 11, 14, 18].forEach(function (degree, i) {
          at(cue.at + i * .075, function (scene, when) {
            pluck(scene, when, note(song, 7 + degree), 1, .3);
            bell(scene, when, note(song, 7 + degree), .55, .5);
          });
        });
        for (var i = 0; i < 30; i++) { glitter(cue.at + .55 + 2.4 * chance(i), i); }
      }
    };

    function roll(time, peak) {
      at(time, function (scene, when) { snare(scene, when, peak); });
    }

    function glitter(time, i) {
      at(time, function (scene, when) {
        bell(scene, when, note(song, 18 + Math.floor(chance(i + 40) * 10)), .28, .3);
      });
    }

    backing();
    cues.forEach(function (cue) {
      if (accents[cue.kind]) { accents[cue.kind](cue); }
    });
    if (song.finale) { // one last chord, left to ring
      at(end, bigHit);
      over(end, CARD - end, function (scene, when, length) {
        pad(scene, when, chord(song, 0).concat(chord(song, 7)), length, false);
        bass(scene, when, note(song, 0) - 24, length, false);
      });
      [0, 2, 4, 7, 9, 14].forEach(function (degree, i) {
        at(end + .12 + i * .09, function (scene, when) {
          bell(scene, when, note(song, 7 + degree), .8, 1.1);
        });
      });
    }
    return events.sort(function (a, b) { return a.t - b.t; });
  }

  // ----------------------------------------------------------------- player

  function build() {
    context = new Context();
    master = context.createGain();
    master.gain.value = .9;
    var limiter = context.createDynamicsCompressor();
    limiter.threshold.value = -14;
    limiter.knee.value = 4;
    limiter.ratio.value = 20;
    limiter.attack.value = .002;
    limiter.release.value = .2;
    output = context.createGain();
    output.gain.value = muted ? 0 : LEVEL;
    chain(master, limiter, output, context.destination);
    noiseBuffer = context.createBuffer(1, context.sampleRate, context.sampleRate);
    var samples = noiseBuffer.getChannelData(0);
    for (var i = 0, seed = 1; i < samples.length; i++) {
      seed = (seed * 16807) % 2147483647;
      samples[i] = seed / 1073741823.5 - 1;
    }
  }

  // Whatever goes wrong with audio, the story goes on without it.
  function safely(action) {
    if (broken) { return; }
    try {
      action();
    } catch (error) {
      broken = true;
      failure = String(error);
      window.clearTimeout(timer);
      wanted = null;
      try { context.close(); } catch (ignored) { /* nothing more to do */ }
    }
  }

  function wake() {
    if (!context || context.state === "running" || context.state === "closed") { return; }
    var waking = context.resume();
    if (waking && waking.catch) { waking.catch(function () {}); }
  }

  // Start a scene at the card's present time.
  function enter(time) {
    var scene = newScene();
    starts++;
    scene.audioAt = context.currentTime;
    scene.cardAt = time;
    var from = time + Math.max(0, quietUntil - context.currentTime);
    var events = wanted.events;
    for (scene.next = 0; scene.next < events.length; scene.next++) {
      var event = events[scene.next];
      if (event.t >= from - .005) { break; }
      if (event.t + event.len > from + .05) {
        event.play(scene, scene.audioAt + from - time, event.t + event.len - from);
      }
    }
    scene.from = from;
    return scene;
  }

  function pump() {
    window.clearTimeout(timer);
    safely(function () {
      if (!wanted || !context) { return; }
      timer = window.setTimeout(pump, EVERY);
      if (context.state !== "running") { // wait for the audio clock
        drop(music, .02);
        music = null;
        return;
      }
      var time = wanted.clock();
      if (music && Math.abs((context.currentTime - music.audioAt) -
          (time - music.cardAt)) > DRIFT) {
        drop(music, .02);
        music = null;
      }
      music = music || enter(time);
      var events = wanted.events;
      for (; music.next < events.length && events[music.next].t < time + AHEAD; music.next++) {
        var event = events[music.next];
        // Anything missed by more than a moment is left out, not played late.
        if (event.t < Math.max(music.from, time - DRIFT) - .005) { continue; }
        event.play(music, Math.max(context.currentTime,
          music.audioAt + event.t - music.cardAt), event.len);
      }
    });
  }

  function stop(fade) {
    window.clearTimeout(timer);
    wanted = null;
    safely(function () {
      drop(music, fade);
      music = null;
    });
  }

  return {
    available: function () { return !broken; },
    muted: function () { return muted; },

    // Call from a click or a key press: browsers only start audio then.
    unlock: function () {
      safely(function () {
        if (!context) { build(); }
        wake();
      });
      if (wanted && !music) { pump(); }
    },

    // Play a card's music from wherever clock() says the card is, in seconds.
    play: function (id, cues, clock) {
      stop(.15);
      safely(function () {
        wanted = { id: id, events: score(id, cues), clock: clock };
        wake();
      });
      pump();
    },

    // The card is over; the tape sound, if any, finishes.
    stop: function () { stop(.3); },

    // Silence, at once.
    hush: function () {
      stop(.03);
      safely(function () {
        drop(tape, .03);
        tape = null;
        quietUntil = 0;
      });
    },

    // The viewer moved: forward if way is positive, back if not.
    wind: function (way) {
      stop(.015);
      safely(function () {
        drop(tape, .015);
        tape = null;
        if (!context || context.state !== "running") { return; }
        tape = newScene();
        tape.once = true; // goes when its one sound ends
        winding(tape, context.currentTime, way);
        quietUntil = context.currentTime + WIND;
      });
    },

    setMuted: function (value) {
      muted = value;
      safely(function () {
        if (!output) { return; }
        var now = context.currentTime;
        output.gain.cancelScheduledValues(now);
        output.gain.setValueAtTime(muted ? LEVEL : 0, now);
        output.gain.linearRampToValueAtTime(muted ? 0 : LEVEL, now + .02);
      });
    },

    state: function () {
      var scenes = dying.concat(music || [], tape || []);
      return {
        available: !broken,
        failure: failure,
        context: context ? context.state : null,
        time: context ? context.currentTime : 0,
        muted: muted,
        playing: wanted ? wanted.id : null,
        starts: starts,
        voices: scenes.reduce(function (sum, scene) { return sum + scene.voices.length; }, 0)
      };
    }
  };
}
