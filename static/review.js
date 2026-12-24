(() => {
const {
  api,
  el,
  featurePanel,
  formatTime,
  icon,
  loadHealth,
  refreshIcons,
  renderShell,
  statusBadge,
  toast,
} = window.CampusUI;

renderShell("admin", "admin");
refreshIcons();

const tabs = document.querySelector(".review-tabs");
const panels = {
  knowledge: document.querySelector("#knowledge-panel"),
  answers: document.querySelector("#answers-panel"),
  handoffs: document.querySelector("#handoffs-panel"),
  history: document.querySelector("#history-panel"),
  audit: document.querySelector("#audit-panel"),
};
const list = document.querySelector("#knowledge-list");
const detail = document.querySelector("#knowledge-detail");
const search = document.querySelector("#knowledge-search");
const statusSelect = document.querySelector("#knowledge-status");
const categorySelect = document.querySelector("#knowledge-category");
const prioritySelect = document.querySelector("#knowledge-priority");
const answerList = document.querySelector("#answer-review-list");
const handoffList = document.querySelector("#handoff-list");
const handoffDetail = document.querySelector("#handoff-detail");
const handoffSearch = document.querySelector("#handoff-search");
const historyList = document.querySelector("#history-list");
const historyStats = document.querySelector("#history-stats");
const historySearch = document.querySelector("#history-search");
const auditList = document.querySelector("#audit-list");
const globalReviewer = document.querySelector("#global-reviewer");
const globalReviewKey = document.querySelector("#global-review-key");
const entryModal = document.querySelector("#entry-modal");
const entryForm = document.querySelector("#entry-form");
const entryModalTitle = document.querySelector("#entry-modal-title");
const entrySubmitLabel = document.querySelector("#entry-submit-label");
const entryKeyWrap = document.querySelector("#entry-key-wrap");
const deleteModal = document.querySelector("#delete-modal");
const deleteForm = document.querySelector("#delete-form");
const deleteModalDesc = document.querySelector("#delete-modal-desc");
const deleteKeyWrap = document.querySelector("#delete-key-wrap");

let overview = null;
let currentEntryId = (location.pathname.startsWith("/admin/") || location.pathname.startsWith("/review/"))
  ? decodeURIComponent(location.pathname.split("/").pop())
  : null;
let currentTicketId = null;
let answerStatus = "待审核";
let handoffStatus = "";
let historyStatus = "";
let auditType = "";

globalReviewer.value = sessionStorage.getItem("campus-reviewer") || "";
globalReviewKey.value = sessionStorage.getItem("campus-review-key") || "";
globalReviewer.addEventListener("input", () => sessionStorage.setItem("campus-reviewer", globalReviewer.value.trim()));
globalReviewKey.addEventListener("input", () => sessionStorage.setItem("campus-review-key", globalReviewKey.value));

function getSavedReviewer() {
  return globalReviewer.value.trim() || sessionStorage.getItem("campus-reviewer") || "";
}
function getSavedReviewKey() {
  return globalReviewKey.value || sessionStorage.getItem("campus-review-key") || "";
}

function selectTab(name) {
  for (const button of tabs.querySelectorAll("button")) {
    const selected = button.dataset.tab === name;
    button.setAttribute("aria-selected", String(selected));
  }
  for (const [key, panel] of Object.entries(panels)) panel.hidden = key !== name;
  if (name === "answers") loadAnswers();
  if (name === "handoffs") loadHandoffs();
  if (name === "history") loadQaHistory();
  if (name === "audit") loadAudit();
}

function distributionClass(status) {
  if (["已发布", "已通过"].includes(status)) return "success";
  if (["待审核", "退回修订"].includes(status)) return "warning";
  if (["已过期", "不采用"].includes(status)) return "danger";
  return "neutral";
}

function renderSummary() {
  const container = document.querySelector("#review-summary");
  container.replaceChildren();
  const knowledge = overview.knowledge;
  const community = overview.community;

  globalReviewKey.hidden = !overview.review_key_required;
  document.querySelector("#pending-total").textContent = knowledge.statuses["待审核"] || 0;
  document.querySelector("#handoff-open-total").textContent = community.open_handoffs || 0;

  const ansBadge = document.querySelector("#tab-answers-badge");
  const pendingAns = community.answers?.["待审核"] || 0;
  ansBadge.textContent = String(pendingAns);
  ansBadge.hidden = pendingAns === 0;

  const handoffBadge = document.querySelector("#tab-handoffs-badge");
  const openHandoffs = community.open_handoffs || 0;
  handoffBadge.textContent = String(openHandoffs);
  handoffBadge.hidden = openHandoffs === 0;

  const historyBadge = document.querySelector("#tab-history-badge");
  const qaTotal = community.qa_total || 0;
  if (historyBadge) {
    historyBadge.textContent = String(qaTotal);
    historyBadge.hidden = qaTotal === 0;
  }

  const metrics = [
    { label: "知识总量", value: knowledge.total, icon: "database" },
    { label: "知识待审", value: knowledge.statuses["待审核"] || 0, icon: "clock", tone: "warning" },
    { label: "高风险条目", value: knowledge.priorities.high, icon: "triangle-alert", tone: "danger" },
    { label: "待处理人工工单", value: openHandoffs, icon: "headset", tone: "info" },
  ];
  for (const metric of metrics) {
    const item = el("div", `metric-item ${metric.tone || ""}`);
    item.innerHTML = `<span class="metric-icon">${icon(metric.icon, 20)}</span><div><strong></strong><span></span></div>`;
    item.querySelector("strong").textContent = metric.value;
    item.querySelector("span:last-child").textContent = metric.label;
    container.append(item);
  }

  const distribution = el("div", "distribution");
  distribution.append(el("h2", "", "知识状态分布"));
  const total = Object.values(knowledge.statuses).reduce((sum, value) => sum + value, 0) || 1;
  for (const [status, count] of Object.entries(knowledge.statuses)) {
    const row = el("div", "distribution-row");
    const label = el("div", "distribution-label");
    label.append(statusBadge(status), el("span", "", `${count} 条`));
    const track = el("div", "distribution-track");
    const bar = el("span", distributionClass(status));
    bar.style.width = `${Math.max(3, (count / total) * 100)}%`;
    track.append(bar);
    row.append(label, track);
    distribution.append(row);
  }
  container.append(distribution);

  const prevStatus = statusSelect.value;
  const prevCat = categorySelect.value;
  statusSelect.replaceChildren(new Option("全部", ""), ...Object.keys(knowledge.statuses).map(status => new Option(status, status)));
  categorySelect.replaceChildren(new Option("全部", ""), ...Object.keys(knowledge.categories).map(category => new Option(category, category)));
  statusSelect.value = prevStatus;
  categorySelect.value = prevCat;
  refreshIcons(container);
}

// ── Knowledge Review ─────────────────────────────────────────

function renderKnowledge(items) {
  list.replaceChildren();
  if (!items.length) {
    const empty = el("div", "list-empty");
    empty.innerHTML = `${icon("list-filter", 24)}<h2>没有符合条件的知识</h2><p>调整筛选条件后再试。</p>`;
    list.append(empty);
    refreshIcons(list);
    detail.replaceChildren();
    return;
  }
  for (const item of items) {
    const button = el("button", "review-item");
    button.type = "button";
    button.dataset.id = item.id;
    button.classList.toggle("active", item.id === currentEntryId);
    const top = el("span", "question-item-top");
    top.append(el("span", "entry-id", item.id), statusBadge(item.status));
    const fb = item.feedback || { helpful: 0, unhelpful: 0 };
    const metrics = el("span", "question-metrics");
    metrics.append(
      el("span", "", item.category || "未分类"),
      el("span", "", `${item.risk_count} 项风险`),
      el("span", `priority-${item.priority}`, item.priority === "high" ? "高风险" : item.priority === "medium" ? "中风险" : "低风险"),
    );
    if (fb.helpful || fb.unhelpful) {
      metrics.append(el("span", "", `赞 ${fb.helpful} / 踩 ${fb.unhelpful}`));
    }
    button.append(top, el("strong", "", item.question), metrics);
    button.addEventListener("click", () => selectEntry(item.id));
    list.append(button);
  }
  refreshIcons(list);
}

function field(label, value) {
  const row = el("div", "detail-field");
  row.append(el("dt", "", label), el("dd", "", value || "未记录"));
  return row;
}

function decisionForm(entryId) {
  const form = el("form", "decision-form");
  form.innerHTML = `
    <h3>审核决定</h3>
    <div class="form-grid">
      <label class="field"><span>审核人</span><input name="reviewer" maxlength="30" required placeholder="填写审核人"></label>
      <label class="field"><span>决定</span><select name="decision" required>
        <option value="publish">发布</option>
        <option value="pending">恢复待审核</option>
        <option value="revise">退回修订</option>
        <option value="reject">不采用</option>
        <option value="expire">标记过期</option>
      </select></label>
      <label class="field full key-field" ${overview.review_key_required ? "" : "hidden"}><span>审核口令</span><input name="review_key" type="password" maxlength="200" autocomplete="current-password" ${overview.review_key_required ? "required" : ""}></label>
      <label class="field full"><span>审核意见</span><textarea name="note" maxlength="1000" placeholder="退回修订或不采用时必填"></textarea></label>
    </div>
    <button class="primary-button" type="submit">${icon("badge-check", 16)}<span>保存审核决定</span></button>
  `;
  form.elements.reviewer.value = getSavedReviewer();
  form.elements.review_key.value = getSavedReviewKey();

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const submit = form.querySelector("button[type=submit]");
    submit.disabled = true;
    const payload = Object.fromEntries(new FormData(form));
    if (payload.reviewer) {
      globalReviewer.value = payload.reviewer.trim();
      sessionStorage.setItem("campus-reviewer", payload.reviewer.trim());
    }
    if (payload.review_key) {
      globalReviewKey.value = payload.review_key;
      sessionStorage.setItem("campus-review-key", payload.review_key);
    }
    try {
      await api(`/api/review/knowledge/${encodeURIComponent(entryId)}/decision`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      toast("审核决定已保存");
      await loadOverview();
      await loadKnowledge();
      await selectEntry(entryId);
      await loadHealth();
    } catch (error) {
      toast(error.message, "error");
      submit.disabled = false;
    }
  });
  return form;
}

async function selectEntry(entryId) {
  currentEntryId = entryId;
  for (const item of list.querySelectorAll(".review-item")) item.classList.toggle("active", item.dataset.id === entryId);
  try {
    const result = await api(`/api/review/knowledge/${encodeURIComponent(entryId)}`);
    const entry = result.entry;
    const fb = result.feedback || { helpful: 0, unhelpful: 0 };
    detail.replaceChildren();
    const header = el("div", "detail-header");
    const meta = el("div", "detail-meta");
    const left = el("div", "answer-heading-left");
    left.append(el("span", "entry-id", entry.问题ID), statusBadge(entry.状态));
    if (entry.自定义条目) left.append(el("span", "score-pill", "后台新建"));
    meta.append(left, el("span", "score-pill", `用户反馈：有帮助 ${fb.helpful} · 无帮助 ${fb.unhelpful}`));
    header.append(meta, el("h2", "", entry.标准问法));

    if (!entry.社区来源) {
      const actionRow = el("div", "detail-actions-row");
      const editBtn = el("button", "secondary-button");
      editBtn.type = "button";
      editBtn.innerHTML = `${icon("pencil", 14)}<span>编辑条目</span>`;
      editBtn.addEventListener("click", () => openEditEntryModal(entry));

      const deleteBtn = el("button", "danger-button");
      deleteBtn.type = "button";
      deleteBtn.innerHTML = `${icon("trash-2", 14)}<span>删除条目</span>`;
      deleteBtn.addEventListener("click", () => openDeleteEntryModal(entry));

      actionRow.append(editBtn, deleteBtn);
      header.append(actionRow);
    }
    detail.append(header, el("h3", "feature-heading", "问题特征"), featurePanel(result.features));

    const content = el("article", "entry-content");
    content.append(el("h3", "", "答案原文"), el("div", "answer-text", entry.答案正文 || "暂无答案"));
    const fields = el("dl", "entry-fields");
    fields.append(
      field("关联词条", entry.关联词条), field("所属分类", entry.所属分类), field("适用范围", entry.适用范围),
      field("主责部门", entry.主责部门), field("协办部门", entry.协办部门), field("来源类型", entry.来源类型),
      field("生效日期", entry.生效日期), field("失效日期", entry.失效日期), field("版本", entry.版本),
      field("更新时间", entry.更新时间), field("审核者", entry.审核者),
    );
    content.append(fields);
    const source = el("div", "source-block");
    source.innerHTML = `${icon("file-text", 15)}<div><strong>引用来源</strong><p></p></div>`;
    source.querySelector("p").textContent = entry.来源 || "未记录";
    content.append(source);
    if (entry["经验提示（非官方，仅供参考）"]) {
      const note = el("div", "review-note");
      note.textContent = `经验提示：${entry["经验提示（非官方，仅供参考）"]}`;
      content.append(note);
    }
    detail.append(content);
    if (result.review) {
      const review = el("div", "last-review");
      review.append(
        el("h3", "", "最近审核记录"),
        el("p", "", `${result.review.reviewer} · ${result.review.status} · ${formatTime(result.review.reviewed_at)}`),
        el("p", "", result.review.note || "无审核意见"),
      );
      detail.append(review);
    }
    if (entry.社区来源) {
      detail.append(el("div", "review-note", "社区知识由社区回答审核产生；如需撤回，请前往“社区回答”页处理。"));
    } else {
      detail.append(decisionForm(entryId));
    }
    refreshIcons(detail);
    if (window.innerWidth <= 980) detail.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    toast(error.message, "error");
  }
}

async function loadKnowledge() {
  const params = new URLSearchParams();
  if (search.value.trim()) params.set("q", search.value.trim());
  if (statusSelect.value) params.set("status", statusSelect.value);
  if (categorySelect.value) params.set("category", categorySelect.value);
  if (prioritySelect.value) params.set("priority", prioritySelect.value);
  const items = await api(`/api/review/knowledge?${params}`);
  renderKnowledge(items);
  if (currentEntryId && items.some(item => item.id === currentEntryId)) await selectEntry(currentEntryId);
  else if (items.length) await selectEntry(items[0].id);
  else currentEntryId = null;
}

// ── Community Answer Review ──────────────────────────────────

function answerDecisionForm(answer) {
  const form = el("form", "decision-form compact");
  form.innerHTML = `
    <div class="form-grid">
      <label class="field"><span>审核人</span><input name="reviewer" maxlength="30" required placeholder="填写审核人"></label>
      <label class="field"><span>决定</span><select name="decision">
        ${answer.status === "待审核" ? '<option value="approve">通过并发布</option><option value="revise">退回修订</option><option value="reject">不采用</option>' : '<option value="withdraw">撤回并移出知识库</option>'}
      </select></label>
      <label class="field full key-field" ${overview.review_key_required ? "" : "hidden"}><span>审核口令</span><input name="review_key" type="password" maxlength="200" autocomplete="current-password" ${overview.review_key_required ? "required" : ""}></label>
      <label class="field full"><span>审核意见</span><input name="note" maxlength="1000" placeholder="退回、不采用或撤回时必填"></label>
    </div>
    <button class="primary-button" type="submit">${icon("badge-check", 16)}<span>保存决定</span></button>
  `;
  form.elements.reviewer.value = getSavedReviewer();
  form.elements.review_key.value = getSavedReviewKey();

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const submit = form.querySelector("button[type=submit]");
    submit.disabled = true;
    const body = Object.fromEntries(new FormData(form));
    if (body.reviewer) {
      globalReviewer.value = body.reviewer.trim();
      sessionStorage.setItem("campus-reviewer", body.reviewer.trim());
    }
    if (body.review_key) {
      globalReviewKey.value = body.review_key;
      sessionStorage.setItem("campus-review-key", body.review_key);
    }
    try {
      const result = await api(`/api/review/answers/${answer.id}/decision`, { method: "POST", body: JSON.stringify(body) });
      toast(result.entry_id ? `已发布为 ${result.entry_id}` : "审核决定已保存");
      await loadOverview();
      await loadAnswers();
      await loadHealth();
    } catch (error) {
      toast(error.message, "error");
      submit.disabled = false;
    }
  });
  return form;
}

async function loadAnswers() {
  const params = new URLSearchParams();
  if (answerStatus) params.set("status", answerStatus);
  const answers = await api(`/api/review/answers?${params}`);
  answerList.replaceChildren();
  if (!answers.length) {
    const empty = el("div", "list-empty");
    empty.innerHTML = `${icon("inbox", 24)}<h2>没有符合条件的社区回答</h2><p>社区提交的回答会出现在这里等待审核。</p>`;
    answerList.append(empty);
    refreshIcons(answerList);
    return;
  }
  for (const answer of answers) {
    const article = el("article", "answer-review-item");
    const head = el("div", "answer-review-head");
    const title = el("div");
    title.append(el("span", "entry-id", answer.id_label), el("h2", "", answer.question));
    head.append(title, statusBadge(answer.status));
    article.append(head, featurePanel(answer.features));
    const content = el("div", "community-answer");
    content.append(el("div", "answer-author", answer.author), el("div", "community-answer-text", answer.content));
    const meta = el("div", "community-answer-meta");
    meta.append(
      el("span", "", `来源类型：${answer.source_type}`),
      el("span", "", answer.source ? `来源：${answer.source}` : "未附来源"),
      el("span", "", formatTime(answer.created_at)),
    );
    content.append(meta);
    article.append(content);
    if (answer.status === "待审核" || answer.status === "已通过") article.append(answerDecisionForm(answer));
    if (answer.review_note) article.append(el("div", "review-note", `审核意见：${answer.review_note}`));
    answerList.append(article);
  }
  refreshIcons(answerList);
}

// ── Human Handoff Workbench ──────────────────────────────────

function renderHandoffList(tickets) {
  handoffList.replaceChildren();
  if (!tickets.length) {
    const empty = el("div", "list-empty");
    empty.innerHTML = `${icon("headset", 24)}<h2>暂无人工协助工单</h2><p>学生在问答页申请人工协助后，工单会出现在这里。</p>`;
    handoffList.append(empty);
    handoffDetail.replaceChildren();
    refreshIcons(handoffList);
    return;
  }
  for (const ticket of tickets) {
    const btn = el("button", "review-item");
    btn.type = "button";
    btn.dataset.id = ticket.id;
    btn.classList.toggle("active", ticket.id === currentTicketId);
    const top = el("span", "question-item-top");
    top.append(el("span", "entry-id", ticket.id_label), statusBadge(ticket.status));
    const metrics = el("span", "question-metrics");
    metrics.append(
      el("span", "", `提问：${ticket.requester}`),
      el("span", "", ticket.assignee ? `处理人：${ticket.assignee}` : "待接单"),
      el("span", "", formatTime(ticket.updated_at)),
    );
    btn.append(top, el("strong", "", ticket.question), metrics);
    btn.addEventListener("click", () => selectTicket(ticket.id));
    handoffList.append(btn);
  }
}

async function selectTicket(ticketId) {
  currentTicketId = ticketId;
  for (const item of handoffList.querySelectorAll(".review-item")) {
    item.classList.toggle("active", Number(item.dataset.id) === ticketId);
  }
  try {
    const ticket = await api(`/api/review/handoffs/${ticketId}`);
    handoffDetail.replaceChildren();
    const header = el("div", "detail-header");
    const meta = el("div", "detail-meta");
    meta.append(el("span", "entry-id", ticket.id_label), statusBadge(ticket.status));
    header.append(
      meta,
      el("h2", "", ticket.question),
      el("p", "", `提问人：${ticket.requester}${ticket.contact ? ` · 联系：${ticket.contact}` : ""}${ticket.related_entry_id ? ` · 关联条目：${ticket.related_entry_id}` : ""} · 创建于 ${formatTime(ticket.created_at)}`),
    );
    handoffDetail.append(header);

    const thread = el("div", "ticket-thread");
    for (const msg of ticket.messages) {
      const bubble = el("div", `ticket-msg role-${msg.role}`);
      const mHead = el("div", "ticket-msg-head");
      mHead.append(el("strong", "", msg.sender), el("span", "", formatTime(msg.created_at)));
      bubble.append(mHead, el("div", "", msg.content));
      if (msg.basis) bubble.append(el("div", "ticket-basis", `依据来源：${msg.basis}`));
      thread.append(bubble);
    }
    handoffDetail.append(el("h3", "feature-heading", "会话与处理记录"), thread);

    if (ticket.status !== "已关闭") {
      const actionForm = el("form", "decision-form");
      actionForm.innerHTML = `
        <h3>工单处理</h3>
        <div class="form-grid">
          <label class="field"><span>咨询人员</span><input name="operator" maxlength="30" required placeholder="填写值班老师/咨询员姓名"></label>
          <label class="field"><span>处理动作</span><select name="action" required>
            ${ticket.status === "待人工" ? '<option value="claim">接单处理（待人工 → 人工处理中）</option>' : ""}
            <option value="reply">正式回复并记录依据（→ 已答复）</option>
            <option value="request_info">要求学生补充信息（保持处理中）</option>
            <option value="close">结束并关闭工单（→ 已关闭）</option>
          </select></label>
          <label class="field full key-field" ${overview.review_key_required ? "" : "hidden"}><span>审核口令</span><input name="review_key" type="password" maxlength="200" ${overview.review_key_required ? "required" : ""}></label>
          <label class="field full"><span>回复内容 / 处理说明</span><textarea name="content" maxlength="4000" placeholder="回复或要求补充信息时必填"></textarea></label>
          <label class="field full"><span>政策依据 / 来源出处（选填）</span><input name="basis" maxlength="1000" placeholder="如：《本科生学籍管理规定》第十二条"></label>
        </div>
        <button class="primary-button" type="submit">${icon("send", 15)}<span>执行处理</span></button>
      `;
      actionForm.elements.operator.value = getSavedReviewer();
      actionForm.elements.review_key.value = getSavedReviewKey();

      actionForm.addEventListener("submit", async event => {
        event.preventDefault();
        const submit = actionForm.querySelector("button[type=submit]");
        submit.disabled = true;
        const body = Object.fromEntries(new FormData(actionForm));
        if (body.operator) {
          globalReviewer.value = body.operator.trim();
          sessionStorage.setItem("campus-reviewer", body.operator.trim());
        }
        if (body.review_key) {
          globalReviewKey.value = body.review_key;
          sessionStorage.setItem("campus-review-key", body.review_key);
        }
        try {
          await api(`/api/review/handoffs/${ticket.id}/action`, {
            method: "POST",
            body: JSON.stringify(body),
          });
          toast("工单状态已更新");
          await loadOverview();
          await loadHandoffs();
          await loadHealth();
        } catch (error) {
          toast(error.message, "error");
          submit.disabled = false;
        }
      });
      handoffDetail.append(actionForm);
    } else {
      handoffDetail.append(el("div", "review-note", "该工单已关闭，处理记录已归档至审计日志。"));
    }
    refreshIcons(handoffDetail);
  } catch (error) {
    toast(error.message, "error");
  }
}

async function loadHandoffs() {
  const params = new URLSearchParams();
  if (handoffStatus) params.set("status", handoffStatus);
  if (handoffSearch.value.trim()) params.set("q", handoffSearch.value.trim());
  const tickets = await api(`/api/review/handoffs?${params}`);
  renderHandoffList(tickets);
  if (currentTicketId && tickets.some(t => t.id === currentTicketId)) await selectTicket(currentTicketId);
  else if (tickets.length) await selectTicket(tickets[0].id);
  else currentTicketId = null;
}

// ── Student Q&A History ──────────────────────────────────────

const HISTORY_STATUS_META = {
  matched: { label: "直接命中", tone: "success" },
  ambiguous: { label: "候选模糊", tone: "warning" },
  not_found: { label: "未命中", tone: "danger" },
};

async function loadQaHistory() {
  const params = new URLSearchParams({ limit: "100" });
  if (historyStatus) params.set("status", historyStatus);
  if (historySearch.value.trim()) params.set("q", historySearch.value.trim());
  const data = await api(`/api/review/qa-history?${params}`);
  const s = data.summary || { total: 0, matched: 0, ambiguous: 0, not_found: 0, sensitive_count: 0, hit_rate: 0 };

  historyStats.replaceChildren(
    el("span", "score-pill", `累计提问 ${s.total} 次`),
    el("span", "score-pill", `直接命中 ${s.matched} 次（${s.hit_rate}%）`),
    el("span", "score-pill", `候选模糊 ${s.ambiguous} 次`),
    el("span", "score-pill", `未命中 ${s.not_found} 次`),
    el("span", "score-pill", `隐私脱敏 ${s.sensitive_count} 次`),
  );

  historyList.replaceChildren();
  if (!data.items.length) {
    const empty = el("div", "list-empty");
    empty.innerHTML = `${icon("messages-square", 24)}<h2>暂无学生问答历史</h2><p>学生在智能问答页发起提问后，记录会实时汇总到这里（个人敏感信息已自动脱敏）。</p>`;
    historyList.append(empty);
    refreshIcons(historyList);
    return;
  }

  for (const item of data.items) {
    const card = el("article", "history-card");
    const head = el("div", "history-card-head");
    const left = el("div", "answer-heading-left");
    const meta = HISTORY_STATUS_META[item.status] || { label: item.status, tone: "neutral" };
    left.append(
      el("span", "entry-id", item.id_label),
      el("span", `status-badge ${meta.tone}`, meta.label),
      el("span", "score-pill", `会话 ${item.session_label}`),
    );
    if (item.category) left.append(el("span", "score-pill", item.category));
    if (item.score) left.append(el("span", "score-pill", `匹配度 ${Math.round(item.score)}%`));
    if (item.has_sensitive) left.append(el("span", "status-badge warning", "已脱敏"));
    head.append(left, el("time", "detail-copy", formatTime(item.created_at)));

    const questionTitle = el("h3", "history-question", item.question);
    card.append(head, questionTitle);

    if (item.matched_entry_id) {
      const refRow = el("div", "history-ref");
      const label = item.status === "matched" ? "命中条目：" : "最接近候选：";
      refRow.append(el("span", "detail-copy", label));
      const jumpBtn = el("button", "ghost-button");
      jumpBtn.type = "button";
      jumpBtn.textContent = `${item.matched_entry_id} · ${item.matched_question}${item.matched_version ? ` (${item.matched_version})` : ""}`;
      jumpBtn.addEventListener("click", () => {
        currentEntryId = item.matched_entry_id;
        selectTab("knowledge");
        selectEntry(item.matched_entry_id);
      });
      refRow.append(jumpBtn);
      card.append(refRow);
    }

    if (item.answer_excerpt) {
      card.append(el("div", "history-excerpt", item.answer_excerpt));
    } else if (item.pool_question_id) {
      card.append(el("div", "detail-copy", `已自动转入待回答池（Q-${String(item.pool_question_id).padStart(4, "0")}）`));
    }

    historyList.append(card);
  }
  refreshIcons(historyList);
}

// ── Audit Log ────────────────────────────────────────────────

const TARGET_LABELS = { knowledge: "知识审核", answer: "社区回答", handoff: "人工协助" };

async function loadAudit() {
  const params = new URLSearchParams({ audit_limit: "50" });
  if (auditType) params.set("audit_type", auditType);
  const data = await api(`/api/review/overview?${params}`);
  auditList.replaceChildren();
  if (!data.audit.length) {
    auditList.append(el("div", "list-empty", "当前筛选下还没有审计记录。"));
    return;
  }
  for (const record of data.audit) {
    const row = el("div", "audit-row");
    const target = el("div", "audit-target");
    target.append(el("span", "entry-id", record.target_id), statusBadge(record.action));
    row.append(
      el("span", "", TARGET_LABELS[record.target_type] || record.target_type),
      target,
      el("span", "", record.actor),
      el("span", "", record.note || "无备注"),
      el("time", "", formatTime(record.created_at)),
    );
    auditList.append(row);
  }
}

async function loadOverview() {
  overview = await api("/api/review/overview");
  renderSummary();
}

// ── Knowledge Entry CRUD Modals ──────────────────────────────

function syncKeyVisibility() {
  const required = Boolean(overview?.review_key_required);
  entryKeyWrap.hidden = !required;
  entryForm.elements.review_key.required = required;
  deleteKeyWrap.hidden = !required;
  deleteForm.elements.review_key.required = required;
}

function openCreateEntryModal() {
  entryForm.reset();
  entryForm.elements.entry_id.value = "";
  entryForm.elements.status.value = "已发布";
  entryForm.elements.scope.value = "全体在校学生";
  entryForm.elements.operator.value = getSavedReviewer();
  entryForm.elements.review_key.value = getSavedReviewKey();
  entryModalTitle.textContent = "新增知识条目";
  entrySubmitLabel.textContent = "创建条目";
  syncKeyVisibility();
  entryModal.hidden = false;
  refreshIcons(entryModal);
  entryForm.elements.question.focus();
}

function openEditEntryModal(entry) {
  entryForm.reset();
  entryForm.elements.entry_id.value = entry.问题ID || "";
  entryForm.elements.question.value = entry.标准问法 || "";
  entryForm.elements.category.value = entry.所属分类 || "教务学业";
  entryForm.elements.status.value = entry.状态 || "待审核";
  entryForm.elements.answer.value = entry.答案正文 || "";
  entryForm.elements.source_type.value = entry.来源类型 || "官网通知";
  entryForm.elements.scope.value = entry.适用范围 || "全体在校学生";
  entryForm.elements.source.value = entry.来源 || "";
  entryForm.elements.owner.value = entry.主责部门 || "";
  entryForm.elements.co_owner.value = entry.协办部门 || "";
  entryForm.elements.terms.value = entry.关联词条 || "";
  entryForm.elements.effective_date.value = entry.生效日期 || "";
  entryForm.elements.expiry_date.value = entry.失效日期 || "";
  entryForm.elements.operator.value = getSavedReviewer();
  entryForm.elements.review_key.value = getSavedReviewKey();
  entryModalTitle.textContent = `编辑知识条目 · ${entry.问题ID}`;
  entrySubmitLabel.textContent = "保存修改";
  syncKeyVisibility();
  entryModal.hidden = false;
  refreshIcons(entryModal);
  entryForm.elements.question.focus();
}

function openDeleteEntryModal(entry) {
  deleteForm.reset();
  deleteForm.elements.entry_id.value = entry.问题ID || "";
  deleteForm.elements.operator.value = getSavedReviewer();
  deleteForm.elements.review_key.value = getSavedReviewKey();
  deleteModalDesc.textContent = `即将删除 ${entry.问题ID}「${entry.标准问法}」。删除后该条目将立即停止参与学生端检索，并记录在审计日志中。`;
  syncKeyVisibility();
  deleteModal.hidden = false;
  refreshIcons(deleteModal);
}

document.querySelector("#open-create-entry").addEventListener("click", openCreateEntryModal);

for (const btn of document.querySelectorAll("[data-close-modal]")) {
  btn.addEventListener("click", () => {
    document.getElementById(btn.dataset.closeModal).hidden = true;
  });
}
for (const backdrop of [entryModal, deleteModal]) {
  backdrop.addEventListener("click", event => {
    if (event.target === backdrop) backdrop.hidden = true;
  });
}

entryForm.addEventListener("submit", async event => {
  event.preventDefault();
  const submit = entryForm.querySelector("button[type=submit]");
  submit.disabled = true;
  const payload = Object.fromEntries(new FormData(entryForm));
  const entryId = payload.entry_id;
  delete payload.entry_id;

  if (payload.operator) {
    globalReviewer.value = payload.operator.trim();
    sessionStorage.setItem("campus-reviewer", payload.operator.trim());
  }
  if (payload.review_key) {
    globalReviewKey.value = payload.review_key;
    sessionStorage.setItem("campus-review-key", payload.review_key);
  }

  try {
    let saved;
    if (entryId) {
      saved = await api(`/api/review/knowledge/${encodeURIComponent(entryId)}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      toast(`条目 ${entryId} 已更新`);
      currentEntryId = entryId;
    } else {
      saved = await api("/api/review/knowledge", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const newId = saved.entry?.问题ID;
      toast(`已新增知识条目 ${newId || ""}`);
      currentEntryId = newId || null;
    }
    entryModal.hidden = true;
    await loadOverview();
    await loadKnowledge();
    await loadHealth();
  } catch (error) {
    toast(error.message, "error");
  } finally {
    submit.disabled = false;
  }
});

deleteForm.addEventListener("submit", async event => {
  event.preventDefault();
  const submit = deleteForm.querySelector("button[type=submit]");
  submit.disabled = true;
  const payload = Object.fromEntries(new FormData(deleteForm));
  const entryId = payload.entry_id;
  delete payload.entry_id;

  if (payload.operator) {
    globalReviewer.value = payload.operator.trim();
    sessionStorage.setItem("campus-reviewer", payload.operator.trim());
  }
  if (payload.review_key) {
    globalReviewKey.value = payload.review_key;
    sessionStorage.setItem("campus-review-key", payload.review_key);
  }

  try {
    await api(`/api/review/knowledge/${encodeURIComponent(entryId)}`, {
      method: "DELETE",
      body: JSON.stringify(payload),
    });
    toast(`已删除条目 ${entryId}`);
    deleteModal.hidden = true;
    currentEntryId = null;
    await loadOverview();
    await loadKnowledge();
    await loadHealth();
  } catch (error) {
    toast(error.message, "error");
  } finally {
    submit.disabled = false;
  }
});

// ── Event Bindings ───────────────────────────────────────────

tabs.addEventListener("click", event => {
  const button = event.target.closest("button[data-tab]");
  if (button) selectTab(button.dataset.tab);
});

document.querySelector("#answer-status").addEventListener("click", event => {
  const button = event.target.closest("button[data-status]");
  if (!button) return;
  answerStatus = button.dataset.status;
  for (const item of button.parentElement.querySelectorAll("button")) item.classList.toggle("active", item === button);
  loadAnswers();
});

document.querySelector("#handoff-status").addEventListener("click", event => {
  const button = event.target.closest("button[data-status]");
  if (!button) return;
  handoffStatus = button.dataset.status;
  currentTicketId = null;
  for (const item of button.parentElement.querySelectorAll("button")) item.classList.toggle("active", item === button);
  loadHandoffs();
});

document.querySelector("#history-status").addEventListener("click", event => {
  const button = event.target.closest("button[data-status]");
  if (!button) return;
  historyStatus = button.dataset.status;
  for (const item of button.parentElement.querySelectorAll("button")) item.classList.toggle("active", item === button);
  loadQaHistory();
});

document.querySelector("#refresh-history").addEventListener("click", loadQaHistory);

let historyTimer;
historySearch.addEventListener("input", () => {
  window.clearTimeout(historyTimer);
  historyTimer = window.setTimeout(loadQaHistory, 250);
});

document.querySelector("#audit-filter").addEventListener("click", event => {
  const button = event.target.closest("button[data-type]");
  if (!button) return;
  auditType = button.dataset.type;
  for (const item of button.parentElement.querySelectorAll("button")) item.classList.toggle("active", item === button);
  loadAudit();
});

let searchTimer;
search.addEventListener("input", () => {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(loadKnowledge, 250);
});
let handoffTimer;
handoffSearch.addEventListener("input", () => {
  window.clearTimeout(handoffTimer);
  handoffTimer = window.setTimeout(loadHandoffs, 250);
});
for (const select of [statusSelect, categorySelect, prioritySelect]) select.addEventListener("change", loadKnowledge);

async function initialize() {
  try {
    await loadHealth();
    await loadOverview();
    await loadKnowledge();
  } catch (error) {
    toast(error.message, "error");
  }
}

initialize();
})();
