/* Learn Mode front end. Python owns all state and grading; this file only
 * renders the view it is given and sends the learner's input back. */
(function () {
  "use strict";

  const app = () => document.getElementById("app");
  let state = null;
  let locked = false; // ignore input while showing feedback
  let advanceTimer = null;

  function send(cmd, extra) {
    pycmd("learn:" + JSON.stringify(Object.assign({ cmd: cmd }, extra || {})));
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));
  }

  function header(p) {
    const fam = p.total ? (100 * p.familiar) / p.total : 0;
    const mas = p.total ? (100 * p.mastered) / p.total : 0;
    return `<div class="lm-header">
      <div class="lm-bar" title="Mastered ${p.mastered} · Familiar ${p.familiar}">
        <div class="mastered" style="width:${mas}%"></div>
        <div class="familiar" style="width:${fam}%"></div>
      </div>
      <div class="lm-count">${p.mastered} / ${p.total} mastered</div>
    </div>`;
  }

  const STAGE_NAMES = ["Still learning", "Familiar", "Mastered"];
  const TYPE_NAMES = { mc: "Multiple choice", tf: "True or false", written: "Written" };

  function typeset() {
    if (window.MathJax && MathJax.typesetPromise) {
      MathJax.typesetPromise([app()]).catch(() => {});
    }
  }

  // ------------------------------------------------------------------ views

  function renderQuestion(s) {
    const q = s.question;
    const label = `<div class="lm-label"><span>${esc(q.promptLabel)}</span>
      <span class="lm-badge">${TYPE_NAMES[q.qtype]}</span></div>`;
    let body = "";
    if (q.qtype === "mc") {
      body = `<div class="lm-sub">Choose the matching ${esc(q.answerLabel)}</div>
        <div class="lm-choices">${q.choices
          .map((c, i) => `<button class="lm-choice" data-i="${i}"><span class="lm-key">${i + 1}</span><span>${c}</span></button>`)
          .join("")}</div>
        <div class="lm-row"><span></span><button class="lm-link" data-act="dontknow">Don't know?</button></div>`;
    } else if (q.qtype === "tf") {
      body = `<div class="lm-sub">Is this the correct ${esc(q.answerLabel)}?</div>
        <div class="lm-statement">${q.statement}</div>
        <div class="lm-choices tf">
          <button class="lm-choice" data-tf="1"><span class="lm-key">1</span><span>True</span></button>
          <button class="lm-choice" data-tf="0"><span class="lm-key">2</span><span>False</span></button>
        </div>
        <div class="lm-row"><span></span><button class="lm-link" data-act="dontknow">Don't know?</button></div>`;
    } else {
      body = `<div class="lm-sub">Type the ${esc(q.answerLabel)}</div>
        <input class="lm-input" id="lm-input" autocomplete="off" spellcheck="false" placeholder="Type your answer">
        <div class="lm-row">
          <button class="lm-link" data-act="dontknow">Don't know?</button>
          <button class="lm-btn" data-act="submit">Answer</button>
        </div>`;
    }
    app().innerHTML = header(s.progress) +
      `<div class="lm-card">${label}<div class="lm-prompt">${q.prompt}</div>${body}<div id="lm-fb"></div></div>
       <div class="lm-hint">${hintFor(q.qtype)}</div>`;
    const input = document.getElementById("lm-input");
    if (input) setTimeout(() => input.focus(), 0);
    typeset();
  }

  function hintFor(t) {
    if (t === "mc") return "Press 1–4 to choose · 0 for “Don't know”";
    if (t === "tf") return "Press 1 / T for True, 2 / F for False · 0 for “Don't know”";
    return "Press Enter to answer";
  }

  function renderFeedback(s) {
    const r = s.result;
    const card = app().querySelector(".lm-card");
    app().querySelector(".lm-header").outerHTML = header(s.progress);

    // Lock the inputs and mark the choices.
    card.querySelectorAll(".lm-choice").forEach((b) => (b.disabled = true));
    const input = document.getElementById("lm-input");
    if (input) input.disabled = true;
    card.querySelectorAll(".lm-row").forEach((el) => el.remove());

    if (r.qtype === "mc") {
      card.querySelectorAll(".lm-choice").forEach((b) => {
        const i = Number(b.dataset.i);
        if (i === r.correctIndex) b.classList.add("correct");
        else if (i === s.chosen) b.classList.add("wrong");
        else b.classList.add("dim");
      });
    } else if (r.qtype === "tf") {
      card.querySelectorAll(".lm-choice").forEach((b) => {
        const val = b.dataset.tf === "1";
        if (val === r.statementTrue) b.classList.add("correct");
        else if (s.chosen === val) b.classList.add("wrong");
        else b.classList.add("dim");
      });
    }

    let html = "";
    if (r.correct) {
      const msg = r.mastered ? "Mastered! 🎉" : r.typo ? "Correct (minor typo)" : pick(["Nice work!", "Correct!", "You got it!", "Great job!"]);
      html = `<div class="lm-feedback good">${msg}`;
      if (r.typo || r.qtype === "tf" && !r.statementTrue) {
        html += `<div class="lm-answer-box"><span class="cap">Correct answer</span>${r.answer}</div>`;
      }
      html += `</div>`;
    } else {
      html = `<div class="lm-feedback bad">${r.response === "" && s.dontKnow ? "No worries — study this one" : "Not quite — you'll see this again"}`;
      if (r.qtype === "written" && r.response) {
        html += `<div class="lm-answer-box yours"><span class="cap">Your answer</span>${esc(r.response)}</div>`;
      }
      if (r.qtype !== "mc") {
        html += `<div class="lm-answer-box"><span class="cap">Correct answer</span>${r.answer}</div>`;
      }
      html += `</div><div class="lm-row">`;
      html += r.overridable ? `<button class="lm-link" data-act="override">Override: I was correct</button>` : `<span></span>`;
      html += `<button class="lm-btn" data-act="next">Continue</button></div>`;
    }
    document.getElementById("lm-fb").innerHTML = html;
    app().querySelector(".lm-hint").textContent = r.correct ? "" : "Press Enter or Space to continue";
    typeset();

    if (r.correct && !r.typo && !(r.qtype === "tf" && !r.statementTrue)) {
      advanceTimer = setTimeout(() => send("next"), s.autoAdvance || 900);
    } else if (r.correct) {
      // Give time to read the shown answer, but allow skipping with a key.
      document.getElementById("lm-fb").insertAdjacentHTML("beforeend",
        `<div class="lm-row"><span></span><button class="lm-btn" data-act="next">Continue</button></div>`);
      app().querySelector(".lm-hint").textContent = "Press Enter or Space to continue";
    }
  }

  function pick(arr) { return arr[Math.floor(Math.random() * arr.length)]; }

  function itemList(items) {
    return `<ul class="lm-list">${items
      .map((it) => `<li><div>${it.front}</div><div>${it.back}</div>
        <span class="lm-pill s${it.stage}">${STAGE_NAMES[it.stage]}${it.misses ? ` · missed ${it.misses}×` : ""}</span></li>`)
      .join("")}</ul>`;
  }

  function renderRound(s) {
    const p = s.progress;
    app().innerHTML = header(p) + `<div class="lm-card">
      <div class="lm-title">Round ${p.round} complete</div>
      <div class="lm-subtitle">Keep going — ${p.total - p.mastered} left to master.</div>
      <div class="lm-stats">
        <div class="lm-stat"><b>${p.mastered}</b><span>Mastered</span></div>
        <div class="lm-stat"><b>${p.familiar}</b><span>Familiar</span></div>
        <div class="lm-stat"><b>${p.total - p.mastered - p.familiar}</b><span>Still learning / not studied</span></div>
      </div>
      <div class="lm-sub">Terms studied this round</div>
      ${itemList(s.items)}
      <div class="lm-actions"><button class="lm-btn" data-act="next">Continue to round ${p.round + 1}</button></div>
    </div><div class="lm-hint">Press Enter to continue</div>`;
    typeset();
  }

  function renderFinished(s) {
    const p = s.progress;
    const acc = p.answered ? Math.round((100 * p.correct) / p.answered) : 100;
    app().innerHTML = header(p) + `<div class="lm-card">
      <div class="lm-title">You've mastered all ${p.total} terms! 🎉</div>
      <div class="lm-subtitle">${p.round} round${p.round === 1 ? "" : "s"} · ${p.answered} questions answered</div>
      <div class="lm-stats">
        <div class="lm-stat"><b>${acc}%</b><span>Accuracy</span></div>
        <div class="lm-stat"><b>${p.correct}</b><span>Correct answers</span></div>
        <div class="lm-stat"><b>${s.missed.length}</b><span>Terms missed at least once</span></div>
      </div>
      ${s.missed.length ? `<div class="lm-sub">Most missed</div>${itemList(s.missed)}` : `<div class="lm-empty">Flawless — no misses.</div>`}
      ${s.taggedNote ? `<div class="lm-empty">${esc(s.taggedNote)}</div>` : ""}
      <div class="lm-actions">
        ${s.missed.length ? `<button class="lm-btn" data-act="restartMissed">Study missed terms again</button>` : ""}
        <button class="lm-btn secondary" data-act="restart">Start over</button>
        <button class="lm-btn secondary" data-act="close">Close</button>
      </div>
    </div>`;
    typeset();
  }

  // ------------------------------------------------------------------ input

  function answer(value, extra) {
    if (locked || !state || state.view !== "question") return;
    locked = true;
    // Remember what was chosen so the feedback view can highlight it.
    state.pendingChoice = value;
    state.pendingDontKnow = !!(extra && extra.dontKnow);
    send("answer", Object.assign({ value: value }, extra || {}));
  }

  function submitWritten() {
    const input = document.getElementById("lm-input");
    if (!input) return;
    const v = input.value;
    if (!v.trim()) { input.focus(); return; }
    answer(v);
  }

  function next() {
    if (advanceTimer) { clearTimeout(advanceTimer); advanceTimer = null; }
    send("next");
  }

  document.addEventListener("click", (e) => {
    const btn = e.target.closest("button");
    if (!btn || btn.disabled) return;
    if (btn.dataset.i !== undefined) return answer(Number(btn.dataset.i));
    if (btn.dataset.tf !== undefined) return answer(btn.dataset.tf === "1");
    const act = btn.dataset.act;
    if (act === "submit") submitWritten();
    else if (act === "dontknow") answer(null, { dontKnow: true });
    else if (act === "next") next();
    else if (act === "override") send("override");
    else if (act === "restart") send("restart", { missed: false });
    else if (act === "restartMissed") send("restart", { missed: true });
    else if (act === "close") send("close");
  });

  document.addEventListener("keydown", (e) => {
    if (!state || e.metaKey || e.ctrlKey || e.altKey) return;
    const typing = e.target && e.target.tagName === "INPUT" && !e.target.disabled;
    if (state.view === "question") {
      const q = state.question;
      if (typing) {
        if (e.key === "Enter") { e.preventDefault(); submitWritten(); }
        return;
      }
      if (e.key === "0") return answer(null, { dontKnow: true });
      if (q.qtype === "mc") {
        const n = Number(e.key);
        if (n >= 1 && n <= q.choices.length) answer(n - 1);
      } else if (q.qtype === "tf") {
        const k = e.key.toLowerCase();
        if (k === "1" || k === "t") answer(true);
        if (k === "2" || k === "f") answer(false);
      }
    } else if (state.view === "feedback" || state.view === "round") {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        next();
      }
    }
  });

  // ------------------------------------------------------------------ entry

  window.LM = {
    render(s) {
      if (advanceTimer) { clearTimeout(advanceTimer); advanceTimer = null; }
      // Carry the learner's choice into the feedback view so we can mark it.
      if (s.view === "feedback" && state && state.view === "question") {
        s.chosen = state.pendingChoice;
        s.dontKnow = state.pendingDontKnow;
      }
      state = s;
      locked = false;
      if (s.view === "question") renderQuestion(s);
      else if (s.view === "feedback") renderFeedback(s);
      else if (s.view === "round") renderRound(s);
      else if (s.view === "finished") renderFinished(s);
      window.scrollTo(0, 0);
    },
  };

  // Anki defines pycmd asynchronously (once its web channel is up), so wait for it.
  (function waitForBridge() {
    if (typeof window.pycmd === "function") send("ready");
    else setTimeout(waitForBridge, 30);
  })();
})();
