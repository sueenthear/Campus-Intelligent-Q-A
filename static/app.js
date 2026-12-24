(() => {
const {
  api,
  copyText,
  detectSensitiveClient,
  el,
  featurePanel,
  formatTime,
  getVoterKey,
  icon,
  loadHealth,
  refreshIcons,
  renderShell,
  statusBadge,
  toast,
} = window.CampusUI;

renderShell("ask");
refreshIcons();

const stage = document.querySelector("#answer-stage");
const form = document.querySelector("#ask-form");
const input = document.querySelector("#question");
const send = document.querySelector("#send");
const charCounter = document.querySelector("#char-counter");
const clearStageBtn = document.querySelector("#clear-stage");
const privacyBanner = document.querySelector("#privacy-banner");
const privacyBannerText = document.querySelector("#privacy-banner-text");
const categoryStrip = document.querySelector("#category-strip");
const browsePanel = document.querySelector("#browse-panel");
const browseTitle = document.querySelector("#browse-title");
const browseGrid = document.querySelector("#browse-grid");
const handoffModal = document.querySelector("#handoff-modal");
const handoffForm = document.querySelector("#handoff-form");
const ticketsModal = document.querySelector("#tickets-modal");
const ticketsBody = document.querySelector("#tickets-body");
const myTicketsCount = document.querySelector("#my-tickets-count");

const TICKETS_STORAGE_KEY = "campus-my-tickets";
const SESSION_STORAGE_KEY = "campus-qa-session-id";
let hasTurns = false;
let activeCategory = "";

function getSessionId(reset = false) {
  let sid = reset ? "" : sessionStorage.getItem(SESSION_STORAGE_KEY);
  if (!sid) {
    sid = window.crypto?.randomUUID
      ? window.crypto.randomUUID().replaceAll("-", "").slice(0, 12)
      : `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
    sessionStorage.setItem(SESSION_STORAGE_KEY, sid);
  }
  return sid;
}

function loadSavedTickets() {
  try {
    return JSON.parse(localStorage.getItem(TICKETS_STORAGE_KEY) || "[]");
  } catch {
    return [];
  }
}

function saveTicketLocally(ticket) {
  const tickets = loadSavedTickets().filter(item => item.id !== ticket.id);
  tickets.unshift({
    id: ticket.id,
    id_label: ticket.id_label,
    access_token: ticket.access_token,
    question: ticket.question,
    created_at: ticket.created_at,
  });
  localStorage.setItem(TICKETS_STORAGE_KEY, JSON.stringify(tickets.slice(0, 20)));
  syncTicketBadge();
}

function syncTicketBadge() {
  const count = loadSavedTickets().length;
  myTicketsCount.textContent = String(count);
  myTicketsCount.hidden = count === 0;
}

function resetStage() {
  hasTurns = false;
  clearStageBtn.hidden = true;
  getSessionId(true);
  stage.replaceChildren();
  const empty = el("div", "stage-empty");
  empty.innerHTML = `
    <div class="stage-icon">${icon("book-open", 24)}</div>
    <h2>答案会出现在这里</h2>
    <p>支持多轮连续提问。每条回答都会附带权威来源、适用范围、时效与审核状态。</p>
  `;
  stage.append(empty);
  refreshIcons(stage);
}

function metaItem(label, value) {
  const item = el("div", "meta-item");
  item.append(el("dt", "", label), el("dd", "", value || "未记录"));
  return item;
}

function openHandoffModal(prefillQuestion = "", relatedEntryId = "") {
  handoffForm.reset();
  handoffForm.elements.requester.value = localStorage.getItem("campus-requester") || "匿名同学";
  handoffForm.elements.question.value = prefillQuestion;
  handoffForm.elements.related_entry_id.value = relatedEntryId;
  handoffModal.hidden = false;
  refreshIcons(handoffModal);
  handoffForm.elements.question.focus();
}

function renderPrivacyNotice(privacy) {
  if (!privacy?.has_sensitive) return null;
  const notice = el("div", "review-notice privacy");
  notice.innerHTML = `${icon("shield-alert", 16)}<span></span>`;
  notice.querySelector("span").textContent = privacy.message;
  return notice;
}

function renderAnswer(turn, result) {
  const answer = result.answer;
  const article = el("article", "answer-card");
  const privacyNotice = renderPrivacyNotice(result.privacy);
  if (privacyNotice) article.append(privacyNotice);

  if (answer.status === "待审核") {
    const notice = el("div", "review-notice");
    notice.innerHTML = `${icon("triangle-alert", 16)}<span></span>`;
    notice.querySelector("span").textContent = "此条内容尚待部门审核，当前仅供试运行参考，正式办理请以校方最新通知为准。";
    article.append(notice);
  }
  if (answer.community_source) {
    const notice = el("div", "review-notice community");
    notice.innerHTML = `${icon("users", 16)}<span></span>`;
    notice.querySelector("span").textContent = "此答案由社区同学提交并经审核员核实发布。";
    article.append(notice);
  }

  const heading = el("div", "answer-heading");
  const left = el("div", "answer-heading-left");
  left.append(statusBadge(answer.status), el("span", "entry-id", answer.id));
  if (answer.score) left.append(el("span", "score-pill", `匹配度 ${Math.round(answer.score)}%`));
  const copyBtn = el("button", "ghost-button");
  copyBtn.type = "button";
  copyBtn.innerHTML = `${icon("copy", 14)}<span>复制答案</span>`;
  copyBtn.addEventListener("click", () => {
    copyText(`${answer.question}\n\n${answer.text}\n\n来源：${answer.source || "校级知识库"}`);
  });
  heading.append(left, copyBtn);
  article.append(heading, el("h2", "answer-title", answer.question), el("div", "answer-text", answer.text));

  const details = el("dl", "answer-meta");
  details.append(
    metaItem("所属分类", answer.category),
    metaItem("适用范围", answer.scope),
    metaItem("主责部门", answer.owner),
    metaItem("生效日期", answer.effective_date),
    metaItem("失效日期", answer.expiry_date),
    metaItem("版本", answer.version),
  );
  article.append(details);

  const source = el("div", "source-block");
  source.innerHTML = `${icon("file-text", 16)}<div><strong>引用来源（${answer.source_type || "知识库"}）</strong><p></p></div>`;
  source.querySelector("p").textContent = answer.source || "校级知识库条目";
  article.append(source);

  const featureTitle = el("button", "feature-toggle");
  featureTitle.type = "button";
  featureTitle.setAttribute("aria-expanded", "false");
  featureTitle.innerHTML = `${icon("sparkles", 15)}<span>查看系统拆解的问题特征</span>${icon("chevron-right", 15)}`;
  const panel = featurePanel(answer.features);
  panel.hidden = true;
  featureTitle.addEventListener("click", () => {
    const expanded = featureTitle.getAttribute("aria-expanded") === "true";
    featureTitle.setAttribute("aria-expanded", String(!expanded));
    panel.hidden = expanded;
  });
  article.append(featureTitle, panel);

  const footer = el("div", "answer-footer");
  const feedbackGroup = el("div", "feedback-group");
  const fb = answer.feedback || { helpful: 0, unhelpful: 0 };
  const upBtn = el("button", "feedback-btn");
  upBtn.type = "button";
  upBtn.innerHTML = `${icon("thumbs-up", 14)}<span>有帮助</span><strong>${fb.helpful}</strong>`;
  const downBtn = el("button", "feedback-btn");
  downBtn.type = "button";
  downBtn.innerHTML = `${icon("thumbs-down", 14)}<span>无帮助</span><strong>${fb.unhelpful}</strong>`;

  const sendFeedback = async helpful => {
    try {
      const updated = await api(`/api/knowledge/${encodeURIComponent(answer.id)}/feedback`, {
        method: "POST",
        body: JSON.stringify({ voter_key: getVoterKey(), helpful }),
      });
      upBtn.querySelector("strong").textContent = updated.helpful;
      downBtn.querySelector("strong").textContent = updated.unhelpful;
      upBtn.classList.toggle("active", helpful);
      downBtn.classList.toggle("active-neg", !helpful);
      toast(helpful ? "感谢反馈！" : "已记录反馈，审核员将重点复核该条目");
    } catch (error) {
      toast(error.message, "error");
    }
  };
  upBtn.addEventListener("click", () => sendFeedback(true));
  downBtn.addEventListener("click", () => sendFeedback(false));
  feedbackGroup.append(upBtn, downBtn);

  const actions = el("div", "answer-actions");
  const handoffBtn = el("button", "ghost-button");
  handoffBtn.type = "button";
  handoffBtn.innerHTML = `${icon("headset", 14)}<span>转人工确认</span>`;
  handoffBtn.addEventListener("click", () => openHandoffModal(answer.question, answer.id));
  actions.append(handoffBtn);

  footer.append(feedbackGroup, actions);
  article.append(footer);
  turn.append(article);
  refreshIcons(article);
}

function poolCallout(pool, originalQuestion) {
  const callout = el("div", "pool-callout");
  const copy = el("div", "pool-copy");
  copy.append(
    el("strong", "", pool.joined_existing ? "已关联到待回答池中的相似问题" : "已自动登记到待回答池"),
    el("p", "", `${pool.id_label} · 已有 ${pool.answer_count || 0} 个社区回答 · ${pool.ask_count} 位同学关注`),
  );
  const actions = el("div", "pool-actions");
  const handoffBtn = el("button", "secondary-button");
  handoffBtn.type = "button";
  handoffBtn.innerHTML = `${icon("headset", 15)}<span>申请人工协助</span>`;
  handoffBtn.addEventListener("click", () => openHandoffModal(originalQuestion));
  const link = el("a", "button-link");
  link.href = `/pending?question=${pool.id}`;
  link.innerHTML = `${icon("messages-square", 15)}<span>去待回答池补充</span>`;
  actions.append(handoffBtn, link);
  callout.append(copy, actions);
  return callout;
}

function renderCandidates(turn, result, originalQuestion) {
  const box = el("section", "candidate-box");
  const privacyNotice = renderPrivacyNotice(result.privacy);
  if (privacyNotice) box.append(privacyNotice);
  box.append(
    el("h2", "result-title", "找到了几个相近的校园事务问题"),
    el("p", "result-copy", "为避免答非所问，请点选最符合你意图的标准问法；若都不匹配，可前往待回答池或申请人工协助。"),
  );
  const list = el("div", "candidate-list");
  for (const candidate of result.candidates) {
    const button = el("button", "candidate-item");
    button.type = "button";
    const copy = el("span", "candidate-copy");
    copy.append(
      el("strong", "", candidate.question),
      el("small", "", `${candidate.category || "未分类"} · 匹配度 ${Math.round(candidate.score)}%`),
    );
    button.append(copy, statusBadge(candidate.status));
    button.addEventListener("click", () => submitQuestion(candidate.question));
    list.append(button);
  }
  box.append(list);
  if (result.pool) box.append(poolCallout(result.pool, originalQuestion));
  turn.append(box);
  refreshIcons(box);
}

function renderNotFound(turn, result, originalQuestion) {
  const box = el("section", "not-found-box");
  const privacyNotice = renderPrivacyNotice(result.privacy);
  if (privacyNotice) box.append(privacyNotice);
  const head = el("div", "not-found-head");
  head.innerHTML = `<div class="stage-icon">${icon("circle-help", 24)}</div>`;
  const copy = el("div");
  copy.append(
    el("h2", "result-title", "知识库中暂时没有可靠依据"),
    el("p", "result-copy", "为保证信息准确，系统不会编造未核实的政策内容。该问题已记录至待回答池，你也可以直接提交人工协助工单。"),
  );
  head.append(copy);
  box.append(head);
  if (result.features) {
    box.append(el("h3", "feature-heading", "系统对该问题的语义拆解"), featurePanel(result.features));
  }
  if (result.pool) box.append(poolCallout(result.pool, originalQuestion));
  turn.append(box);
  refreshIcons(box);
}

async function submitQuestion(question) {
  if (!hasTurns) {
    stage.replaceChildren();
    hasTurns = true;
    clearStageBtn.hidden = false;
  }
  browsePanel.hidden = true;
  activeCategory = "";
  for (const pill of categoryStrip.querySelectorAll(".cat-pill")) pill.classList.remove("active");

  const turn = el("div", "conversation-turn");
  const qRow = el("div", "question-row");
  qRow.append(el("div", "question-bubble", question));
  const loading = el("div", "loading-row");
  loading.innerHTML = `<span class="spinner"></span><span>正在检索校级知识库与词典…</span>`;
  turn.append(qRow, loading);
  stage.append(turn);
  turn.scrollIntoView({ behavior: "smooth", block: "end" });

  send.disabled = true;
  try {
    const result = await api("/api/ask", {
      method: "POST",
      body: JSON.stringify({ question, session_id: getSessionId() }),
    });
    loading.remove();
    if (result.status === "matched") renderAnswer(turn, result);
    else if (result.status === "ambiguous") renderCandidates(turn, result, question);
    else renderNotFound(turn, result, question);
    await loadHealth();
  } catch (error) {
    loading.remove();
    const box = el("div", "error-box");
    box.innerHTML = `${icon("circle-alert", 18)}<span></span>`;
    box.querySelector("span").textContent = error.message;
    turn.append(box);
    refreshIcons(box);
  } finally {
    send.disabled = false;
    input.focus();
    turn.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
}

async function openCategory(category) {
  if (activeCategory === category) {
    activeCategory = "";
    browsePanel.hidden = true;
    for (const pill of categoryStrip.querySelectorAll(".cat-pill")) pill.classList.remove("active");
    return;
  }
  activeCategory = category;
  for (const pill of categoryStrip.querySelectorAll(".cat-pill")) {
    pill.classList.toggle("active", pill.dataset.category === category);
  }
  browseTitle.textContent = `${category} · 可检索问题`;
  browseGrid.replaceChildren(el("span", "detail-copy", "加载中…"));
  browsePanel.hidden = false;
  try {
    const items = await api(`/api/browse?category=${encodeURIComponent(category)}&limit=16`);
    browseGrid.replaceChildren();
    if (!items.length) {
      browseGrid.append(el("span", "detail-copy", "该分类暂无可检索条目"));
      return;
    }
    for (const item of items) {
      const btn = el("button", "browse-item");
      btn.type = "button";
      btn.append(el("span", "", item.question), statusBadge(item.status));
      btn.addEventListener("click", () => submitQuestion(item.question));
      browseGrid.append(btn);
    }
  } catch (error) {
    toast(error.message, "error");
  }
}

async function renderMyTickets() {
  const saved = loadSavedTickets();
  ticketsBody.replaceChildren();
  if (!saved.length) {
    const empty = el("div", "detail-empty");
    empty.innerHTML = `${icon("ticket", 26)}<h2>还没有提交过人工协助工单</h2><p>遇到知识库无法解答或需要核实的问题时，可以点击右上角“人工协助”发起咨询。</p>`;
    ticketsBody.append(empty);
    refreshIcons(ticketsBody);
    return;
  }
  for (const item of saved) {
    const card = el("div", "community-answer");
    card.innerHTML = `<div class="community-answer-head"><span class="entry-id">${item.id_label}</span><span class="detail-copy">读取中…</span></div>`;
    ticketsBody.append(card);
    try {
      const ticket = await api(`/api/handoffs/${item.id}?token=${encodeURIComponent(item.access_token)}`);
      card.replaceChildren();
      const head = el("div", "community-answer-head");
      const left = el("div", "answer-heading-left");
      left.append(el("span", "entry-id", ticket.id_label), statusBadge(ticket.status));
      head.append(left, el("span", "detail-copy", formatTime(ticket.updated_at)));
      card.append(head, el("h3", "feature-heading", ticket.question));

      const thread = el("div", "ticket-thread");
      for (const msg of ticket.messages) {
        const bubble = el("div", `ticket-msg role-${msg.role}`);
        const mHead = el("div", "ticket-msg-head");
        mHead.append(el("strong", "", msg.sender), el("span", "", formatTime(msg.created_at)));
        bubble.append(mHead, el("div", "", msg.content));
        if (msg.basis) {
          bubble.append(el("div", "ticket-basis", `依据来源：${msg.basis}`));
        }
        thread.append(bubble);
      }
      card.append(thread);

      if (ticket.status !== "已关闭") {
        const replyForm = el("form", "decision-form compact");
        replyForm.innerHTML = `
          <div class="form-grid">
            <label class="field full"><span>补充信息</span><input name="content" minlength="2" maxlength="2000" required placeholder="如需补充情况请在此输入"></label>
          </div>
          <div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap">
            <button class="primary-button" type="submit">${icon("send", 14)}<span>发送补充</span></button>
            <button class="secondary-button close-ticket-btn" type="button">${icon("check-circle-2", 14)}<span>问题已解决，关闭工单</span></button>
          </div>
        `;
        replyForm.addEventListener("submit", async event => {
          event.preventDefault();
          const content = replyForm.elements.content.value.trim();
          if (!content) return;
          try {
            await api(`/api/handoffs/${ticket.id}/messages`, {
              method: "POST",
              body: JSON.stringify({
                access_token: item.access_token,
                sender: ticket.requester || "提问同学",
                content,
              }),
            });
            toast("已发送补充信息");
            await renderMyTickets();
          } catch (error) {
            toast(error.message, "error");
          }
        });
        replyForm.querySelector(".close-ticket-btn").addEventListener("click", async () => {
          try {
            await api(`/api/handoffs/${ticket.id}/close`, {
              method: "POST",
              body: JSON.stringify({ access_token: item.access_token, note: "同学主动结束会话" }),
            });
            toast("工单已关闭");
            await renderMyTickets();
          } catch (error) {
            toast(error.message, "error");
          }
        });
        card.append(replyForm);
      }
    } catch {
      card.replaceChildren(el("p", "detail-copy", `${item.id_label}：${item.question}（工单状态暂不可读取）`));
    }
  }
  refreshIcons(ticketsBody);
}

// ── Event Listeners ──────────────────────────────────────────

form.addEventListener("submit", event => {
  event.preventDefault();
  const question = input.value.trim();
  if (question.length < 2) {
    toast("请输入至少 2 个字的问题", "error");
    return;
  }
  input.value = "";
  input.style.height = "auto";
  charCounter.textContent = "0 / 200";
  privacyBanner.hidden = true;
  submitQuestion(question);
});

input.addEventListener("input", () => {
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 136)}px`;
  charCounter.textContent = `${input.value.length} / 200`;
  const sensitive = detectSensitiveClient(input.value);
  if (sensitive.length) {
    privacyBannerText.textContent = `隐私提醒：检测到${sensitive.join("、")}。普通校园问答无需提供密码或完整证件号，建议移除后再发送。`;
    privacyBanner.hidden = false;
  } else {
    privacyBanner.hidden = true;
  }
});

input.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

clearStageBtn.addEventListener("click", resetStage);
document.querySelector("#close-browse").addEventListener("click", () => {
  browsePanel.hidden = true;
  activeCategory = "";
  for (const pill of categoryStrip.querySelectorAll(".cat-pill")) pill.classList.remove("active");
});

document.querySelector("#open-handoff-btn").addEventListener("click", () => openHandoffModal());
document.querySelector("#open-tickets-btn").addEventListener("click", () => {
  ticketsModal.hidden = false;
  renderMyTickets();
});

for (const btn of document.querySelectorAll("[data-close-modal]")) {
  btn.addEventListener("click", () => {
    document.getElementById(btn.dataset.closeModal).hidden = true;
  });
}
for (const backdrop of [handoffModal, ticketsModal]) {
  backdrop.addEventListener("click", event => {
    if (event.target === backdrop) backdrop.hidden = true;
  });
}

handoffForm.addEventListener("submit", async event => {
  event.preventDefault();
  const submit = handoffForm.querySelector("button[type=submit]");
  submit.disabled = true;
  const payload = Object.fromEntries(new FormData(handoffForm));
  try {
    const ticket = await api("/api/handoffs", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    localStorage.setItem("campus-requester", payload.requester || "匿名同学");
    saveTicketLocally(ticket);
    handoffModal.hidden = true;
    toast(`人工协助工单 ${ticket.id_label} 已提交，可在“我的工单”查看进度`);
    await loadHealth();
  } catch (error) {
    toast(error.message, "error");
  } finally {
    submit.disabled = false;
  }
});

async function initialize() {
  syncTicketBadge();
  try {
    const health = await loadHealth();
    const examples = document.querySelector("#examples");
    examples.append(el("span", "example-label", "热门提问："));
    for (const example of health.examples) {
      const button = el("button", "example-button", example);
      button.type = "button";
      button.addEventListener("click", () => submitQuestion(example));
      examples.append(button);
    }
    const categories = health.knowledge?.categories || {};
    for (const [name, count] of Object.entries(categories)) {
      const pill = el("button", "cat-pill");
      pill.type = "button";
      pill.dataset.category = name;
      pill.append(el("span", "", name), el("small", "", String(count)));
      pill.addEventListener("click", () => openCategory(name));
      categoryStrip.append(pill);
    }
    refreshIcons();
  } catch (error) {
    document.querySelector("#connection-label").textContent = "连接失败";
    document.querySelector("#connection-pill")?.classList.add("offline");
    toast(error.message, "error");
  }
}

initialize();
})();
