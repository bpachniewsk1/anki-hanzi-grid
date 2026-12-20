# Hanzi Grid, an Anki add-on.
# Copyright (C) 2026 bpachniewsk1
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The Drill view: a 20-question practice round for one HSK level (1–4).

- Vocabulary (12 questions): 80% words of the chosen level, 20% of lower
  levels (all of HSK 1 for HSK 1). Words you've started come first, and
  the ones still learning or young most often. Kinds: meaning → word,
  word → meaning, the right tones, the right measure word.
- Grammar (8 questions): points of the chosen level (70%) or lower (30%),
  from the Grammar view's notes. Kinds: fill in the key word, put the
  words in order, pick the translation.

Everything is made in the page from the data embedded here, so "New drill"
is instant and nothing leaves your computer. No user interface code in
Python, so it can be tested outside Anki.
"""

from __future__ import annotations

import json

from . import grid_data

LEVELS = [1, 2, 3, 4]
# The Grammar view's bands, as drill levels: "HSK 4–5" counts as 4.
GRAMMAR_BAND_LEVEL = {"HSK 1": 1, "HSK 2": 2, "HSK 3": 3, "HSK 4–5": 4}
COMMON_CLASSIFIERS = "个 只 本 张 条 件 辆 位 杯 双 把 块 家 台 支 篇 朵 棵 座 封 头 匹 间 套 瓶 碗 节 场".split()


def data_json(grid: grid_data.Grid, grammar_index: list, grammar_points: dict) -> str:
    """Everything the drill needs, as JSON for the page:
    words  [[text, pinyin, meaning, level, status, [classifiers]], ...]
           for HSK 1–4 words you have a card for;
    dict   every word of your decks up to 4 characters (to cut example
           sentences into words for the ordering questions);
    grammar [[level, title, pattern, key, [[zh, pinyin, en], ...]], ...]."""
    words = []
    seen = set()
    for e in grid.entries:
        if e.card_id and e.level in LEVELS and e.word.text not in seen and e.word.meaning:
            seen.add(e.word.text)
            words.append([e.word.text, e.word.pinyin, e.word.meaning, e.level, e.status, list(e.classifiers)])
    vocabulary = sorted({e.word.text for e in grid.entries if 1 < len(e.word.text) <= 4})
    grammar = []
    for band in grammar_index:
        level = GRAMMAR_BAND_LEVEL.get(band["label"])
        if level is None:
            continue
        for point in band["points"]:
            note = grammar_points.get(point["id"])
            if note and note.get("examples"):
                grammar.append([level, point["title"], note.get("pattern", ""), note.get("key", ""), note["examples"]])
    data = {"words": words, "dict": vocabulary, "grammar": grammar, "classifiers": COMMON_CLASSIFIERS}
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def html(level: int, pinyin: bool = True) -> str:
    """The view's page body (the script below fills it). `pinyin`: show
    the pinyin under every Chinese prompt and answer from the start."""
    buttons = "".join(
        f"<span class='pill{' on' if n == level else ''}' data-dlevel='{n}'>HSK {n}</span>" for n in LEVELS
    )
    return (
        "<div class='drill'>"
        f"<div class='dtop'><span class='seg'>{buttons}</span>"
        "<button class='settings' id='dnew'>New drill</button>"
        "<label class='toggle' title='Show the pinyin under the Chinese in every question'>"
        f"<input type='checkbox' id='dpinyin'{' checked' if pinyin else ''}><span class='knob'></span>Pinyin</label>"
        "<span id='dprog' class='counts'></span></div>"
        "<div id='dcard' class='dcard'></div>"
        "</div>"
    )


CSS = """
.drill { max-width: 46em; margin-top: 1em; }
.dtop { display: flex; align-items: center; gap: .6em; flex-wrap: wrap; }
.dtop .counts { margin: 0 0 0 auto; }
.dtop #dnew {
  font: inherit; font-weight: 500; color: var(--fg, black); background: var(--canvas, white); cursor: pointer;
  border: 1px solid var(--border-subtle, #e2e4e8); border-radius: 8px; padding: .3em .75em;
}
body[data-view="drill"] .legend { display: none; }
.dcard { margin-top: 1em; border: 1px solid var(--border-subtle, #e2e4e8); border-radius: 12px; padding: 22px 24px; min-height: 16em; }
.dcard .kind { font-size: 12px; color: var(--fg-subtle, gray); text-transform: uppercase; letter-spacing: .04em; }
.dcard .q { font-size: 17px; margin: 8px 0 4px; }
.dcard .big { font-family: var(--hz-font); font-size: calc(40px * var(--hz)); margin: 6px 0; }
.dcard .zh { font-family: var(--hz-font); font-size: calc(24px * var(--hz)); margin: 8px 0; }
.dcard .hint { color: var(--fg-subtle, gray); font-size: 14px; }
.dcard .pyl { color: var(--fg-subtle, gray); font-size: 16px; margin: -2px 0 6px; }
.dopts .opy { display: block; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; font-size: 13px; color: var(--fg-subtle, gray); margin-top: 2px; }
.dopts { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 16px; }
.dopts button, .chunks button {
  font: inherit; text-align: left; padding: 10px 14px; border-radius: 10px; cursor: pointer;
  border: 1px solid var(--border-subtle, #e2e4e8); background: var(--canvas, white); color: var(--fg, black);
}
.dopts button .n { color: var(--fg-subtle, gray); margin-right: .5em; font-size: 12px; }
.dopts button.hz, .chunks button { font-family: var(--hz-font); font-size: calc(20px * var(--hz)); }
.dopts button:hover:not(:disabled), .chunks button:hover { border-color: var(--fg-subtle, gray); }
.dopts button.right { border-color: #16a34a; background: rgba(22, 163, 74, .12); }
.dopts button.wrong { border-color: #dc2626; background: rgba(220, 38, 38, .1); }
.chunks { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; min-height: 2.6em; }
.chunks.answer { border-bottom: 2px solid var(--border-subtle, #e2e4e8); padding-bottom: 8px; }
.dfeed { margin-top: 16px; padding: 12px 14px; border-radius: 10px; background: var(--canvas-inset, #f1f2f4); }
.dfeed.good { background: rgba(22, 163, 74, .12); }
.dfeed.bad { background: rgba(220, 38, 38, .08); }
.dfeed .zh { font-size: calc(20px * var(--hz)); margin: 4px 0; }
.dact { margin-top: 14px; display: flex; gap: 8px; }
.dact button { font: inherit; font-weight: 500; padding: 8px 16px; border-radius: 8px; border: 0; cursor: pointer; background: var(--fg, #111); color: var(--canvas, white); }
.dact button.ghost { background: var(--canvas-inset, #f1f2f4); color: var(--fg, black); }
.dscore { font-size: 44px; font-weight: 650; letter-spacing: -.02em; }
.dmiss { margin-top: 12px; }
.dmiss div { padding: 6px 0; border-top: 1px solid var(--border-subtle, #e2e4e8); }
"""

# The drill itself. Questions are drawn at random from the pools; each is
# {kind, prompt html, options or chunks, answer, explain html}.
JS = r"""
(() => {
  const D = window.hgDrill;
  const card = document.getElementById("dcard");
  const prog = document.getElementById("dprog");
  const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const rand = (n) => Math.floor(Math.random() * n);
  const shuffle = (a) => { a = a.slice(); for (let i = a.length - 1; i > 0; i--) { const j = rand(i + 1); [a[i], a[j]] = [a[j], a[i]]; } return a; };
  const WEIGHT = {0: 1, 1: 4, 2: 4, 3: 2, 4: 1, 5: 1};  // learning and young words come up most
  function pickWeighted(pool, n, used) {
    const out = [];
    let items = pool.filter((w) => !used.has(w[0]));
    while (out.length < n && items.length) {
      const total = items.reduce((s, w) => s + WEIGHT[w[4]], 0);
      let r = Math.random() * total, i = 0;
      while ((r -= WEIGHT[items[i][4]]) > 0) i++;
      out.push(items[i]); used.add(items[i][0]); items.splice(i, 1);
    }
    return out;
  }
  function others(pool, n, avoid, key) {
    const seen = new Set(avoid.map(key));
    const out = [];
    for (const item of shuffle(pool)) {
      const k = key(item);
      if (!seen.has(k)) { seen.add(k); out.push(item); }
      if (out.length >= n) break;
    }
    return out;
  }

  // Tones: other tones on one syllable of the pinyin, e.g. xué -> xuě.
  const MARKS = {a: "āáǎàa", e: "ēéěèe", i: "īíǐìi", o: "ōóǒòo", u: "ūúǔùu", "ü": "ǖǘǚǜü"};
  const BASE = {};
  for (const [v, m] of Object.entries(MARKS)) for (let t = 0; t < 4; t++) BASE[m[t]] = [v, t];
  function toneVariants(pinyin) {
    const spots = [];
    [...pinyin].forEach((ch, i) => { if (BASE[ch]) spots.push(i); });
    const out = new Set();
    for (let tries = 0; tries < 40 && out.size < 3 && spots.length; tries++) {
      const chars = [...pinyin];
      const i = spots[rand(spots.length)];
      const [v, t] = BASE[chars[i]];
      let nt = rand(4); if (nt === t) nt = (nt + 1 + rand(3)) % 4;
      chars[i] = MARKS[v][nt];
      const s = chars.join("");
      if (s !== pinyin) out.add(s);
    }
    return [...out];
  }

  // Cut a sentence into words you know (longest first) for ordering.
  const DICT = new Set(D.dict);
  function chunks(zh) {
    const text = zh.replace(/[。！？!?.]+$/, "");
    const out = [];
    for (let i = 0; i < text.length;) {
      let len = Math.min(4, text.length - i);
      while (len > 1 && !DICT.has(text.substr(i, len))) len--;
      let piece = text.substr(i, len);
      i += len;
      while (i < text.length && /[，,、：:；;]/.test(text[i])) piece += text[i++];
      out.push(piece);
    }
    return out;
  }

  function vocabQuestion(w, pool) {
    const [text, pinyin, meaning, level, status, cls] = w;
    const kinds = ["toword", "tomeaning", "tones"];
    const realCl = cls.filter((c) => c !== "个");
    if (realCl.length) kinds.push("measure");
    const kind = kinds[rand(kinds.length)];
    const same = pool.filter((x) => x[0].length === text.length);
    const explain = `<div class='zh'>${esc(text)}</div><div>${esc(pinyin)} · ${esc(meaning)}</div>`;
    if (kind === "toword") {
      const opts = shuffle([w, ...others(same.length > 6 ? same : pool, 3, [w], (x) => x[0])]);
      return {kind: "Which word means…", prompt: `<div class='q'>${esc(meaning)}</div>`, options: opts.map((x) => x[0]), hz: true,
              optPy: opts.map((x) => x[1]), answer: opts.indexOf(w), explain};
    }
    if (kind === "tomeaning") {
      const opts = shuffle([w, ...others(pool, 3, [w], (x) => x[2])]);
      return {kind: "What does it mean?", prompt: `<div class='big'>${esc(text)}</div>`, py: pinyin, options: opts.map((x) => x[2]),
              answer: opts.indexOf(w), explain};
    }
    if (kind === "tones") {
      let wrong = toneVariants(pinyin);
      if (wrong.length < 3) wrong = wrong.concat(others(same, 3 - wrong.length, [w], (x) => x[1]).map((x) => x[1]));
      const opts = shuffle([pinyin, ...wrong.slice(0, 3)]);
      return {kind: "Which pinyin is right?", prompt: `<div class='big'>${esc(text)}</div><div class='hint'>${esc(meaning)}</div>`,
              options: opts, answer: opts.indexOf(pinyin), explain};
    }
    const right = realCl[0];
    const wrong = shuffle(D.classifiers.filter((c) => !cls.includes(c))).slice(0, 3);
    const opts = shuffle([right, ...wrong]);
    return {kind: "Which measure word?", prompt: `<div class='zh'>一 ＿ ${esc(text)}</div>`, py: pinyin,
            after: `<div class='hint'>${esc(meaning)}</div>`, options: opts, hz: true, answer: opts.indexOf(right),
            explain: `<div class='zh'>一${esc(right)}${esc(text)}</div><div>${esc(pinyin)} · ${esc(meaning)}${cls.length > 1 ? " · also: " + esc(cls.filter((c) => c !== right).join(" ")) : ""}</div>`};
  }

  function grammarQuestion(g, pool) {
    const [level, title, pattern, key, examples] = g;
    const [zh, py, en] = examples[rand(examples.length)];
    const explain = `<div class='zh'>${esc(zh)}</div><div>${esc(py)}</div><div>${esc(en)}</div>` +
      `<div class='hint'>${esc(title)}${pattern ? " · " + esc(pattern) : ""}</div>`;
    const kinds = ["translate"];
    if (key && zh.includes(key)) kinds.push("cloze", "cloze");
    const pieces = chunks(zh);
    if (pieces.length >= 3 && pieces.length <= 8 && new Set(pieces).size === pieces.length) kinds.push("order", "order");
    const kind = kinds[rand(kinds.length)];
    if (kind === "cloze") {
      const keys = [...new Set(pool.map((x) => x[3]).filter((k) => k && k !== key && !zh.includes(k)))];
      const sameLen = keys.filter((k) => k.length === key.length);
      const wrong = shuffle(sameLen.length >= 3 ? sameLen : keys).slice(0, 3);
      const opts = shuffle([key, ...wrong]);
      return {kind: "Fill in the gap", prompt: `<div class='zh'>${esc(zh.replace(key, "＿＿"))}</div>`, py,
              after: `<div class='hint'>${esc(en)}</div>`, options: opts, hz: true, answer: opts.indexOf(key), explain};
    }
    if (kind === "order") {
      return {kind: "Put the words in order", prompt: `<div class='q'>${esc(en)}</div>`, chunks: pieces, explain};
    }
    const all = pool.flatMap((x) => x[4]).filter((e) => e[2] !== en);
    const opts = shuffle([en, ...others(all, 3, [], (e) => e[2]).map((e) => e[2])]);
    return {kind: "What does it mean?", prompt: `<div class='zh'>${esc(zh)}</div>`, py, options: opts, answer: opts.indexOf(en), explain};
  }

  function makeDrill(level) {
    const words = D.words.filter((w) => w[3] <= level);
    const started = (ws) => { const s = ws.filter((w) => w[4] > 0); return s.length >= 8 ? s : ws; };
    const cur = started(words.filter((w) => w[3] === level));
    const low = started(words.filter((w) => w[3] < level));
    const used = new Set();
    // 20% of 12 is 2.4: 2 or 3 lower-level words, 2.4 on average.
    const nLow = level === 1 || !low.length ? 0 : (Math.random() < 0.4 ? 3 : 2);
    const chosen = pickWeighted(cur, 12 - nLow, used).concat(pickWeighted(low, nLow, used));
    const vocab = chosen.map((w) => Object.assign(vocabQuestion(w, w[3] === level ? cur : low), {level: w[3], status: w[4]}));

    const gCur = D.grammar.filter((g) => g[0] === level);
    const gLow = D.grammar.filter((g) => g[0] < level);
    const nGLow = level === 1 || !gLow.length ? 0 : 2;  // about 30% of 8
    const gPool = D.grammar.filter((g) => g[0] <= level);
    const points = shuffle(gCur).slice(0, 8 - nGLow).concat(shuffle(gLow).slice(0, nGLow));
    const grammar = points.map((g) => Object.assign(grammarQuestion(g, gPool), {level: g[0], grammar: true}));
    return shuffle(vocab.concat(grammar));
  }

  window.hgMakeDrill = makeDrill;  // for tests
  let level = Number(document.querySelector("[data-dlevel].on")?.dataset.dlevel || 1);
  let questions = [], at = 0, score = 0, missed = [], answered = false, built = [];
  const pinyinBox = document.getElementById("dpinyin");
  const showPy = () => !pinyinBox || pinyinBox.checked;
  if (pinyinBox) pinyinBox.addEventListener("change", () => {
    pycmd("drill_pinyin:" + (pinyinBox.checked ? "1" : "0"));
    // Redraw the question (not once it's answered: that would undo the answer).
    if (!answered && at < questions.length) show();
  });

  function start() {
    questions = makeDrill(level); at = 0; score = 0; missed = []; show();
  }
  function progress() {
    prog.textContent = at < questions.length ? `Question ${at + 1} of ${questions.length} · ${score} right` : "";
  }
  function show() {
    answered = false;
    progress();
    if (at >= questions.length) return finish();
    const q = questions[at];
    let body = `<div class='kind'>${esc(q.kind)}</div>${q.prompt}`;
    if (q.py && showPy()) body += `<div class='pyl'>${esc(q.py)}</div>`;
    body += q.after || "";
    if (q.options) {
      body += "<div class='dopts'>" + q.options.map((o, i) =>
        `<button class='${q.hz ? "hz" : ""}' data-opt='${i}'><span class='n'>${i + 1}</span>${esc(o)}` +
        (q.optPy && showPy() ? `<span class='opy'>${esc(q.optPy[i])}</span>` : "") + "</button>").join("") + "</div>";
    } else {
      built = [];
      body += "<div class='chunks answer' id='built'></div><div class='chunks' id='pool'>" +
        shuffle(q.chunks.map((c, i) => [c, i])).map(([c, i]) => `<button data-chunk='${i}'>${esc(c)}</button>`).join("") +
        "</div><div class='dact'><button id='check'>Check</button><button class='ghost' id='reset'>Start over</button></div>";
    }
    card.innerHTML = body + "<div id='after'></div>";
  }
  function feedback(good, q) {
    answered = true;
    if (good) score++; else missed.push(q);
    document.getElementById("after").innerHTML =
      `<div class='dfeed ${good ? "good" : "bad"}'><b>${good ? "Right!" : "Not quite."}</b>${q.explain}</div>` +
      `<div class='dact'><button id='next'>${at + 1 < questions.length ? "Next" : "See results"}</button></div>`;
    progress();
  }
  function finish() {
    const pct = Math.round(100 * score / questions.length);
    card.innerHTML = `<div class='kind'>HSK ${level} drill done</div><div class='dscore'>${score} / ${questions.length}</div>` +
      `<div class='hint'>${pct >= 90 ? "Excellent!" : pct >= 70 ? "Good work." : "Keep going: these come back next time."}</div>` +
      (missed.length ? "<div class='dmiss'><h3>To review</h3>" + missed.map((q) => `<div>${q.explain}</div>`).join("") + "</div>" : "") +
      "<div class='dact'><button id='again'>New drill</button></div>";
  }

  document.addEventListener("click", (event) => {
    const lv = event.target.closest("[data-dlevel]");
    if (lv) {
      level = Number(lv.dataset.dlevel);
      for (const p of document.querySelectorAll("[data-dlevel]")) p.classList.toggle("on", p === lv);
      pycmd("drill_level:" + level);
      return start();
    }
    if (event.target.closest("#dnew, #again")) return start();
    if (event.target.closest("#next")) { at++; return show(); }
    const q = questions[at];
    if (!q || answered) return;
    const opt = event.target.closest("[data-opt]");
    if (opt) {
      const i = Number(opt.dataset.opt);
      const buttons = card.querySelectorAll("[data-opt]");
      buttons.forEach((b) => { b.disabled = true; });
      buttons[q.answer].classList.add("right");
      if (i !== q.answer) opt.classList.add("wrong");
      return feedback(i === q.answer, q);
    }
    const chunk = event.target.closest("[data-chunk]");
    if (chunk) {
      const target = chunk.parentElement.id === "pool" ? "built" : "pool";
      document.getElementById(target).appendChild(chunk);
      return;
    }
    if (event.target.closest("#reset")) {
      const pool = document.getElementById("pool");
      for (const b of [...document.querySelectorAll("#built [data-chunk]")]) pool.appendChild(b);
      return;
    }
    if (event.target.closest("#check")) {
      const order = [...document.querySelectorAll("#built [data-chunk]")].map((b) => Number(b.dataset.chunk));
      if (order.length < q.chunks.length) return;
      // Right if it spells the sentence (two identical pieces may swap).
      const good = order.map((i) => q.chunks[i]).join("") === q.chunks.join("");
      document.querySelectorAll("[data-chunk]").forEach((b) => { b.disabled = true; });
      return feedback(good, q);
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.target.tagName === "INPUT" || event.target.tagName === "TEXTAREA") return;
    const q = questions[at];
    if (event.key === "Enter") {
      const next = document.getElementById("next") || document.getElementById("again");
      if (next) { event.preventDefault(); next.click(); }
      else if (document.getElementById("check")) document.getElementById("check").click();
      return;
    }
    if (q && q.options && !answered && /^[1-4]$/.test(event.key)) {
      const b = card.querySelector(`[data-opt='${Number(event.key) - 1}']`);
      if (b) b.click();
    }
  });
  start();
})();
"""
