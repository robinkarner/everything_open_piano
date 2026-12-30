"use strict";
// Plays random piano music into the ear, offline and faster than real time. Used by tools/train_ear.py and tests/test_ear.py.
function rng(seed) { let s = seed; return () => { s |= 0; s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
async function piano(ac, rnd, timbre, rough) {
  const SR = ac.sampleRate, bufs = new Map(), mix = ac.createGain(), out = ac.createGain(), u = (a, b) => a + rnd() * (b - a); mix.connect(ac.destination);
  if (timbre === "grand") for (let o = 0; o <= 7; o++) await Promise.all([["C",0],["Ds",3],["Fs",6],["A",9]].map(async ([n, k]) => { if (12 * (o + 1) + k < 21) return; const r = await fetch(`/static/sound/${n}${o}.mp3`), b = await ac.decodeAudioData(await r.arrayBuffer()), d = b.getChannelData(0); let i = 0; while (i < d.length && Math.abs(d[i]) < .004) i++; bufs.set(12 * (o + 1) + k, [b, i / b.sampleRate]); }));
  let tail = mix; const add = (type, f, gain = 0, q = .7) => { const b = ac.createBiquadFilter(); b.type = type; b.frequency.value = f; b.gain.value = gain; b.Q.value = q; tail.connect(b); tail = b; };
  const cents = rough ? u(-14, 14) : 0;
  if (rough) {                                       // a cheap microphone in a real room
    add("highpass", u(40, 180)); add("lowpass", u(3500, 11000)); add("peaking", u(200, 3000), u(-9, 9), 1); add("peaking", u(200, 3000), u(-9, 9), 1.5);
    const ir = ac.createBuffer(1, SR * .9, SR), d = ir.getChannelData(0), k = u(5, 14), a = u(.005, .04); for (let i = SR * .004 | 0; i < d.length; i++) d[i] = (rnd() * 2 - 1) * Math.exp(-i / SR * k) * a;
    const c = ac.createConvolver(); c.normalize = false; c.buffer = ir; tail.connect(c).connect(out);
    const nb = ac.createBuffer(1, SR * 3, SR), e = nb.getChannelData(0), lv = 10 ** u(-4, -2.5); let y = 0; for (let i = 0; i < e.length; i++) { y = y * .9 + (rnd() * 2 - 1) * .4; e[i] = y * lv; } const q = ac.createBufferSource(); q.buffer = nb; q.loop = true; q.connect(out); q.start();
  }
  tail.connect(out); out.gain.value = rough ? 10 ** u(-.9, .3) : 1;
  const roll = u(.5, 1.7), B = u(.7e-4, 4e-4), body = Array.from({length: 16}, () => u(.25, 1.3)), spread = u(1, 2.2);
  const play = (p, t, vel, len) => {
    const g = ac.createGain(); g.connect(mix); g.gain.setValueAtTime(vel, t); g.gain.setTargetAtTime(0, t + len, .07);
    if (timbre === "grand") { let k = null; for (const m of bufs.keys()) if (k === null || Math.abs(m - p) < Math.abs(k - p)) k = m; const [b, skip] = bufs.get(k), s = ac.createBufferSource(), f = ac.createBiquadFilter(); f.frequency.value = 1200 + vel * 9000; s.buffer = b; s.playbackRate.value = 2 ** ((p - k + cents / 100) / 12); s.connect(f).connect(g); s.start(t, skip); s.stop(t + len + .6); return; }
    const f0 = 440 * 2 ** ((p - 69 + cents / 100) / 12), b = B * 2 ** (Math.max(0, p - 60) / 9);
    for (let h = 1; h <= 16; h++) { const f = h * f0 * Math.sqrt(1 + b * h * h); if (f > 7000) break; const o = ac.createOscillator(), e = ac.createGain(), T = u(.8, 1.2) * spread * 2 ** ((48 - p) / 18) / (1 + h * .18); o.frequency.value = f * u(.9995, 1.0005);
      e.gain.setValueAtTime(0, t); e.gain.linearRampToValueAtTime(.32 * h ** -(roll + (1 - vel) * .5) * body[h - 1] * u(.6, 1.2), t + .004); e.gain.setTargetAtTime(0, t + .005, T); o.connect(e).connect(g); o.start(t); o.stop(t + len + .5); }
    const n = ac.createBuffer(1, SR * .03, SR), d = n.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = (rnd() * 2 - 1) * (1 - i / d.length) * .06; const s = ac.createBufferSource(); s.buffer = n; s.connect(g); s.start(t);
  };
  return {out, play, mix};
}
// People talking and fingers tapping while someone plays
function chatter(ac, rnd, to, from, till, loud) {
  const SR = ac.sampleRate, u = (a, b) => a + rnd() * (b - a), g = ac.createGain(); g.gain.value = loud; g.connect(to); const base = u(90, 240);
  for (let t = from; t < till;) {
    if (rnd() < .15) { t += u(.2, .9); continue; }
    const len = u(.07, .32), o = ac.createOscillator(), e = ac.createGain(), f = base * u(.8, 1.3); o.type = "sawtooth"; o.frequency.setValueAtTime(f, t); o.frequency.linearRampToValueAtTime(f * u(.85, 1.15), t + len);
    e.gain.setValueAtTime(0, t); e.gain.linearRampToValueAtTime(u(.3, 1), t + u(.01, .05)); e.gain.setTargetAtTime(0, t + len * .7, .03);
    for (const [c, q, a] of [[u(280, 850), 5, 1], [u(900, 2400), 8, .6], [u(2400, 3300), 9, .3]]) { const b = ac.createBiquadFilter(), v = ac.createGain(); b.type = "bandpass"; b.frequency.value = c; b.Q.value = q; v.gain.value = a; o.connect(b).connect(v).connect(e); } e.connect(g); o.start(t); o.stop(t + len + .2); t += len + (rnd() < .3 ? u(.05, .25) : .01);
  }
  for (let t = from; t < till; t += u(.08, .7)) { const n = ac.createBuffer(1, SR * .03 | 0, SR), d = n.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = (rnd() * 2 - 1) * Math.exp(-i / SR * 220); const s = ac.createBufferSource(), b = ac.createBiquadFilter(), v = ac.createGain(); b.type = "bandpass"; b.frequency.value = u(200, 3500); b.Q.value = 1; v.gain.value = u(.2, 1.2); s.buffer = n; s.connect(b).connect(v).connect(g); s.start(t); }
}
function grip(rnd, last) {                           // what a player might strike: single notes, chords, both hands, repeats
  const int = (a, b) => a + Math.floor(rnd() * (b - a + 1)), x = rnd(); if (last && x < .16) return last;
  if (last && x < .3) return [Math.max(36, Math.min(96, last[last.length - 1] + [-2, -1, 1, 2][int(0, 3)]))];
  const right = () => { const r = int(55, 88), k = int(0, 2); return [[r], [r, r + int(3, 9)], [r, r + int(3, 4), r + int(7, 9)]][k]; }, left = () => { const r = int(36, 58), k = int(0, 3); return [[r], [r], [r, r + 12], [r, r + 7, r + int(9, 12)]][k]; };
  const y = rnd(), n = y < .4 ? right() : y < .65 ? left() : [...left(), ...right()]; return [...new Set(n)].filter(p => p <= 96);
}
async function training({timbre, seed, seconds}) {
  const rnd = rng(seed), SR = 48000, ac = new OfflineAudioContext(1, SR * seconds, SR), {out, play, mix} = await piano(ac, rnd, timbre, rnd() < .85), ear = new Ear(out), ev = [];
  let t = .4, last = null; while (t < seconds - 1) { last = grip(rnd, last); const vel = .15 + rnd() * .75, len = rnd() < .3 ? .1 : .15 + rnd() * 1.6, ps = last.filter(() => rnd() > .04); for (const p of ps) play(p, t + rnd() * .015, vel * (.7 + rnd() * .5), len); ev.push({t, ps}); t += .13 + rnd() ** 2 * .9; }
  if (rnd() < .5) chatter(ac, rnd, mix, .2, seconds - 1, 10 ** (rnd() * 1.3 - 1.9));
  const rows = [], Y = [], N = 61 * 3 + 2;
  for (let q = 1; q * 1024 < ac.length; q++) { const now = q * 1024 / SR; ac.suspend(now).then(() => {
    ear.hear(now); if (now > .3 && rnd() < .7) {
      const strikes = p => ev.filter(e => e.t <= now && e.ps.includes(p)).map(e => e.t), near = ev.filter(e => e.t <= now && e.t > now - .5), C = new Map();
      const put = p => { if (p < 36 || p > 96 || C.has(p)) return; const s = strikes(p), a = s.length ? now - s[s.length - 1] : 9; let y = a >= .04 && a <= .2 ? 1 : a > .3 ? 0 : null; if (y === null) return; C.set(p, [y, y ? (s.length > 1 ? now - s[s.length - 2] : 9) : a]); };
      for (const e of near) for (const p of e.ps) put(p);
      const all = near.flatMap(e => e.ps); for (let i = 0; i < 5 && all.length; i++) put(all[Math.floor(rnd() * all.length)] + [-12, 12, -1, 1, -2, 2, 7, -7, 5, -5, 19, -19, 24, 4, 3, -12, 12][Math.floor(rnd() * 17)]); put(36 + Math.floor(rnd() * 61));
      for (const [p, [y, a]] of C) { if (y && rnd() < .2) a > 5 || 0; rows.push(Int8Array.from(ear.features(p, a), v => Math.round(v * 127))); Y.push(y); }
    } ac.resume(); }); }
  await ac.startRendering(); const X = new Uint8Array(rows.length * (N + 1)); rows.forEach((r, i) => { X.set(new Uint8Array(r.buffer), i * (N + 1)); X[i * (N + 1) + N] = Y[i]; });
  let s = ""; for (let i = 0; i < X.length; i += 32768) s += String.fromCharCode(...X.subarray(i, i + 32768)); return btoa(s);
}
// Fixed situations with a known right answer. Something else is still ringing, then keys are struck.
async function exam({timbre, rough, trials, seed, talk = 0}) {
  const rnd = rng(seed), SR = 48000, GAP = 1.5, int = (a, b) => a + Math.floor(rnd() * (b - a + 1)), ac = new OfflineAudioContext(1, SR * (trials * GAP + 1), SR), {out, play, mix} = await piano(ac, rnd, timbre, rough), T = [];
  const kinds = ["single", "chord", "both hands", "repeat", "semitone", "tone", "fifth", "octave up", "octave down", "missing note", ...(talk ? ["only talking", "only talking"] : [])], pick = a => a[int(0, a.length - 1)];
  for (let i = 0; i < trials; i++) {
    const kind = kinds[i % kinds.length], t = .8 + i * GAP, base = int(40, 88), vel = .2 + rnd() * .6; let want = [base], hit = [base], miss = null;
    const chord = () => { const r = int(48, 76); return [r, r + int(3, 4), r + 7]; };
    if (kind === "chord") want = hit = chord(); if (kind === "both hands") want = hit = [int(38, 52), ...chord().map(p => Math.max(p, 57))].filter((p, i, a) => a.indexOf(p) === i);
    if (kind === "semitone") hit = [base + pick([1, -1])]; if (kind === "tone") hit = [base + pick([2, -2])]; if (kind === "fifth") hit = [base + pick([7, -7])]; if (kind === "octave up") hit = [Math.min(96, base + 12)]; if (kind === "octave down") hit = [Math.max(28, base - 12)];
    if (kind === "missing note") { want = chord(); miss = pick(want); hit = want.filter(p => p !== miss); }
    if (kind === "only talking") hit = [];
    const ring = kind === "repeat" ? [base] : [int(40, 58), int(60, 84)].filter(p => !want.includes(p)), dt = .25 + rnd() * .25;
    for (const p of ring) play(p, t - dt, vel, rnd() < .5 ? dt - .05 : .8); for (const p of hit) play(p, t, vel * (.8 + rnd() * .4), .5); T.push({kind, t, t0: t - dt, want, hit, miss, ring, heard: new Set(), got: new Map()});
  }
  if (talk) chatter(ac, rnd, mix, .1, trials * GAP, talk);
  const ear = new Ear(out);
  for (let q = 1; q * 768 < ac.length; q++) { const now = q * 768 / SR, c = T.find(x => now > x.t0 - .3 && now < x.t + .5); if (!c) continue;
    ac.suspend(now).then(() => { const main = now > c.t - .03; for (const p of ear.listen(main ? c.want.filter(p => !c.got.has(p)) : now > c.t0 ? c.ring.filter(p => !c.heard.has(p)) : [], now)) main ? c.got.set(p, now - c.t) : c.heard.add(p); ac.resume(); }); }
  await ac.startRendering(); const R = {}, lat = [], bad = [];
  for (const c of T) { const r = R[c.kind] ??= [0, 0], good = ["single", "chord", "both hands", "repeat"].includes(c.kind); r[1]++; const right = good ? c.want.every(p => c.got.has(p)) : c.miss !== null ? !c.got.has(c.miss) : !c.got.size;
    if (right) r[0]++; else bad.push(`${c.kind}: want ${c.want} struck ${c.hit} heard ${[...c.got].map(([p, l]) => p + "@" + l.toFixed(2))}`); if (good) lat.push(...c.got.values()); }
  return {R, bad, lat};
}
