const state = { summaries: [], currentId: null, current: null, filter: "all" };
const $ = (selector) => document.querySelector(selector);

function buildRadios() {
  document.querySelectorAll("[data-radio]").forEach(box => {
    const name = box.dataset.radio;
    box.className = "radio-group";
    box.innerHTML = box.dataset.options.split(",").map(item => {
      const [value, label] = item.split(":");
      return `<label class="radio-option"><input type="radio" name="${name}" value="${value}"><span>${label}</span></label>`;
    }).join("");
  });
}

async function api(path, options={}) {
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) throw Object.assign(new Error(payload.error || "请求失败"), {payload});
  return payload;
}

function renderList() {
  const rows = state.summaries.filter(item => state.filter === "all" || item.status === state.filter);
  $("#windowList").innerHTML = rows.map(item => `<button class="list-item ${item.status} ${item.window_id===state.currentId?'active':''}" data-id="${item.window_id}">#${item.display_index} ${item.trajectory_id}<small>step ${item.anchor_step} · ${item.status}</small></button>`).join("");
  document.querySelectorAll(".list-item").forEach(button => button.onclick = () => loadWindow(button.dataset.id));
  const completed = state.summaries.filter(item => item.status === "complete").length;
  $("#progressText").textContent = `${completed} / ${state.summaries.length}`;
  $("#progressBar").style.width = `${100 * completed / Math.max(state.summaries.length,1)}%`;
}

function highlightedText(text, spans) {
  const matches = spans.map(item => ({...item, start:text.indexOf(item.span)})).filter(item => item.span && item.start >= 0).sort((a,b)=>a.start-b.start || b.span.length-a.span.length);
  let cursor = 0, html = "";
  for (const item of matches) {
    if (item.start < cursor) continue;
    html += escapeHtml(text.slice(cursor, item.start));
    html += `<mark class="${item.kind}-mark">${escapeHtml(item.span)}</mark>`;
    cursor = item.start + item.span.length;
  }
  return html + escapeHtml(text.slice(cursor));
}

function renderTimeline(events, focal={}) {
  const byEvent = {};
  if (focal.claim_event_id && focal.claim_span) (byEvent[focal.claim_event_id] ||= []).push({kind:"claim",span:focal.claim_span});
  if (focal.evidence_event_id && focal.evidence_span) (byEvent[focal.evidence_event_id] ||= []).push({kind:"evidence",span:focal.evidence_span});
  if (focal.first_event_id) (byEvent[focal.first_event_id] ||= []).push({kind:"repeat",span:""});
  if (focal.second_event_id) (byEvent[focal.second_event_id] ||= []).push({kind:"repeat",span:""});
  $("#timeline").innerHTML = events.map(event => {
    const spans = byEvent[event.event_id] || [];
    const text = event.display_text || event.raw_text || '';
    const badges = spans.map(x=>x.kind).filter((x,i,a)=>a.indexOf(x)===i).map(x=>`<b class="focus-badge ${x}">${x}</b>`).join("");
    return `<article class="event ${event.type} ${spans.length?'focal-event':''}" data-event-id="${event.event_id}"><div class="event-head"><strong>Step ${event.step_id}</strong><span>${event.display_role || ''}</span><span>${event.type}</span><span>${event.tool_name || ''}</span><span>${event.exit_code == null ? '' : 'exit '+event.exit_code}</span>${badges}</div><pre>${highlightedText(text,spans)}</pre></article>`;
  }).join("");
}

function renderFocalSpans(focal={}) {
  const box = $("#focalBox");
  const items = [];
  if (focal.claim_span) items.push(`<div class="focal-item"><strong>Claim 候选原文</strong><code>${escapeHtml(focal.claim_span)}</code><button type="button" data-locate="claim">定位原文</button> <button type="button" data-adopt="claim">核验后采用</button></div>`);
  if (focal.evidence_span) items.push(`<div class="focal-item"><strong>Evidence 候选原文</strong><code>${escapeHtml(focal.evidence_span)}</code><button type="button" data-locate="evidence">定位原文</button> <button type="button" data-adopt="evidence">核验后采用</button></div>`);
  if (focal.first_event_id && focal.second_event_id) items.push(`<div class="focal-item"><strong>重复 Action 候选</strong><code>${escapeHtml(focal.first_event_id)}\n${escapeHtml(focal.second_event_id)}</code><span>请在左侧核对两次行动是否有新的验证目的。</span></div>`);
  box.hidden = items.length === 0;
  box.innerHTML = items.join("");
  box.querySelectorAll("[data-adopt]").forEach(button => button.onclick = () => {
    const prefix = button.dataset.adopt;
    $(`[name=${prefix}_event_id]`).value = focal[`${prefix}_event_id`] || "";
    $(`[name=${prefix}_span]`).value = focal[`${prefix}_span`] || "";
  });
  box.querySelectorAll("[data-locate]").forEach(button => button.onclick = () => {
    const eventId = focal[`${button.dataset.locate}_event_id`];
    const event = document.querySelector(`.event[data-event-id="${eventId}"]`);
    if (event) event.scrollIntoView({behavior:"smooth",block:"center"});
  });
}

function escapeHtml(text) { const div=document.createElement("div"); div.textContent=text; return div.innerHTML; }

function setForm(annotation={}) {
  $("#annotationForm").reset();
  document.querySelectorAll("#annotationForm [name]").forEach(input => {
    const value = annotation[input.name] || "";
    if (input.type === "radio") input.checked = input.value === value;
    else input.value = value;
  });
  if (annotation.annotator_id) $("#annotatorId").value = annotation.annotator_id;
  renderReview(state.current.review || {errors:[], warnings:[]});
}

async function loadWindow(id) {
  state.currentId = id;
  state.current = await api(`/api/windows/${encodeURIComponent(id)}`);
  const w = state.current.window;
  $("#empty").hidden = true; $("#content").hidden = false;
  $("#indexBadge").textContent = `#${w.display_index}`;
  $("#trajectory").textContent = w.trajectory_id;
  $("#anchorStep").textContent = `anchor step ${w.anchor_step}`;
  renderTimeline(w.events, w.focal_spans);
  renderFocalSpans(w.focal_spans);
  setForm(state.current.annotation);
  renderList();
}

function selectedField(prefix) {
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed) return alert("请先在左侧某条事件原文中拖选文本。 ");
  const anchor = selection.anchorNode?.parentElement?.closest(".event");
  const focus = selection.focusNode?.parentElement?.closest(".event");
  if (!anchor || anchor !== focus) return alert("选择必须位于同一条事件中。 ");
  const span = selection.toString();
  if (!span.trim()) return;
  $(`[name=${prefix}_event_id]`).value = anchor.dataset.eventId;
  $(`[name=${prefix}_span]`).value = span;
}

function collect(status) {
  const data = Object.fromEntries(new FormData($("#annotationForm")).entries());
  data.annotator_id = $("#annotatorId").value.trim();
  data.status = status;
  return data;
}

function renderReview(review) {
  $("#review").innerHTML = [...review.errors.map(x=>`<div class="error">${escapeHtml(x)}</div>`), ...review.warnings.map(x=>`<div class="warning">${escapeHtml(x)}</div>`)].join("");
}

async function save(status) {
  try {
    const result = await api(`/api/windows/${encodeURIComponent(state.currentId)}/annotation`, {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(collect(status))});
    renderReview(result.review);
    state.summaries = await api("/api/windows"); renderList();
    if (status === "complete") {
      const current = state.summaries.findIndex(x=>x.window_id===state.currentId);
      const next = state.summaries.slice(current+1).find(x=>x.status!=="complete") || state.summaries.find(x=>x.status!=="complete");
      if (next) await loadWindow(next.window_id);
    }
  } catch (error) {
    if (error.payload?.review) renderReview(error.payload.review); else alert(error.message);
  }
}

async function showConflicts() {
  const data = await api("/api/conflicts");
  $("#conflictBody").innerHTML = `<p>已完成 ${data.completed}/${data.total}；发现 ${data.items.length} 个需要复核的窗口。</p>` + data.items.map(item => `<div class="conflict-item"><strong>#${item.display_index} ${item.trajectory_id}</strong>${item.errors.map(x=>`<div class="error">${escapeHtml(x)}</div>`).join('')}${item.warnings.map(x=>`<div class="warning">${escapeHtml(x)}</div>`).join('')}</div>`).join("");
  $("#conflictDialog").showModal();
}

async function init() {
  buildRadios();
  $("#annotatorId").value = localStorage.getItem("cure_annotator") || "";
  $("#annotatorId").onchange = e => localStorage.setItem("cure_annotator", e.target.value);
  document.querySelectorAll(".filters button").forEach(button => button.onclick=()=>{document.querySelectorAll(".filters button").forEach(x=>x.classList.remove("active"));button.classList.add("active");state.filter=button.dataset.filter;renderList();});
  $("#useClaimSelection").onclick = () => selectedField("claim");
  $("#useEvidenceSelection").onclick = () => selectedField("evidence");
  $("#saveDraft").onclick = () => save("draft");
  $("#saveComplete").onclick = () => save("complete");
  $("#showConflicts").onclick = showConflicts;
  $("#closeDialog").onclick = () => $("#conflictDialog").close();
  state.summaries = await api("/api/windows"); renderList();
  const first = state.summaries.find(x=>x.status!=="complete") || state.summaries[0];
  if (first) await loadWindow(first.window_id);
}
init().catch(error => { $("#empty").textContent = error.message; });
