"""Does the video really play? Deterministic checks, no AI (PLAN §2, S13, S14).

Watches the first <video> for `watch_s` seconds and measures:
  started     the clock moves and the element reports no error
  black       average brightness of the picture (ffmpeg signalstats on one frame per second)
  frozen      frames stop changing while the clock keeps going
  buffering   time spent waiting for data after playback began
  sound       peak level from the browser's audio analyser, where the browser allows it
  subtitles   a subtitle/caption track is switched on and must produce a line
  pause/seek  pausing stops the clock; jumping ahead moves it
Honest limits: DRM pictures can't be read (black/frozen skipped); sound from another site's video can't be measured
(INCONCLUSIVE, never PASS). Subtitles are switched on as "hidden": they are loaded and timed but not drawn, so a caption
changing on screen can't hide a frozen picture.
"""
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from playwright.sync_api import Page

BLACK_LUMA = 20          # mean grey level (0–255) at or below this is black
BLACK_SHARE = 0.6        # this share of frames dark → black screen
FROZEN_S = 2.5           # unchanged picture for this long while the clock moves → frozen
SAME_PICTURE = 1.5       # mean pixel change (0–255) below this between two frames = the same picture
THUMB = (32, 18)         # frames are compared as tiny grey thumbnails: codec noise on a still picture is ignored
STALL_S = 2.0            # waiting for data this long after the start → buffering
SILENT_PEAK = 0.01       # loudest sample below this → no sound
START_WITHIN_S = 10

START_JS = """async (v) => {
  const m = window.__ftMedia = {waits: 0, stallMs: 0, waitingSince: null, started: false, error: null,
                                cues: 0, hasSubs: false, audio: 'unknown', peak: 0, audioSamples: 0};
  const resume = () => { if (m.waitingSince !== null) { m.stallMs += performance.now() - m.waitingSince; m.waitingSince = null; } };
  v.addEventListener('waiting', () => { if (m.started && m.waitingSince === null) { m.waits++; m.waitingSince = performance.now(); } });
  v.addEventListener('playing', () => { m.started = true; resume(); });
  v.addEventListener('error', () => { m.error = v.error ? v.error.code : -1; });
  const t = [...v.textTracks].find((x) => x.kind === 'subtitles' || x.kind === 'captions');
  if (t) {
    m.hasSubs = true;
    t.mode = 'hidden';
    t.addEventListener('cuechange', () => { if (t.activeCues && t.activeCues.length) m.cues++; });
  }
  try {
    const src = new URL(v.currentSrc || v.src, location.href);
    if (src.origin !== location.origin && !v.crossOrigin) throw new Error('the video comes from another site');
    const ctx = new AudioContext();
    const an = ctx.createAnalyser();
    ctx.createMediaElementSource(v).connect(an);
    an.connect(ctx.destination);
    await ctx.resume();
    const buf = new Float32Array(an.fftSize);
    setInterval(() => {
      an.getFloatTimeDomainData(buf);
      let p = 0; for (const x of buf) p = Math.max(p, Math.abs(x));
      m.peak = Math.max(m.peak, p); m.audioSamples++;
    }, 250);
    m.audio = 'measured';
  } catch (e) { m.audio = 'unavailable: ' + e.message; }
  m.drm = !!v.mediaKeys;
  v.muted = false; v.volume = 1;
  try { await v.play(); return 'ok'; } catch (e) { return 'play() refused: ' + e.message; }
}"""

STATE_JS = """(v) => {
  const m = window.__ftMedia, q = v.getVideoPlaybackQuality ? v.getVideoPlaybackQuality() : {};
  const waitingNow = m.waitingSince !== null ? performance.now() - m.waitingSince : 0;
  return {t: v.currentTime, paused: v.paused, ready: v.readyState, duration: v.duration, error: m.error,
          frames: q.totalVideoFrames || 0, stallMs: m.stallMs + waitingNow, waits: m.waits, started: m.started,
          cues: m.cues, hasSubs: m.hasSubs, audio: m.audio, peak: m.peak, audioSamples: m.audioSamples,
          audioBytes: v.webkitAudioDecodedByteCount ?? null, drm: m.drm, seekable: v.seekable.length > 0};
}"""


@dataclass
class Finding:
    severity: str
    actual: str
    reason: str
    check: str = "playback"  # which check found it (CHECKS)


CHECKS = ("playback", "picture", "buffering", "sound", "subtitles", "pause_seek")
CHECK_NAMES = {"playback": "Starts and plays", "picture": "Picture (not black, not frozen)", "buffering": "No long buffering",
               "sound": "Sound", "subtitles": "Subtitles", "pause_seek": "Pause and seek"}


@dataclass
class MediaReport:
    findings: list[Finding] = field(default_factory=list)
    unsure: list[str] = field(default_factory=list)      # what could not be checked (→ INCONCLUSIVE, never PASS)
    notes: list[str] = field(default_factory=list)
    samples: list[dict[str, Any]] = field(default_factory=list)
    checks: dict[str, str] = field(default_factory=dict)  # check → pass | fail | unsure | not_checked


def thumbnails(frames: list[Path]) -> list[bytes]:
    """Each frame as a tiny greyscale thumbnail (raw bytes), made by ffmpeg in one call."""
    if not frames:
        return []
    w, h = THUMB
    out = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(frames[0].parent / "f%03d.png"),
                          "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"], capture_output=True, timeout=60)
    size = w * h
    return [out.stdout[i:i + size] for i in range(0, len(out.stdout) - size + 1, size)]


def mean(px: bytes) -> float:
    return sum(px) / len(px)


def change(a: bytes, b: bytes) -> float:
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def longest_freeze(samples: list[dict[str, Any]], thumbs: list[bytes]) -> float:
    """Longest stretch (in video seconds) where the picture stayed the same while the clock moved."""
    best = run = 0.0
    for i in range(1, min(len(samples), len(thumbs))):
        moved = samples[i]["t"] - samples[i - 1]["t"]
        if moved > 0.3 and change(thumbs[i - 1], thumbs[i]) < SAME_PICTURE:
            run += moved
            best = max(best, run)
        else:
            run = 0.0
    return best


def check_media(page: Page, out_dir: Path, watch_s: int = 8, checks: list[str] | None = None) -> MediaReport:
    """Watch the video and run every check; with checks, only those decide (it must still start and play)."""
    rep = _watch(page, out_dir, watch_s)
    wanted = set(checks or CHECKS) | {"playback"}
    last = rep.samples[-1] if rep.samples else {}
    if checks and "subtitles" in wanted and not last.get("hasSubs"):
        rep.unsure.append("This video has no subtitle track to check.")
    if "sound" not in wanted:
        rep.unsure = [u for u in rep.unsure if not u.startswith("Sound could not")]
    failed = {f.check for f in rep.findings}
    stopped = "playback" in failed  # it never played: nothing after that was checked
    for c in CHECKS:
        if c not in wanted:
            rep.checks[c] = "not_checked"
        elif c in failed:
            rep.checks[c] = "fail"
        elif stopped or (c == "pause_seek" and rep.findings):
            rep.checks[c] = "not_checked"
        elif (c == "sound" and any(u.startswith("Sound") for u in rep.unsure)) or (c == "subtitles" and not last.get("hasSubs")):
            rep.checks[c] = "unsure" if c == "sound" or checks else "not_checked"
        else:
            rep.checks[c] = "pass"
    rep.findings = [f for f in rep.findings if f.check in wanted]
    if rep.samples:
        (out_dir / "media-report.json").write_text(json.dumps({
            "checks": rep.checks, "findings": [f.__dict__ for f in rep.findings], "unsure": rep.unsure, "notes": rep.notes,
            "samples": rep.samples}, indent=2), encoding="utf-8")
    return rep


def _watch(page: Page, out_dir: Path, watch_s: int) -> MediaReport:
    rep = MediaReport()
    video = page.locator("video").first
    if page.locator("video").count() == 0:
        rep.findings.append(Finding("critical", "No video player on the page.", "A player was found here when the site was explored."))
        return rep
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    started = video.evaluate(START_JS)
    if started != "ok":
        rep.notes.append(started)

    frames: list[Path] = []
    for i in range(watch_s + 1):
        if i:
            page.wait_for_timeout(1000)
        s = video.evaluate(STATE_JS)
        shot = frames_dir / f"f{i:03d}.png"
        video.screenshot(path=str(shot))
        frames.append(shot)
        rep.samples.append(s)
    last = rep.samples[-1]

    if last["error"]:
        rep.findings.append(Finding("critical", f"The video failed to load (media error {last['error']}).", "The player reported an error."))
        return rep
    if last["t"] - rep.samples[0]["t"] < 1.0:
        rep.findings.append(Finding("critical", f"The video did not start within {min(watch_s, START_WITHIN_S)} s.",
                                    "Pressing play should start the video."))
        return rep

    first = next((i for i, s in enumerate(rep.samples) if s["started"]), len(rep.samples))
    if last["drm"]:
        rep.notes.append("Protected (DRM) video: the picture can't be read, so black-screen and frozen checks were skipped.")
    else:
        thumbs = thumbnails(frames)
        playing, pics = rep.samples[first:], thumbs[first:]
        lum = [mean(t) for t in pics]
        black = bool(lum) and sum(1 for y in lum if y <= BLACK_LUMA) / len(lum) >= BLACK_SHARE
        if black:
            rep.findings.append(Finding("critical", f"The picture is black (brightness {min(lum):.0f} of 255).",
                                        "The video plays but shows nothing.", check="picture"))
        frozen = 0.0 if black else longest_freeze(playing, pics)  # a black screen never changes: one finding, not two
        if frozen >= FROZEN_S:
            rep.findings.append(Finding("critical", f"The picture froze for {frozen:.0f} s while the video clock kept running.",
                                        "The picture should keep moving while the video plays.", check="picture"))

    if last["stallMs"] >= STALL_S * 1000:
        rep.findings.append(Finding("major", f"Buffering: the video stopped to load for {last['stallMs'] / 1000:.1f} s "
                                             f"({last['waits']} time{'s' if last['waits'] != 1 else ''}).",
                                    "Playback should not stall once it has started.", check="buffering"))

    if last["audio"] == "measured" and last["audioSamples"] >= 4:
        if last["peak"] < SILENT_PEAK:
            rep.findings.append(Finding("critical", "No sound: the sound track is silent.", "The video should have audible sound.", check="sound"))
    else:
        reason = last["audio"].removeprefix("unavailable: ")
        rep.unsure.append(f"Sound could not be checked ({reason}).")

    if last["hasSubs"]:
        if last["cues"] == 0:
            rep.findings.append(Finding("major", f"Subtitles are switched on, but no line appeared in {watch_s} s.",
                                        "The subtitle track should show text while the video plays.", check="subtitles"))
    else:
        rep.notes.append("No subtitle track on this video.")

    if not rep.findings and last["seekable"] and last["duration"] and last["duration"] - last["t"] > 6:
        _pause_and_seek(video, rep)
    return rep


def _pause_and_seek(video, rep: MediaReport) -> None:
    t1 = video.evaluate("(v) => { v.pause(); return v.currentTime; }")
    video.page.wait_for_timeout(1200)
    t2 = video.evaluate("(v) => v.currentTime")
    if abs(t2 - t1) > 0.2:
        rep.findings.append(Finding("major", "Pause did not stop the video.", "Pausing should stop the clock.", check="pause_seek"))
        return
    target = t2 + 4
    video.evaluate("(v, t) => { v.currentTime = t; return v.play(); }", target)
    video.page.wait_for_timeout(2500)
    t3 = video.evaluate("(v) => v.currentTime")
    if t3 < target + 0.5:
        rep.findings.append(Finding("major", f"Jumping ahead did not work (asked for {target:.0f} s, at {t3:.1f} s).",
                                    "Seeking should move playback forward and keep playing.", check="pause_seek"))
