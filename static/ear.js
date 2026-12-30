"use strict";
// Listens to a real piano through the microphone. It does not transcribe: the player knows which keys come next,
// so the ear only answers "was this key struck just now?". Nothing is recorded or sent anywhere.
// A tiny neural net (ear-model.js, trained by tools/train_ear.py) looks at the loudness of every semitone around the key.
class Ear {
  static LOW = 16; static BANDS = 116; static DOWN = 24; static UP = 36; static CHANNELS = 3;
  constructor(source, net = globalThis.EAR_MODEL && Ear.unpack(EAR_MODEL)) {
    this.ac = source.context; this.net = net; this.past = []; this.struck = new Map(); this.sure = new Map(); this.noise = -100; this.level = -140; this.last = []; this.hits = 0; this.clips = 0; this.wave = new Float32Array(2048);
    this.taps = [16384, 8192, 4096].map(size => {      // long windows separate low notes, short ones react sooner
      const a = this.ac.createAnalyser(); a.fftSize = size; a.smoothingTimeConstant = 0; source.connect(a); return {a, x: new Float32Array(size / 2)};
    });
    this.map = Array.from({length: Ear.BANDS}, (_, i) => {
      const f = 440 * 2 ** ((i + Ear.LOW - 69) / 12), k = f < 380 ? 0 : f < 1500 ? 1 : 2, bin = f / this.ac.sampleRate * this.taps[k].a.fftSize, r = Math.max(.5, bin * .022);
      return [k, Math.max(1, Math.round(bin - r)), Math.round(bin + r)];
    });
  }
  static unpack(m) {
    const raw = Uint8Array.from(atob(m.data), c => c.charCodeAt(0)), w = new Int16Array(raw.buffer); let i = 0;
    return m.layers.map(([n, k, s]) => { const W = Float32Array.from(w.subarray(i, i += n * k), v => v * s), b = Float32Array.from(w.subarray(i, i += k), v => v * s); return {n, k, W, b}; });
  }
  hear(t) {                                            // loudness of every semitone in dB
    const now = {t, v: new Float32Array(Ear.BANDS)}; for (const p of this.taps) p.a.getFloatFrequencyData(p.x);
    let top = -140; now.v.set(this.map.map(([k, lo, hi]) => { let m = -140; const x = this.taps[k].x; for (let i = lo; i <= hi; i++) if (x[i] > m) m = x[i]; if (m > top) top = m; return m; }));
    const quiet = Array.from(now.v).sort((a, b) => a - b)[Ear.BANDS >> 2]; this.level = top;
    this.noise = Math.max(-100, quiet < this.noise ? quiet : this.noise + Math.min(.02, quiet - this.noise));
    this.past.push(now); while (this.past.length > 2 && t - this.past[1].t > .24) this.past.shift();
    this.now = now; this.old = this.past[0]; this.mid = this.past.findLast(f => f.t <= t - .09) || this.past[0]; this.top = Math.max(-90, top);
    if (!this.last.length || t - this.last[this.last.length - 1][0] > .05) { this.last.push([t, top]); while (t - this.last[0][0] > 8) this.last.shift(); this.taps[2].a.getFloatTimeDomainData(this.wave); this.clips = this.clips * .97 + (this.wave.filter(x => Math.abs(x) > .985).length > 4 ? .03 : 0); }
  }
  // Is the piano clearly louder than the room? The room is what is left in the quietest moments. Measured: with 9 dB in
  // between every key is found, with 3 dB hardly any.
  health() {
    const v = this.last.map(x => x[1]).sort((a, b) => a - b), at = q => v.length ? v[Math.floor(v.length * q)] : -100, room = at(.1), loud = at(.95), clear = loud - room >= Ear.MARGIN;
    const state = this.clips > .1 ? "clip" : v.length < 40 ? "wait" : !clear && room > Ear.ROOM ? "room" : clear && loud < Ear.QUIET ? "quiet" : this.hits ? "good" : "wait";
    return {state, room, loud};
  }
  features(p, ago) {                                   // what the net sees, all between -1 and 1
    const n = Ear.DOWN + Ear.UP + 1, x = new Float32Array(n * Ear.CHANNELS + 2), c = v => Math.max(-1, Math.min(1, v)), fl = this.noise + 3;
    for (let d = 0; d < n; d++) {
      const i = p - Ear.LOW - Ear.DOWN + d, ok = i >= 0 && i < Ear.BANDS, v = ok ? Math.max(fl, this.now.v[i]) : fl;
      x[d] = ok ? c((v - this.top) / 30 + 1) : -1; x[n + d] = ok ? c((v - Math.max(fl, this.mid.v[i])) / 20) : 0; x[2 * n + d] = ok ? c((v - Math.max(fl, this.old.v[i])) / 20) : 0;
    }
    x[3 * n] = (p - 66) / 30; x[3 * n + 1] = c(ago * 2 - 1); return x;
  }
  ask(x) {
    let v = x; this.net.forEach(({n, k, W, b}, l) => { const o = new Float32Array(k); for (let j = 0; j < k; j++) { let s = b[j]; for (let i = 0; i < n; i++) s += W[j * n + i] * v[i]; o[j] = l < this.net.length - 1 ? Math.max(0, s) : s; } v = o; });
    return v[0];
  }
  // Call once per animation frame with the pitches that may come now. Returns those that were struck.
  listen(expected, t = this.ac.currentTime) {
    this.hear(t); const out = []; if (t - this.old.t < .08 || this.top <= -90) return out;
    for (const p of new Set(expected)) {
      const ago = t - (this.struck.get(p) ?? -9), n = ago > .13 && this.ask(this.features(p, ago)) > Ear.LIMIT ? (this.sure.get(p) || 0) + 1 : 0; this.sure.set(p, n);
      if (n >= 2) { out.push(p); this.hits++; this.struck.set(p, t); this.sure.set(p, 0); }
    }
    return out;
  }
}
Ear.ROOM = -66; Ear.MARGIN = 8; Ear.QUIET = -76;  // loudness in dB, from measurements with rising noise and a fading piano
Ear.LIMIT = 1;                                     // higher: fewer wrong keys slip through, but more right ones need a second try
