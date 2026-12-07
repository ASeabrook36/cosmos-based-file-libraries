"use strict";

const dataset = JSON.parse(document.getElementById("study-data").textContent);
const el = id => document.getElementById(id);
const format = n => Number(n).toLocaleString("en-US");
const methodName = name => dataset.methods[name] || name;
const modelName = name => name === "gpt-6.2-sol" ? "GPT-6.2-Sol" : "GPT-6-Luna";
let panel, rows, questionIds;

function tag(name, cls, text) {
  const item = document.createElement(name);
  if (cls) item.className = cls;
  if (text !== undefined) item.textContent = text;
  return item;
}

function options(id, items, value) {
  const select = el(id);
  select.replaceChildren();
  for (const [key, label] of items) {
    const option = tag("option", "", label);
    option.value = key;
    select.append(option);
  }
  if (items.some(([k]) => k === String(value))) select.value = value;
}

const notes = {
  "Controlled agent search": "The first search uses the question verbatim. The assistant may then reformulate up to three times. Each decision uses a fresh CLI invocation, included in reported time.",
  "One search": "Each method receives one search for the user’s exact question. The reader answers once from the resulting packet.",
  "Identical evidence": "Both packets contain the same source text, order, authored paths, citations and revisions. The compact form sends shared provenance once. The model answers without a follow-up.",
  "Agent chooses depth": "The opening search uses the user’s question. The agent decides whether to search again, open the authored section or request governing rows. The trial allows four successful calls in a single native MCP session.",
  "Native agent session": "The agent calls the actual local MCP server in a fresh Codex session. Up to four successful calls are available, including follow-ups. The trace also shows rejected attempts. Elapsed time includes cold startup and the model session.",
};

function setPanel(state = {}) {
  panel = dataset.panels.find(p => p.key === el("panel").value) || dataset.panels[0];
  options("model", panel.models.map(m => [m, modelName(m)]), state.model || "gpt-6-luna");
  const methods = panel.methods.map(m => [m, methodName(m)]);
  const defaultRight = ["family_typed", "family", "rows"].find(m => panel.methods.includes(m)) || panel.methods.at(-1);
  options("left", methods, state.left || panel.methods[0]);
  options("right", methods, state.right || defaultRight);
  questionIds = Object.keys(panel.questions);
  options("question", questionIds.map(q => [q, q + " · " + panel.questions[q].text]), state.q);
  const repeats = [...new Set(panel.trials.map(r => r.repeat))].sort();
  options("repeat", repeats.map(i => [String(i), "Run " + i]), state.rep);
  el("receipt").href = "../records/" + panel.record;
  const rubric = panel.continuous
    ? "A citation may span adjoining excerpts when every original line was shown."
    : "Each valid citation must fit within one delivered excerpt.";
  el("denominator").textContent = questionIds.length + " questions, " + repeats.length +
    (repeats.length === 1 ? " attempt" : " attempts") + " per question and method. " + rubric;
  el("method-note").textContent = notes[panel.mode];
  render();
}

function parseReference(ref) {
  const m = /^(.+):L(\d+)(?:[-–]L?(\d+))?$/.exec(ref);
  return m && [m[1], Number(m[2]), Number(m[3] || m[2])];
}

function available(row, ref) {
  const target = parseReference(ref);
  if (!target) return false;
  const spans = row.actions.flatMap(a => a.refs).map(parseReference)
    .filter(x => x && x[0] === target[0]).sort((a, b) => a[1] - b[1]);
  let next = target[1];
  for (const [, first, last] of spans) if (first <= next && last >= next) next = last + 1;
  return next > target[2] && target[2] >= target[1];
}

function showRef(ref, row) {
  const range = parseReference(ref);
  if (!range) return;
  const [name, first, last] = range;
  const doc = dataset.libraries[panel.cohort][name];
  el("source-title").textContent = ref;
  el("source-lines").replaceChildren();
  el("delivery").textContent = available(row, ref)
    ? "Every cited line was supplied to this answer."
    : "This citation extends beyond the text supplied to this answer.";
  if (!doc) {
    el("native-location").textContent = "File absent from this library.";
  } else {
    const lo = Math.max(1, first), hi = Math.min(doc.lines.length, last);
    const locations = doc.locations.slice(lo - 1, hi).filter(Boolean);
    const endpoints = [locations[0], locations.length > 1 ? locations.at(-1) : null].filter(Boolean);
    const native = doc.native ? doc.native + " · " + endpoints.join(" through ") + " · " : "";
    el("native-location").textContent = native + "Source revision " + doc.sha.slice(0, 12);
    for (let i = Math.max(1, lo - 2); i <= Math.min(doc.lines.length, hi + 2); i++) {
      const line = tag("div", "source-line" + (i >= first && i <= last ? " cited-line" : ""));
      line.append(tag("b", "", String(i)), tag("span", "original", doc.lines[i - 1]));
      el("source-lines").append(line);
    }
  }
  el("reader").showModal();
  el("reader").scrollTop = 0;
}

function citation(ref, row, label = ref) {
  const btn = tag("button", "cite" + (available(row, ref) ? "" : " unseen"), label);
  btn.dataset.reference = ref;
  btn.title = ref;
  btn.type = "button";
  btn.onclick = () => showRef(ref, row);
  return btn;
}

function prose(node, text, row) {
  const pattern = /(\*\*[^*\n]+\*\*|[\w.%-]+\.md:L\d+(?:[-–]L?\d+)?(?:\s*[,;]\s*L\d+(?:[-–]L?\d+)?)*)/g;
  for (const part of (text || "").split(pattern)) {
    if (part.startsWith("**") && part.endsWith("**")) {
      const strong = tag("strong");
      prose(strong, part.slice(2, -2), row);
      node.append(strong);
    } else if (/^[\w.%-]+\.md:L\d/.test(part)) {
      const spans = part.split(/(\s*[,;]\s*)/);
      const filename = spans[0].slice(0, spans[0].indexOf(":"));
      node.append(citation(spans[0], row));
      for (let i = 1; i < spans.length; i += 2) {
        node.append(document.createTextNode(spans[i]), citation(filename + ":" + spans[i + 1], row, spans[i + 1]));
      }
    } else {
      node.append(document.createTextNode(part));
    }
  }
}

function renderTrace(row) {
  const trace = tag("details", "trace");
  trace.append(tag("summary", "", "Tool calls and original passages"));
  for (const action of row.actions) {
    const step = tag("div", "step");
    if (action.tool && action.tool !== "search_passages") step.append(tag("strong", "", action.tool));
    step.append(tag("div", "query", action.query));
    if (action.matchCount != null) {
      step.append(tag("p", "subtle", action.matchCount + " matching rows" + (action.complete ? " · complete result" : "")));
    }
    if (action.whole != null) step.append(tag("p", "subtle", action.whole ? "Entire authored section" : "A page of the section"));
    if (action.newLines != null) step.append(tag("p", "subtle", action.newLines + " original lines new to this session"));
    for (const fact of (action.newFacts || [])) {
      step.append(tag("p", "subtle", "This call completed the author’s cited evidence for " + fact));
    }
    for (const h of (action.hints || [])) {
      step.append(tag("p", "subtle", "Offered " + h.hint.tool + " · " + h.immediateNextCallMatch));
    }
    if (action.eligibleCellCitations > 0) step.append(tag("p", "subtle", action.eligibleCellCitations + " citable worksheet cells offered"));
    if (action.indexed) {
      const automatic = tag("details", "values");
      automatic.append(tag("summary", "", "Rows automatically selected on this search"),
        tag("pre", "calculation", JSON.stringify(action.indexed, null, 2)));
      step.append(automatic);
    }
    if (action.cells?.length) {
      const values = tag("details", "values");
      values.append(tag("summary", "", "Selected cells and printed header paths"));
      for (const c of action.cells) {
        const name = c.workbook + " · " + c.cell + " · " + c.row;
        values.append(tag("div", "cell-result", name + " · " + c.headers.join(" › ") + " = " + (c.value ?? "blank")));
      }
      step.append(values);
    }
    if (action.calculation) step.append(tag("pre", "calculation", JSON.stringify(action.calculation, null, 2)));
    action.refs.forEach((r, i) => {
      if (i === 0 && action.base != null) step.append(tag("span", "kind", "Ranked passages"));
      if (i === action.base) step.append(tag("span", "kind", "Added original context"));
      step.append(citation(r, row));
    });
    if (action.newTargetRows?.length) step.append(tag("p", "subtle",
      "New lines listed in the independent answer key: " + action.newTargetRows.join(", ")));
    if (action.error) step.append(tag("span", "kind", action.rejection || "Tool error"));
    trace.append(step);
  }
  return trace;
}

function renderCard(row) {
  const card = tag("article", "card");
  card.dataset.method = row.method;
  const header = tag("div", "card-top");
  header.append(tag("h3", "", methodName(row.method)),
    tag("span", "verdict" + (row.pass ? "" : " miss"), row.pass ? "Fully supported" : "Missed"));
  const answer = tag("div", "answer");
  prose(answer, row.answer || row.failure, row);
  if (row.rawAnswer) {
    const original = tag("details", "raw-answer");
    original.append(tag("summary", "", "Original answer with result identifiers"),
      tag("pre", "calculation", row.rawAnswer));
    if (row.rawSupport != null) {
      original.append(tag("p", "subtle", "Before the selected cell citations were expanded, the raw answer " +
        (row.rawSupport ? "met" : "missed") + " the source-line support check. " +
        row.selectedCitationCount + " cell citation" + (row.selectedCitationCount === 1 ? " was" : "s were") + " selected."));
    }
    answer.append(original);
  }
  card.append(header, answer, tag("div", "numbers", row.actions.length +
    (row.actions.length === 1 ? " tool call" : " tool calls") + " · " + row.seconds.toFixed(1) +
    " s · " + (row.usage.input_tokens == null ? "usage unavailable" : format(row.usage.input_tokens) + " input, " + format(row.usage.output_tokens) + " output tokens")), renderTrace(row));
  const grade = tag("details", "grade");
  grade.append(tag("summary", "", "Why the answer received this score"));
  for (const fact of row.facts) {
    const item = tag("div", "claim");
    const label = fact.correct ? (fact.supported ? "Supported" : "Correct, lacking support") : "Missed";
    item.append(tag("b", "", label + " · "), document.createTextNode(fact.fact));
    if (fact.reason) item.append(tag("small", "", fact.reason));
    grade.append(item);
  }
  if (row.shorthandCheck) {
    const result = ok => ok ? "passed" : "missed";
    grade.append(tag("p", "subtle", "In a separate blind check of the same answer, the original wording " +
      result(row.shorthandCheck[0]) + " and the version spelling out repeated filenames " +
      result(row.shorthandCheck[1]) + "."));
  }
  if (row.missingPhysicalLines) {
    const missing = row.missingPhysicalLines;
    const result = missing.length ? "The answer's citations omitted " + missing.map(n => "L" + n).join(", ") + "."
      : "The answer's citations covered every required original line.";
    grade.append(tag("p", "subtle", "A separate source check required the original header lines and, for a reported value, its data row. " + result));
  }
  if (row.reason) grade.append(tag("p", "subtle", row.reason));
  card.append(grade);
  return card;
}

function pair(q, repeat) {
  const match = method => rows.find(r => r.id === q && r.repeat === repeat && r.method === method);
  return [match(el("left").value), match(el("right").value)];
}

function made(row, tool) {
  return row.actions.some(a => !a.error && a.tool === tool);
}

function shortcuts() {
  const groups = {rescue: [], loss: [], fewer: [], section: [], governing: []};
  const runs = [...new Set(rows.map(r => r.repeat))];
  for (const q of questionIds) for (const n of runs) {
    const [left, right] = pair(q, n);
    if (!left || !right) continue;
    if (!left.pass && right.pass) groups.rescue.push([q, n]);
    if (left.pass && !right.pass) groups.loss.push([q, n]);
    if (left.pass && right.pass && right.actions.length < left.actions.length) groups.fewer.push([q, n]);
    if (made(right, "open_section")) groups.section.push([q, n]);
    if (made(right, "inspect_context")) groups.governing.push([q, n]);
  }
  for (const [key, group] of Object.entries(groups)) {
    const btn = el(key);
    btn.disabled = !group.length;
    if (key === "section" || key === "governing") btn.hidden = !group.length;
    btn.onclick = () => {
      const current = group.findIndex(([q, n]) => q === el("question").value && n === Number(el("repeat").value));
      const [q, n] = group[(current + 1) % group.length];
      el("question").value = q;
      el("repeat").value = n;
      drawAnswer();
    };
  }
}

function drawAnswer() {
  const q = el("question").value, rep = el("repeat").value;
  el("qtext").textContent = panel.questions[q].text;
  el("answers").replaceChildren(...pair(q, Number(rep)).filter(Boolean).map(renderCard));
  const state = {panel: panel.key, model: el("model").value, left: el("left").value, right: el("right").value, q, rep};
  history.replaceState(null, "", "#" + new URLSearchParams(state));
}

function render() {
  const model = el("model").value, left = el("left").value, right = el("right").value;
  rows = panel.trials.filter(r => r.model === model);
  const body = el("scores");
  body.replaceChildren();
  for (const method of panel.methods) {
    const v = panel.scores[model][method], tr = tag("tr");
    const score = tag("td", "score", v.pass + " / " + v.n), track = tag("span", "score-track"), bar = tag("i");
    bar.style.width = (100 * v.pass / v.n) + "%";
    track.append(bar);
    score.append(track);
    tr.append(tag("td", "", methodName(method)), score,
      ...[v.facts + " / " + v.n, v.seconds.toFixed(1), v.calls.toFixed(2), format(v.input), format(v.uncached), format(v.output)].map(x => tag("td", "", x)));
    body.append(tr);
  }
  const direct = panel.pairs[model][left + "|" + right];
  const comparison = direct || panel.pairs[model][right + "|" + left];
  el("comparison").textContent = comparison ? "Across " + comparison.questions + " questions, " + methodName(right) +
    " had more supported attempts on " + (direct ? comparison.favoredRight : comparison.favoredLeft) +
    ", fewer on " + (direct ? comparison.favoredLeft : comparison.favoredRight) + ", and tied on " + comparison.ties + "."
    : "Both sides display the same configuration.";
  const selected = rows.filter(r => r.method === right);
  const sections = selected.filter(r => made(r, "open_section")).length;
  const registers = selected.filter(r => made(r, "inspect_context")).length;
  const neither = selected.filter(r => !made(r, "open_section") && !made(r, "inspect_context")).length;
  el("choices").textContent = panel.mode === "Agent chooses depth" ? "In " + selected.length +
    " sessions with the second method, the agent opened a section in " + sections + ", checked governing records in " +
    registers + " and stayed with searches in " + neither + "." : "";
  shortcuts();
  drawAnswer();
}

function fromLocation() {
  const state = Object.fromEntries(new URLSearchParams(location.hash.slice(1)));
  if (dataset.panels.some(p => p.key === state.panel)) el("panel").value = state.panel;
  setPanel(state);
}

el("close").onclick = () => el("reader").close();
el("reader").onclick = e => { if (e.target === el("reader")) el("reader").close(); };
options("panel", dataset.panels.map(p => [p.key, p.title + " · " + p.mode]));
el("panel").onchange = () => setPanel();
["model", "left", "right"].forEach(id => { el(id).onchange = render; });
["repeat", "question"].forEach(id => { el(id).onchange = drawAnswer; });
const examples = [
  ["Find the right worksheet column", "census", "gpt-6-luna", "plain", "grid_paths", "C03"],
  ["Compare the two Rochesters", "editions", "gpt-6-luna", "passages", "tabular", "E04"],
  ["Distinguish two March reporting periods", "period-answers", "gpt-6-luna", "dated_cells", "precise_dates", "P05"],
  ["Get matching rows in one search", "indexed-live", "gpt-6-luna", "library", "indexed", "gsa-new_F03"],
  ["When agents open sections", "depth", "gpt-6.2-sol", "search", "adaptive", "H02"],
  ["What a policy header changes", "reserve", "gpt-6-luna", "plain", "context", "Z06"],
];
for (const [text, key, model, left, right, q] of examples) {
  if (!dataset.panels.some(p => p.key === key)) continue;
  const link = tag("a", "", text);
  link.href = "#" + new URLSearchParams({panel: key, model, left, right, q, rep: 1});
  el("examples").append(link);
}
if (!location.hash && el("examples").firstElementChild) {
  history.replaceState(null, "", el("examples").firstElementChild.hash);
}
fromLocation();
window.addEventListener("hashchange", fromLocation);
