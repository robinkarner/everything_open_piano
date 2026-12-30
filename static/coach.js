"use strict";
// The coach decides when a passage is worth repeating. The rules, in plain words:
// 1. Never interrupt. The song is cut into passages of whole bars, a decision only falls at the end of a passage.
// 2. Slips do not matter. Only several mistakes or real stops in one passage bring it back, with one bar of run-up.
// 3. Every repeat changes something: slower first, then the weaker hand alone, then both hands again.
// 4. Progress counts. Who starts at 40% does not have to reach the same mark as someone who starts at 80%.
// 5. Always an end. After the chosen number of repeats the song moves on, and after two hard passages it goes easier on you.
class Coach {
  static LEVELS = {easy: {goal: .7, hard: 3}, normal: {goal: .85, hard: 2}, strict: {goal: .95, hard: 1}};
  static MIN = 7;                                    // seconds a passage lasts at least at full tempo
  constructor() { this.set = {level: "normal", bars: 4, max: 3, slower: true, apart: true}; this.blocks = []; this.reset(); }
  reset() { this.log = new Map(); this.pending = []; this.drill = null; this.pace = []; this.tired = 0; this.from = 0; this.orient = true; this.hard = new Map(); }
  load(song) { this.bars = Coach.barTimes(song); this.cut(song.duration); this.reset(); }

  // Start of every bar in seconds, taken from the notes themselves, because the tempo can change
  static barTimes(song) {
    const at = new Map(); for (const n of song.notes) if (n.q !== undefined && !at.has(n.q)) at.set(n.q, n.start);
    const pts = [...at].sort((a, b) => a[0] - b[0]), m = song.meter; if (!m || pts.length < 2) return Array.from({length: Math.ceil(song.duration / 2.5)}, (_, i) => i * 2.5);
    const o = song.options || {}, sigs = !m.exact && o.meter ? [[0, o.meter, 4]] : m.bars, size = q => { const s = sigs.findLast(s => s[0] <= q + .01) || sigs[0]; return s[1] * 4 / s[2]; };
    const time = q => { let i = pts.findIndex(p => p[0] >= q); if (i < 0) i = pts.length - 1; const b = pts[Math.max(1, i)], a = pts[Math.max(1, i) - 1]; return a[1] + (b[1] - a[1]) * (q - a[0]) / (b[0] - a[0]); };
    const up = m.exact ? m.pickup : (m.pickup + (o.shift || 0)) % size(0), out = [], end = pts[pts.length - 1][0]; if (up) out.push(0);
    for (let q = up || 0; q <= end + .01; q += size(q)) { const t = q ? time(q) : 0; if (!out.length || t > out[out.length - 1] + .05) out.push(t); }
    out.up = !!up; return out;
  }
  cut(duration) {
    const b = this.bars, out = []; let i = 0;
    while (i < b.length) { let j = Math.min(b.length, i + this.set.bars + (i === 0 && b.up ? 1 : 0)); while (j < b.length && b[j] - b[i] < Coach.MIN) j = Math.min(b.length, j + this.set.bars); out.push({i, j, a: b[i], b: j < b.length ? b[j] : duration}); i = j; }
    const z = out[out.length - 1], y = out[out.length - 2]; if (y && (z.j - z.i < this.set.bars / 2 || z.b - z.a < Coach.MIN / 2)) { y.j = z.j; y.b = z.b; out.pop(); }
    this.duration = duration; this.blocks = out;
  }
  name({i, j}) { const k = this.bars.up ? 0 : 1, a = Math.max(1, i + k), b = j - 1 + k; return a >= b ? `Bar ${b}` : `Bars ${a} to ${b}`; }
  at(t) { return this.blocks.findLast(k => k.a <= t + .001) || this.blocks[0]; }
  entry(start) { let e = this.log.get(start); if (!e) this.log.set(start, e = {wrong: 0, wait: 0, hand: ""}); return e; }

  // What happens at the keyboard
  wrong(p, waiting, now) {                           // brushing a neighbor while hitting the right key is a slip of the hand, not a mistake
    if (this.orient) return; this.pending.push({now, p, ids: waiting.map(n => n.id), start: waiting[0].start, hand: waiting[0].hand, near: waiting.some(n => Math.abs(n.pitch - p) <= 2)});
  }
  settle(now, done, missed) { this.pending = this.pending.filter(w => { if (now - w.now < .13) return true; if (w.near && w.ids.every(i => done.has(i))) return false; const e = this.entry(w.start); e.wrong++; e.hand ||= w.hand; for (const i of w.ids) missed.add(i); return false; }); }
  waited(note, dt) { if (this.orient) return; const e = this.entry(note.start); e.wait += dt; e.hand ||= note.hand; }
  right(start) { this.orient = false; if (this.seen === start) return; this.seen = start; const w = this.log.get(start)?.wait || 0; if (w < 20) { this.pace.push(w); if (this.pace.length > 40) this.pace.shift(); } }

  // How did a passage go? Waiting is judged by your own pace, so slow and steady is fine. Very long waits are a break.
  judge(block, notes, mine) {
    const mid = this.pace.length > 7 ? [...this.pace].sort((a, b) => a - b)[this.pace.length >> 1] : 1, starts = new Set(notes.filter(n => mine(n) && n.start >= block.a - .001 && n.start < block.b - .001).map(n => n.start));
    let bad = 0, hard = 0; const hands = {L: 0, R: 0};
    for (const s of starts) { const e = this.log.get(s); if (!e) continue; const w = e.wait > 20 ? 0 : e.wait, stuck = e.wrong >= 3 || w > Math.max(5, mid * 6), off = stuck || e.wrong > 0 || w > Math.max(2, mid * 3); if (off) { bad++; hands[e.hand] += stuck ? 2 : 1; } if (stuck) hard++; }
    return {n: starts.size, bad, hard, share: starts.size ? 1 - bad / starts.size : 1, weak: hands.L > hands.R ? "L" : "R"};
  }
  // Called when a passage ends. Returns null to go on, or how to repeat it.
  end(block, notes, mine, both) {
    const rule = Coach.LEVELS[this.set.level], d = this.drill; if (!rule || (!d && this.from > block.a + (block.b - block.a) * .4)) return null;
    const r = this.judge(block, notes, mine), solo = d?.only; if (r.n < 3) { this.drill = null; return null; }
    if (!d) this.hard.set(block, r); const first = d ? d.first : r.share, goal = Math.min(rule.goal, first + (rule.goal - first) * .6);
    const fine = d ? r.share >= goal && r.hard < rule.hard + 1 : (r.share >= rule.goal && r.hard < rule.hard) || (r.bad < 2 && !(rule.hard === 1 && r.hard)), max = this.tired >= 2 ? 1 : this.set.max, rep = d ? d.rep : 0;
    if (!solo && (fine || rep >= max)) { if (d) { this.result = fine ? "got" : "later"; if (fine) this.hard.set(block, r); } this.tired = fine ? 0 : this.tired + 1; this.drill = null; return null; }
    const k = rep + 1, only = both && this.set.apart && !solo && k === 2 && max >= 3 ? r.weak : null;
    this.drill = {block, rep: k, max, first, bad: solo ? 0 : r.bad, only, slow: this.set.slower ? Math.max(.6, 1 - .12 * k) : 1}; this.again(block); return this.drill;
  }
  again(block) { for (const s of [...this.log.keys()]) if (s >= block.a - .001) this.log.delete(s); this.pending = []; this.orient = true; this.seen = null; }
  runUp(block) { return block.i > 0 ? this.bars[block.i - 1] : 0; }
  worst() { let w = null; for (const [b, r] of this.hard) if (r.bad >= 2 && (!w || r.share < w[1].share)) w = [b, r]; return w && w[0]; }
}
