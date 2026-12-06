"""Drive headless Chrome over its DevTools pipe, using only the standard library.

Only local files are opened, in a throwaway profile. Every wait is limited, and
the browser is killed if it outlives LIFETIME.
"""
import base64
import json
import os
import select
import shutil
import signal
import subprocess
import tempfile
import threading
import time

CHROME = os.environ.get(
    "IMW_CHROME",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
LIFETIME = 110  # seconds
REPLY_LIMIT = 20

# Replaces the page's clock, so that ten seconds pass when a test says so. CSS
# animations keep their own, real time.
FAKE_CLOCK = """
(function () {
  var now = 0, last = 0, waiting = new Map();
  performance.now = function () { return now; };
  window.setTimeout = function (run, ms) {
    waiting.set(++last, { at: now + (ms || 0), run: run });
    return last;
  };
  window.clearTimeout = function (id) { waiting.delete(id); };
  window.requestAnimationFrame = function (run) {
    return window.setTimeout(function () { run(now); }, 16);
  };
  window.cancelAnimationFrame = window.clearTimeout;
  window.tick = function (ms) {
    var end = now + ms;
    for (;;) {
      var id = null, next = null;
      waiting.forEach(function (timer, key) {
        if (timer.at <= end && (!next || timer.at < next.at)) { id = key; next = timer; }
      });
      if (!next) { break; }
      waiting.delete(id);
      now = Math.max(now, next.at);
      next.run();
    }
    now = end;
  };
})();
"""

KEYS = {
    "ArrowLeft": dict(key="ArrowLeft", code="ArrowLeft",
                      windowsVirtualKeyCode=37),
    "ArrowRight": dict(key="ArrowRight", code="ArrowRight",
                       windowsVirtualKeyCode=39),
    "Space": dict(key=" ", code="Space", windowsVirtualKeyCode=32),
    "Enter": dict(key="Enter", code="Enter", windowsVirtualKeyCode=13),
    "Escape": dict(key="Escape", code="Escape", windowsVirtualKeyCode=27),
    "m": dict(key="m", code="KeyM", windowsVirtualKeyCode=77),
}

# Stands in for Web Audio and keeps a note of every node. Its clock is the
# page's, so with FAKE_CLOCK everything it is asked to do can be checked to the
# millisecond. It refuses what real Web Audio refuses.
FAKE_AUDIO = """
(function () {
  var log = window.audioLog = { contexts: [], nodes: [], sources: [] };
  function Param(value) { this.value = value; this.events = []; }
  ["setValueAtTime", "linearRampToValueAtTime", "exponentialRampToValueAtTime"]
    .forEach(function (name) {
      Param.prototype[name] = function (value, time) {
        if (!(time >= 0) || !isFinite(value) || (name[0] === "e" && !(value > 0))) {
          throw new RangeError(name + " " + value + " " + time);
        }
        this.events.push([name, value, time]);
      };
    });
  Param.prototype.cancelScheduledValues = function (time) {
    this.events = this.events.filter(function (event) { return event[2] < time; });
  };
  Param.prototype.last = function () {
    return this.events.length ? this.events[this.events.length - 1][1] : this.value;
  };
  function Context() {
    var context = this, since = null;
    this.state = "suspended";
    this.sampleRate = 8000;
    this.destination = { outputs: [] };
    Object.defineProperty(this, "currentTime", { configurable: true, get: function () {
      return since === null ? 0 : (performance.now() - since) / 1000;
    } });
    this.resume = function () {
      if (since === null) { since = performance.now(); }
      context.state = "running";
      return Promise.resolve();
    };
    this.close = function () { context.state = "closed"; };
    log.contexts.push(this);
  }
  function make(context, kind, params) {
    var node = { context: context, kind: kind, outputs: [] };
    Object.keys(params).forEach(function (key) { node[key] = new Param(params[key]); });
    node.connect = function (target) { node.outputs.push(target); };
    node.disconnect = function () { node.outputs = []; };
    log.nodes.push(node);
    return node;
  }
  function source(context, kind, params) {
    var node = make(context, kind, params), timer = null;
    node.start = function (time) {
      if (node.startAt !== undefined || !(time >= 0)) { throw new Error("bad start"); }
      node.startAt = Math.max(time, context.currentTime);
      node.made = context.currentTime;
      log.sources.push(node);
    };
    node.stop = function (time) {
      if (node.startAt === undefined || !(time >= 0)) { throw new Error("bad stop"); }
      node.stopAt = time;
      if (node.ended) { return; }
      window.clearTimeout(timer);
      timer = window.setTimeout(function () {
        node.ended = true;
        if (node.onended) { node.onended(); }
      }, Math.max(0, time - context.currentTime) * 1000);
    };
    return node;
  }
  Context.prototype.createGain = function () { return make(this, "gain", { gain: 1 }); };
  Context.prototype.createOscillator = function () {
    return source(this, "oscillator", { frequency: 440, detune: 0 });
  };
  Context.prototype.createBufferSource = function () { return source(this, "noise", {}); };
  Context.prototype.createBiquadFilter = function () {
    return make(this, "filter", { frequency: 350, Q: 1 });
  };
  Context.prototype.createDynamicsCompressor = function () {
    return make(this, "limiter", {
      threshold: -24, knee: 30, ratio: 12, attack: .003, release: .25 });
  };
  Context.prototype.createBuffer = function (channels, length) {
    var data = new Float32Array(length);
    return { getChannelData: function () { return data; } };
  };
  window.AudioContext = Context;
})();
"""


def available():
    return os.access(CHROME, os.X_OK)


class Browser:
    def __init__(self):
        self.profile = tempfile.mkdtemp(prefix="imw-chrome-")
        # The pipe protocol uses descriptors 3 and 4; the shell moves our
        # ordinary stdin and stdout there.
        self.process = subprocess.Popen(
            ["/bin/sh", "-c", 'exec "$@" 3<&0 4>&1 0</dev/null 1>/dev/null',
             "sh", CHROME, "--headless=new", "--remote-debugging-pipe",
             "--user-data-dir=" + self.profile, "--no-first-run",
             "--no-default-browser-check", "--use-mock-keychain",
             "--password-store=basic", "--disable-background-networking",
             "--disable-component-update", "--disable-sync",
             "--disable-extensions", "--hide-scrollbars", "--mute-audio",
             # Nothing but local files can be reached.
             "--proxy-server=127.0.0.1:9", "about:blank"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, start_new_session=True)
        self.watchdog = threading.Timer(LIFETIME, self._kill)
        self.watchdog.daemon = True
        self.watchdog.start()
        self.buffer = b""
        self.last = 0
        self.session = None
        self.target = None

    def _kill(self):
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def close(self):
        self.watchdog.cancel()
        self._kill()
        self.process.wait(timeout=10)
        self.process.stdin.close()
        self.process.stdout.close()
        shutil.rmtree(self.profile, ignore_errors=True)

    def _read(self, deadline):
        while b"\0" not in self.buffer:
            left = deadline - time.monotonic()
            ready = left > 0 and select.select(
                [self.process.stdout], [], [], left)[0]
            if not ready:
                raise TimeoutError("Chrome did not answer")
            chunk = os.read(self.process.stdout.fileno(), 1 << 16)
            if not chunk:
                raise RuntimeError("Chrome exited")
            self.buffer += chunk
        message, self.buffer = self.buffer.split(b"\0", 1)
        return json.loads(message)

    def send(self, method, session=True, **params):
        self.last += 1
        request = {"id": self.last, "method": method, "params": params}
        if session and self.session:
            request["sessionId"] = self.session
        self.process.stdin.write(json.dumps(request).encode() + b"\0")
        self.process.stdin.flush()
        deadline = time.monotonic() + REPLY_LIMIT
        while True:
            reply = self._read(deadline)
            if reply.get("id") == self.last:
                if "error" in reply:
                    raise RuntimeError("%s: %s" % (method, reply["error"]))
                return reply["result"]

    def open(self, url, width=450, height=800, reduced=False, clock=True,
             script=""):
        """Open url in a fresh tab and wait for the story to load. script runs
        before the page's own, after the fake clock."""
        if self.target:
            self.session = None
            self.send("Target.closeTarget", targetId=self.target)
        self.target = self.send(
            "Target.createTarget", url="about:blank")["targetId"]
        self.session = self.send(
            "Target.attachToTarget", targetId=self.target,
            flatten=True)["sessionId"]
        self.send("Page.enable")
        self.send("Page.bringToFront")
        self.send("Emulation.setDeviceMetricsOverride", width=width,
                  height=height, deviceScaleFactor=1, mobile=False)
        self.send("Emulation.setEmulatedMedia", features=[{
            "name": "prefers-reduced-motion",
            "value": "reduce" if reduced else "no-preference"}])
        # Collected from the start, so that no early error is missed.
        errors = ("window.errors = []; window.addEventListener('error', "
                  "function (e) { window.errors.push(String(e.message)); });")
        self.send("Page.addScriptToEvaluateOnNewDocument",
                  source=errors + (FAKE_CLOCK if clock else "") + script)
        self.send("Page.navigate", url=url)
        self.wait("!!window.story && document.readyState === 'complete'")

    def run(self, expression):
        result = self.send("Runtime.evaluate", expression=expression,
                           returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in result:
            raise RuntimeError(result["exceptionDetails"].get(
                "exception", {}).get("description", expression))
        return result["result"].get("value")

    def wait(self, expression, seconds=10):
        deadline = time.monotonic() + seconds
        while not self.run(expression):
            if time.monotonic() > deadline:
                raise TimeoutError(expression)
            time.sleep(0.05)

    def mouse(self, kind, x, y, **extra):
        values = dict(type=kind, x=x, y=y, button="left", clickCount=1,
                      buttons=0 if kind == "mouseReleased" else 1)
        values.update(extra)
        self.send("Input.dispatchMouseEvent", **values)

    def key(self, name, repeat=False):
        values = KEYS[name]
        text = {"Space": " ", "Enter": "\r", "m": "m"}.get(name)
        down = dict(values, type="keyDown" if text else "rawKeyDown",
                    autoRepeat=repeat)
        if text:
            down["text"] = text
        self.send("Input.dispatchKeyEvent", **down)
        self.send("Input.dispatchKeyEvent", type="keyUp", **values)

    def screenshot(self, path):
        data = self.send("Page.captureScreenshot", format="png")["data"]
        with open(path, "wb") as handle:
            handle.write(base64.b64decode(data))
