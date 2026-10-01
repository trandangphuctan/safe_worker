// Unit tests only: the small DOM/media doubles below never ship to the UI.
// Invoked by test_frontend_ui.py with actual component HTML on stdin.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const { test } = require("node:test");
const html = JSON.parse(fs.readFileSync(0, "utf8"));

function setup(source, cameraError = null) {
    const elements = {};
    const timers = new Map();
    const events = {};
    const alerts = [];
    let timerId = 0;
    let mediaCalls = 0;
    let clearedCanvas = 0;
    let stoppedTracks = 0;
    let currentTime = "2026-10-01T16:59:59Z";
    const stream = { getTracks: () => [{ stop() { stoppedTracks++; } }] };
    for (const match of source.matchAll(/<[^>]+\bid="([^"]+)"[^>]*>/g)) {
        const display = match[0].match(/style="[^"]*display:\s*([^;" ]+)/);
        elements[match[1]] = {
            style: { display: display ? display[1] : "" },
            textContent: "", srcObject: null, readyState: 0,
            videoWidth: 640, videoHeight: 480,
            getContext: () => ({ clearRect() { clearedCanvas++; } }),
        };
    }
    const context = vm.createContext({
        document: { getElementById(id) { assert.ok(elements[id], `Missing element ${id}`); return elements[id]; } },
        navigator: { mediaDevices: { async getUserMedia(constraints) {
            mediaCalls++;
            assert.equal(constraints.audio, false);
            assert.equal(constraints.video.width.ideal, 640);
            assert.equal(constraints.video.height.ideal, 480);
            if (cameraError) throw cameraError;
            return stream;
        } } },
        window: { addEventListener(name, callback) { events[name] = callback; } },
        alert: message => alerts.push(message),
        setInterval(callback, delay) { timers.set(++timerId, { callback, delay }); return timerId; },
        clearInterval(id) { timers.delete(id); },
        // Tests cover controls/clock only and must never reach the APIs.
        fetch() { assert.fail("Unexpected network request in control/clock test"); },
        Intl,
        Date: class extends Date { constructor() { super(currentTime); } },
    });
    for (const script of source.matchAll(/<script>([\s\S]*?)<\/script>/g)) {
        new vm.Script(script[1]).runInContext(context);
    }
    return {
        context, elements, stream, timers, events, alerts,
        setTime(value) { currentTime = value; },
        get mediaCalls() { return mediaCalls; },
        get stoppedTracks() { return stoppedTracks; },
        get clearedCanvas() { return clearedCanvas; },
    };
}

test("initial OFF state does not request camera or start inference", () => {
    const r = setup(html.webcam);
    assert.equal(r.mediaCalls, 0);
    assert.equal(r.timers.size, 0);
    assert.equal(r.elements.webcamVideo.srcObject, null);
    assert.notEqual(r.elements.offScreen.style.display, "none");
    assert.notEqual(r.elements.btnStart.style.display, "none");
    assert.equal(r.elements.btnStop.style.display, "none");
    assert.equal(r.elements.btnCheckIn.style.display, "none");
    assert.equal(r.elements.btnCheckOut.style.display, "none");
});

test("ON/OFF connects video, stops tracks and clears timers across three cycles", async () => {
    const r = setup(html.webcam);
    for (let cycle = 1; cycle <= 3; cycle++) {
        await r.context.startCamera();
        assert.equal(r.mediaCalls, cycle);
        assert.equal(r.elements.webcamVideo.srcObject, r.stream);
        assert.equal(r.elements.offScreen.style.display, "none");
        assert.equal(r.elements.btnStart.style.display, "none");
        assert.equal(r.elements.btnStop.style.display, "flex");
        assert.equal(r.elements.hudOverlay.style.display, "block");
        assert.equal(r.timers.size, 1);
        r.elements.webcamVideo.onloadedmetadata();
        assert.equal(r.elements.detectionCanvas.width, 640);
        assert.equal(r.elements.detectionCanvas.height, 480);

        r.context.stopCamera();
        assert.equal(r.stoppedTracks, cycle);
        assert.equal(r.timers.size, 0);
        assert.equal(r.elements.webcamVideo.srcObject, null);
        assert.equal(r.elements.offScreen.style.display, "flex");
        assert.equal(r.elements.btnStart.style.display, "flex");
        assert.equal(r.elements.btnStop.style.display, "none");
        assert.equal(r.elements.hudOverlay.style.display, "none");
        assert.equal(r.elements.btnCheckIn.style.display, "none");
        assert.equal(r.elements.btnCheckOut.style.display, "none");
        assert.equal(r.clearedCanvas, cycle);
    }
    r.context.stopCamera();
    assert.equal(r.stoppedTracks, 3, "Stopping an already stopped camera is safe");
});

for (const reason of ["NotFoundError", "NotAllowedError"]) {
    test(`${reason}: camera remains OFF and reports the error`, async () => {
        const r = setup(html.webcam, new Error(reason));
        await r.context.startCamera();
        assert.equal(r.mediaCalls, 1);
        assert.equal(r.alerts.length, 1);
        assert.ok(r.alerts[0].includes(reason));
        assert.equal(r.timers.size, 0);
        assert.equal(r.elements.webcamVideo.srcObject, null);
        assert.notEqual(r.elements.offScreen.style.display, "none");
        assert.notEqual(r.elements.btnStart.style.display, "none");
        assert.equal(r.elements.btnStop.style.display, "none");
    });
}

test("clock uses Vietnam time, ticks past midnight locally and releases its timer", () => {
    const r = setup(html.header);
    assert.equal(r.elements.kioskClock.textContent, "01/10/2026 \u2022 23:59:59");
    assert.equal(r.timers.size, 1);
    const tick = [...r.timers.values()][0];
    assert.equal(tick.delay, 1000);
    r.setTime("2026-10-01T17:00:00Z");
    tick.callback();
    assert.equal(r.elements.kioskClock.textContent, "02/10/2026 \u2022 00:00:00");
    assert.equal(r.elements.kioskClock.dateTime, "2026-10-01T17:00:00.000Z");
    r.events.pagehide();
    assert.equal(r.timers.size, 0);
});
