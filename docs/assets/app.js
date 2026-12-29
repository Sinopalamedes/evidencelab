(() => {
  "use strict";
  const DATA = window.EVIDENCE_REPORT;
  if (!DATA) return;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (v, n = 2) => Number(v).toFixed(n);
  const facts = DATA.facts;
  const runA = facts[0].runId, runB = facts[1].runId;
  const runName = (id) => id === runA ? "运行 A" : id === runB ? "运行 B" : id;
  const runShort = (id) => id.slice(0, 8) + "…";
  const citeRun = (id) => id === runA ? "A" : "B";
  const citeRunClass = (id) => id === runA ? "run-a" : "run-b";
  const params = new URLSearchParams(location.search);
  const state = { tab: params.get("tab") || "facts", citeFilter: "all", selectedCitation: 0 };
  const tabNames = [...document.querySelectorAll(".tab-btn")].map((b) => b.dataset.tab);

  function setTab(name, focus = false) {
    if (!tabNames.includes(name)) name = "facts";
    state.tab = name;
    document.querySelectorAll(".tab-btn").forEach((b) => {
      const active = b.dataset.tab === name;
      b.classList.toggle("is-active", active);
      b.setAttribute("aria-selected", String(active));
      if (active && focus) b.focus();
    });
    document.querySelectorAll(".tab-panel").forEach((p) => {
      const active = p.id === "panel-" + name;
      p.classList.toggle("is-active", active);
      p.hidden = !active;
    });
  }
  document.querySelectorAll(".tab-btn").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));
  document.querySelector(".tabbar").addEventListener("keydown", (e) => {
    if (!["ArrowLeft", "ArrowRight"].includes(e.key)) return;
    e.preventDefault();
    const cur = tabNames.indexOf(state.tab);
    const nxt = (cur + (e.key === "ArrowRight" ? 1 : -1) + tabNames.length) % tabNames.length;
    setTab(tabNames[nxt], true);
  });

  // --- Facts: runs and deterministic metrics ---
  const brakeGain = DATA.comparison.differences.find((d) => d.field.endsWith("brake_gain"));
  const gains = brakeGain ? [brakeGain.a, brakeGain.b] : ["—", "—"];
  $("runGrid").innerHTML = facts.map((f, i) => {
    const m = f.metrics, bad = f.outcome === "timed_out";
    return `<article class="run-panel ${bad ? "timedout" : "succeeded"}">
      <div class="run-line"><span class="run-label">${i === 0 ? "运行 A" : "运行 B"} · 独立证据包</span><span class="state-badge ${bad ? "timedout" : "succeeded"}">${bad ? "timed out" : "succeeded"}</span></div>
      <p class="run-id">${esc(runShort(f.runId))}<small>${esc(f.runId.slice(8, 20))}…</small></p>
      <p class="run-outcome">生产终态 <code>${esc(f.outcome)}</code> · error_code <code>${esc(f.errorCode)}</code></p>
      <div class="run-foot"><span class="run-outcome">${m.sampleCount} samples · brake_gain ${esc(gains[i])} · ${m.brakePairs} 个制动响应样本</span><button class="cite-link" data-cite-run="${esc(f.runId)}" type="button">查看 ${f.citationCount} 条引用</button></div>
      <p class="run-note">${esc(f.text)}</p>
    </article>`;
  }).join("");

  const rows = [
    ["横向跟踪 RMS", "crossTrackRmsCm", "cm", 3, "A 更低；但 A 是 timed_out，误差低不等于任务成功"],
    ["最大横向偏差", "crossTrackMaxCm", "cm", 3, "A 的峰值更低"],
    ["平均速度", "speedMean", "m/s", 3, "A 平均更慢；工况与配置并不一致"],
    ["速度 RMSE", "speedRmse", "m/s", 3, "A 更高；说明其速度跟随波动更大"],
    ["最大求解耗时", "solveMaxMs", "ms", 2, "均远小于控制周期；单次耗时不是超时证据"],
    ["求解超时次数", "solveDeadlineMisses", "次", 0, "两次运行均为 0 → 不支持“求解器超限”解释"],
    ["平均制动请求", "brakeRequest", "m/s²", 3, "A −0.295 / B −0.258；为命令加速度"],
    ["下一周期平均制动响应", "brakeResponse", "m/s²", 3, "A ≈17.9×请求，B ≈16.5×请求；仅观测线索"],
    ["制动响应样本", "brakePairs", "对", 0, "A 59 对 / B 3 对；分母差异显著"],
    ["下一速度 < 0.05 m/s", "nextSpeedBelow005", "次", 0, "两组记录分别为 59/59、3/3；不能外推为通用结论"],
  ];
  $("metricsBody").innerHTML = rows.map(([label, key, unit, nd, note]) => {
    const a = facts[0].metrics[key], b = facts[1].metrics[key];
    const av = key === "nextSpeedBelow005" ? `${a}/${facts[0].metrics.brakePairs}` : fmt(a, nd);
    const bv = key === "nextSpeedBelow005" ? `${b}/${facts[1].metrics.brakePairs}` : fmt(b, nd);
    const suffix = key === "nextSpeedBelow005" ? "" : ` <span class="unit">${unit}</span>`;
    return `<tr><td>${label}</td><td>${av}${suffix}</td><td>${bv}${suffix}</td><td style="text-align:left;white-space:normal;color:#8397ac">${note}</td></tr>`;
  }).join("");

  // --- Hypotheses ---
  $("hypGrid").innerHTML = DATA.hypotheses.map((h) => `<article class="hyp-card">
    <div class="tag-row"><span class="tag-unverified">UNVERIFIED · 未验证</span><span class="run-label" style="color:#7d8fa5;font-size:10px">${runName(h.runId)} · ${esc(runShort(h.runId))}</span></div>
    <h3 class="hyp-title">制动映射 / 车辆动态失配？</h3>
    <p class="hyp-text">${esc(h.text)}</p>
    <div class="hyp-bottom"><span>${h.citationCount} 条证据引用 · 等待人工复核与对照实验</span><button class="cite-link" data-cite-run="${esc(h.runId)}" type="button">查看引用</button></div>
  </article>`).join("");

  // --- Counterevidence and unknowns ---
  $("counterList").innerHTML = DATA.counterevidence.map((c) => `<article class="counter-card">
    <div class="run-line"><span class="kicker-small">${runName(c.runId)} · COUNTEREVIDENCE</span><button class="cite-link small-cite" data-cite-run="${esc(c.runId)}" type="button">${c.citationCount} 条引用</button></div>
    <p>${esc(c.text)}</p>
  </article>`).join("");
  const unknownHtml = facts.map((f) => `<article class="unknown-card">
    <div class="run-line"><span class="kicker-small">${runName(f.runId)} · 证据缺口</span><span style="color:#75889d;font-family:var(--mono);font-size:9px">${esc(runShort(f.runId))}</span></div>
    <p><code>final_state_or_reference_missing</code> — 终点状态或参考缺失，相关核验仍保留为未知。</p>
  </article>`).join("") + `<article class="unknown-card">
    <div class="run-line"><span class="kicker-small">跨运行 · 因果可比性</span><span style="color:#75889d;font-family:var(--mono);font-size:9px">causal_comparison=${DATA.comparison.causal}</span></div>
    <p>${esc(DATA.comparison.note)}；两条运行存在 10 项差异，不能把条件一致性当作原因证明。</p>
  </article>`;
  $("unknownList").innerHTML = unknownHtml;
  $("diffBody").innerHTML = DATA.comparison.differences.map((d) => `<tr>
    <td>${esc(d.label)}<span class="diff-field">${esc(d.field)}</span></td><td>${esc(d.a)}</td><td>${esc(d.b)}</td>
  </tr>`).join("");

  // --- Next experiment ---
  const ex = DATA.nextExperiments[0];
  const allRuns = DATA.nextExperiments.map((e) => e.runId);
  $("experimentArea").innerHTML = `<article class="experiment-card">
    <div class="experiment-head">
      <div><span class="tag-unverified">待验证假设</span><h3>${esc(ex.hypothesis)}</h3><p>${esc(ex.controls.length)} 个控制条件 · ${esc(ex.collect.length)} 类采集量 · 需独立重复并保留离散程度与失败</p></div>
      <span class="proof-chip" style="color:#ffd999;border-color:rgba(255,205,113,.23)">仅建议 · 不自动执行</span>
    </div>
    <div class="experiment-steps">
      ${step("01", "控制变量", ex.controls.map(esc).join("、"))}
      ${step("02", "采集量", ex.collect.map(esc).join(" · "))}
      ${step("03", "判别规则", esc(ex.decisionRule))}
      ${step("04", "执行边界", esc(ex.execution))}
    </div>
    <div class="experiment-foot"><span>建议分别绑定两条运行，经人工审查后由生产项目既有受保护入口执行；本报告不改参数、不启动仿真。</span><div class="exp-run-chips">${allRuns.map((id) => `<span class="exp-run-chip">${runName(id)} · ${esc(runShort(id))}</span>`).join("")}</div></div>
  </article>`;
  function step(n, title, body) { return `<div class="exp-step"><span class="exp-num">${n}</span><div><h4>${title}</h4><p>${body}</p></div></div>`; }

  // --- Citation explorer ---
  function renderFilters() {
    const items = [["all", "全部 192"], [runA, "运行 A · 180"], [runB, "运行 B · 12"]];
    $("citationFilters").innerHTML = items.map(([key, label]) => `<button type="button" class="filter-btn ${state.citeFilter === key ? "is-active" : ""}" data-filter="${key}">${label}</button>`).join("");
    document.querySelectorAll("#citationFilters .filter-btn").forEach((b) => b.addEventListener("click", () => {
      state.citeFilter = b.dataset.filter;
      const first = visibleCitations()[0];
      if (first) state.selectedCitation = first.id;
      renderFilters(); renderCitationGrid(); renderInspector(state.selectedCitation);
    }));
  }
  function visibleCitations() {
    return DATA.citations.filter((c) => state.citeFilter === "all" || c.runId === state.citeFilter);
  }
  function renderCitationGrid() {
    $("citationGrid").innerHTML = visibleCitations().map((c) => `<button type="button" role="option" aria-selected="${c.id === state.selectedCitation}" class="citation-chip ${citeRunClass(c.runId)} ${c.id === state.selectedCitation ? "is-selected" : ""}" data-citation="${c.id}" title="引用 #${c.id} · ${esc(c.path)}">${c.id}</button>`).join("");
    document.querySelectorAll("#citationGrid .citation-chip").forEach((b) => b.addEventListener("click", () => {
      state.selectedCitation = Number(b.dataset.citation);
      document.querySelectorAll("#citationGrid .citation-chip").forEach((x) => {
        const sel = Number(x.dataset.citation) === state.selectedCitation;
        x.classList.toggle("is-selected", sel);
        x.setAttribute("aria-selected", String(sel));
      });
      renderInspector(state.selectedCitation);
    }));
  }
  function renderInspector(id) {
    const c = DATA.citations[id];
    if (!c) return;
    $("citeTitle").textContent = `引用 #${c.id}`;
    $("citeRun").textContent = `${runName(c.runId)} · ${runShort(c.runId)}`;
    $("citePath").textContent = c.path;
    $("citePointer").textContent = c.pointer;
    $("citeSha").textContent = c.sha256;
    $("citeManifest").textContent = c.manifestSha256;
  }
  function openCitations(runId) {
    state.citeFilter = runId || "all";
    const first = visibleCitations()[0];
    if (first) state.selectedCitation = first.id;
    renderFilters(); renderCitationGrid(); renderInspector(state.selectedCitation);
    setTab("citations");
  }
  renderFilters(); renderCitationGrid(); renderInspector(0);

  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-cite-run]");
    if (btn) openCitations(btn.dataset.citeRun);
  });

  $("taskHash").textContent = DATA.meta.taskId.slice(0, 12) + "…";
  setTab(state.tab);

  window.__EVIDENCE_DEMO__ = {
    state,
    setTab,
    openCitations,
    selectCitation: (id) => { state.selectedCitation = id; renderCitationGrid(); renderInspector(id); },
    data: DATA,
  };
})();
