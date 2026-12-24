(() => {
const {
  api,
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

renderShell("pending");
refreshIcons();

const list = document.querySelector("#question-list");
const detail = document.querySelector("#question-detail");
const search = document.querySelector("#question-search");
const filter = document.querySelector("#status-filter");
let currentStatus = "";
let currentQuestionId = Number(new URLSearchParams(location.search).get("question")) || null;

function emptyDetail() {
  detail.replaceChildren();
  const box = el("div", "detail-empty");
  box.innerHTML = `${icon("messages-square", 26)}<h2>选择一个问题</h2><p>查看系统拆解的问题特征、已有回答，或补充你的答案。</p>`;
  detail.append(box);
  refreshIcons(detail);
}

function renderList(questions) {
  list.replaceChildren();
  if (!questions.length) {
    const empty = el("div", "list-empty");
    empty.innerHTML = `${icon("inbox", 24)}<h2>当前没有待回答问题</h2><p>在智能问答里提出知识库无法回答的问题，它会自动出现在这里。</p>`;
    list.append(empty);
    refreshIcons(list);
    emptyDetail();
    return;
  }
  for (const question of questions) {
    const button = el("button", "question-item");
    button.type = "button";
    button.dataset.id = question.id;
    button.classList.toggle("active", question.id === currentQuestionId);
    const top = el("span", "question-item-top");
    top.append(el("span", "entry-id", question.id_label), statusBadge(question.status));
    const category = question.features?.category?.label || "待分类";
    const metrics = el("span", "question-metrics");
    metrics.append(
      el("span", "", category),
      el("span", "", `${question.ask_count} 人关注`),
      el("span", "", `${question.answer_count || 0} 个回答`),
      el("span", "", formatTime(question.updated_at)),
    );
    button.append(top, el("strong", "", question.question), metrics);
    button.addEventListener("click", () => selectQuestion(question.id));
    list.append(button);
  }
}

function answerCard(answer) {
  const article = el("article", "community-answer");
  const head = el("div", "community-answer-head");
  const author = el("span", "answer-author", answer.author);
  head.append(author, statusBadge(answer.status));
  article.append(head, el("div", "community-answer-text", answer.content));

  const meta = el("div", "community-answer-meta");
  meta.append(
    el("span", "", `来源类型：${answer.source_type}`),
    el("span", "", answer.source ? `来源：${answer.source}` : "未附来源"),
    el("span", "", formatTime(answer.created_at)),
  );
  article.append(meta);

  if (answer.review_note) {
    const note = el("div", "review-note");
    note.textContent = `审核意见：${answer.review_note}`;
    article.append(note);
  }

  const actions = el("div", "community-answer-actions");
  const vote = el("button", "vote-button");
  vote.type = "button";
  vote.innerHTML = `${icon("thumbs-up", 14)}<span>有帮助</span><strong></strong>`;
  vote.querySelector("strong").textContent = answer.helpful_count;
  vote.addEventListener("click", async () => {
    try {
      const result = await api(`/api/answers/${answer.id}/helpful`, {
        method: "POST",
        body: JSON.stringify({ voter_key: getVoterKey() }),
      });
      vote.querySelector("strong").textContent = result.helpful_count;
      toast("已记录你的反馈");
    } catch (error) {
      toast(error.message, "error");
    }
  });
  actions.append(vote);
  article.append(actions);
  return article;
}

function answerForm(question) {
  const form = el("form", "answer-form");
  form.innerHTML = `
    <div class="form-heading">
      <div><h3>补充回答</h3><p>只写你确认的事实信息，官方政策类请注明出处链接或通知标题。</p></div>
      ${icon("message-circle-question-mark", 20)}
    </div>
    <div class="form-grid">
      <label class="field"><span>署名</span><input name="author" maxlength="30" required placeholder="如：2024级某同学"></label>
      <label class="field"><span>来源类型</span><select name="source_type" required>
        <option value="学生经验">学生经验</option>
        <option value="官网通知">官网通知</option>
        <option value="官网FAQ">官网FAQ</option>
        <option value="内网通知">内网通知</option>
        <option value="实机截图">实机截图</option>
        <option value="其他">其他</option>
      </select></label>
      <label class="field full"><span>回答正文</span><textarea name="content" minlength="10" maxlength="4000" required placeholder="请写明办理入口、步骤、适用对象和时间等已确认信息"></textarea></label>
      <label class="field full"><span>来源依据</span><input name="source" maxlength="1000" placeholder="官方类答案必填：网页链接、通知名称或截图说明"></label>
      <label class="field full"><span>主责部门（选填）</span><input name="owner" maxlength="80" placeholder="如：教务处 / 后勤管理处"></label>
    </div>
    <button class="primary-button" type="submit">${icon("send", 15)}<span>提交回答</span></button>
  `;
  const savedAuthor = localStorage.getItem("campus-answer-author");
  if (savedAuthor) form.elements.author.value = savedAuthor;

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const submit = form.querySelector("button[type=submit]");
    submit.disabled = true;
    const payload = Object.fromEntries(new FormData(form));
    try {
      await api(`/api/questions/${question.id}/answers`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (payload.author) localStorage.setItem("campus-answer-author", payload.author.trim());
      toast("回答已提交，等待审核员核实");
      await refreshStats();
      await loadQuestions();
    } catch (error) {
      toast(error.message, "error");
      submit.disabled = false;
    }
  });
  const sourceType = form.elements.source_type;
  const source = form.elements.source;
  const syncSourceRequirement = () => {
    source.required = sourceType.value !== "学生经验";
    source.placeholder = source.required
      ? "必填：网页链接、通知名称或截图说明"
      : "选填：可补充你的经历依据";
  };
  sourceType.addEventListener("change", syncSourceRequirement);
  syncSourceRequirement();
  return form;
}

async function selectQuestion(questionId) {
  currentQuestionId = questionId;
  for (const item of list.querySelectorAll(".question-item")) {
    item.classList.toggle("active", Number(item.dataset.id) === questionId);
  }
  try {
    const question = await api(`/api/questions/${questionId}`);
    detail.replaceChildren();
    const header = el("div", "detail-header");
    const meta = el("div", "detail-meta");
    meta.append(el("span", "entry-id", question.id_label), statusBadge(question.status));
    header.append(
      meta,
      el("h2", "", question.question),
      el("p", "", `${question.ask_count} 人关注 · 首次提问于 ${formatTime(question.created_at)}`),
    );
    detail.append(header);

    detail.append(el("h3", "feature-heading", "问题特征"), featurePanel(question.features));
    detail.append(el("h3", "feature-heading", `已有回答（${question.answers.length}）`));
    if (!question.answers.length) {
      detail.append(el("p", "detail-copy", "还没有回答，欢迎成为第一个补充信息的人。"));
    } else {
      for (const answer of question.answers) detail.append(answerCard(answer));
    }
    detail.append(answerForm(question));
    refreshIcons(detail);
    if (window.innerWidth <= 900) detail.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    toast(error.message, "error");
  }
}

async function loadQuestions() {
  const params = new URLSearchParams();
  if (currentStatus) params.set("status", currentStatus);
  if (search.value.trim()) params.set("q", search.value.trim());
  const questions = await api(`/api/questions?${params}`);
  renderList(questions);
  if (!currentQuestionId && questions.length) currentQuestionId = questions[0].id;
  if (currentQuestionId && questions.some(item => item.id === currentQuestionId)) {
    await selectQuestion(currentQuestionId);
  } else {
    emptyDetail();
  }
}

async function refreshStats() {
  const health = await loadHealth();
  document.querySelector("#open-count").textContent = health.community.open_questions;
  document.querySelector("#resolved-count").textContent = health.community.questions?.["已解决"] || 0;
}

filter.addEventListener("click", event => {
  const button = event.target.closest("button[data-status]");
  if (!button) return;
  currentStatus = button.dataset.status;
  currentQuestionId = null;
  for (const item of filter.querySelectorAll("button")) item.classList.toggle("active", item === button);
  loadQuestions();
});

let searchTimer;
search.addEventListener("input", () => {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => {
    currentQuestionId = null;
    loadQuestions();
  }, 250);
});

async function initialize() {
  try {
    await refreshStats();
    await loadQuestions();
    if (new URLSearchParams(location.search).get("from") === "ask") {
      toast("这个问题暂时没有可靠答案，欢迎一起补充");
    }
  } catch (error) {
    toast(error.message, "error");
  }
}

initialize();
})();
