const icon = (name, size = 18) => `<i data-lucide="${name}" style="width:${size}px;height:${size}px"></i>`;

function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== "") node.textContent = text;
  return node;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function formatTime(value) {
  if (!value) return "未记录";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function getVoterKey() {
  let key = localStorage.getItem("campus-voter-key");
  if (!key) {
    key = window.crypto?.randomUUID
      ? window.crypto.randomUUID()
      : `voter-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    localStorage.setItem("campus-voter-key", key);
  }
  return key;
}

function detectSensitiveClient(text) {
  const hits = [];
  if (/(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)/.test(text)) {
    hits.push("疑似身份证号");
  }
  if (/(?<!\d)1[3-9]\d{9}(?!\d)/.test(text)) {
    hits.push("疑似手机号");
  }
  if (/(?<!\d)\d{16,19}(?!\d)/.test(text)) {
    hits.push("疑似银行卡号");
  }
  if (/(?:密码|口令)\s*[:：是=]\s*\S+/.test(text)) {
    hits.push("疑似密码信息");
  }
  return hits;
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast("已复制到剪贴板");
  } catch {
    toast("复制失败，请手动选中复制", "error");
  }
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  let payload = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) payload = await response.json();
  if (!response.ok) {
    const detail = payload?.detail;
    const message = Array.isArray(detail)
      ? detail.map(item => item.msg).join("；")
      : detail || "请求失败，请稍后重试";
    throw new Error(message);
  }
  return payload;
}

function toast(message, type = "success") {
  let region = document.querySelector("#toast-region");
  if (!region) {
    region = el("div", "toast-region");
    region.id = "toast-region";
    region.setAttribute("role", "status");
    document.body.append(region);
  }
  const item = el("div", `toast ${type}`);
  item.innerHTML = `${icon(type === "error" ? "circle-alert" : "circle-check", 16)}<span></span>`;
  item.querySelector("span").textContent = message;
  region.append(item);
  window.lucide?.createIcons({ root: item });
  window.setTimeout(() => item.remove(), 3600);
}

function renderShell(activeRoute, mode = "student") {
  const header = document.querySelector("#site-header");
  if (!header) return;
  const isAdmin = mode === "admin";
  const nav = isAdmin
    ? [
        { href: "/admin", route: "admin", icon: "clipboard-check", label: "知识与工单管理" },
        { href: "/", route: "student-preview", icon: "external-link", label: "学生端预览", target: "_blank" },
      ]
    : [
        { href: "/", route: "ask", icon: "message-circle-question-mark", label: "智能问答" },
        { href: "/pending", route: "pending", icon: "messages-square", label: "待回答池" },
      ];
  header.innerHTML = `
    <a class="brand" href="${isAdmin ? "/admin" : "/"}" aria-label="${isAdmin ? "宁大校园事务管理后台" : "宁大校园事务问答首页"}">
      <span class="brand-mark ${isAdmin ? "admin-mark" : ""}">${isAdmin ? "管" : "N"}</span>
      <span class="brand-copy"><strong>${isAdmin ? "校园事务管理后台" : "校园事务问答"}</strong><small>${isAdmin ? "宁波大学 · 教师与知识管理端" : "宁波大学 · 学生服务台"}</small></span>
    </a>
    <nav class="primary-nav" aria-label="主导航">
      ${nav.map(item => `
        <a href="${item.href}" ${item.target ? `target="${item.target}" rel="noopener"` : ""} class="nav-link ${item.route === activeRoute ? "active" : ""}" ${item.route === activeRoute ? 'aria-current="page"' : ""}>
          ${icon(item.icon, 16)}<span>${item.label}</span>
          ${item.route === "pending" ? '<span class="nav-count" id="nav-pending-count" hidden></span>' : ""}
          ${item.route === "admin" ? '<span class="nav-count tone-amber" id="nav-review-count" hidden></span>' : ""}
        </a>
      `).join("")}
    </nav>
    <div class="header-meta">
      <span class="connection" id="connection-pill"><i></i><span id="connection-label">连接中</span></span>
      <button class="icon-button mobile-menu" id="mobile-menu" type="button" aria-label="打开导航" aria-expanded="false" title="打开导航">${icon("menu", 19)}</button>
    </div>
  `;
  const menu = header.querySelector("#mobile-menu");
  const navNode = header.querySelector(".primary-nav");
  menu.addEventListener("click", () => {
    const expanded = menu.getAttribute("aria-expanded") === "true";
    menu.setAttribute("aria-expanded", String(!expanded));
    navNode.classList.toggle("open", !expanded);
  });
}

async function loadHealth() {
  const health = await api("/api/health");
  const label = document.querySelector("#connection-label");
  if (label) label.textContent = `${health.knowledge.searchable} 条可检索`;
  const pendingCount = document.querySelector("#nav-pending-count");
  if (pendingCount) {
    if (health.community.open_questions > 0) {
      pendingCount.textContent = health.community.open_questions;
      pendingCount.hidden = false;
    } else {
      pendingCount.hidden = true;
    }
  }
  const reviewCount = document.querySelector("#nav-review-count");
  const reviewPending = (health.community.answers?.["待审核"] || 0) + (health.community.open_handoffs || 0);
  if (reviewCount) {
    if (reviewPending > 0) {
      reviewCount.textContent = reviewPending;
      reviewCount.hidden = false;
    } else {
      reviewCount.hidden = true;
    }
  }
  return health;
}

function featureGroups(features) {
  const entities = (features.entities || []).map(item => `${item.name} · ${item.type}`);
  const intents = (features.intents || []).map(item => item.label);
  const risks = (features.risks || []).map(item => `${item.label} · ${item.level === "high" ? "高" : item.level === "medium" ? "中" : "低"}`);
  return [
    { label: "实体", icon: "building-2", values: entities },
    { label: "意图", icon: "target", values: intents },
    { label: "分类", icon: "layers", values: features.category?.label ? [`${features.category.label} · ${Math.round((features.category.confidence || 0) * 100)}%`] : [] },
    { label: "对象", icon: "users", values: features.audience || [] },
    { label: "时效", icon: "calendar-days", values: features.time_signals || [] },
    { label: "风险", icon: "triangle-alert", values: risks, risk: true },
  ];
}

function featurePanel(features) {
  const panel = el("div", "feature-panel");
  for (const group of featureGroups(features)) {
    const row = el("div", `feature-row ${group.risk ? "risk" : ""}`);
    const label = el("div", "feature-label");
    label.innerHTML = `${icon(group.icon, 14)}<span></span>`;
    label.querySelector("span").textContent = group.label;
    const values = el("div", "feature-values");
    if (!group.values.length) {
      values.append(el("span", "feature-empty", "未识别"));
    } else {
      for (const value of group.values) values.append(el("span", "feature-token", value));
    }
    row.append(label, values);
    panel.append(row);
  }
  return panel;
}

function statusClass(status) {
  if (["已发布", "已通过", "已解决", "已答复"].includes(status)) return "success";
  if (["待审核", "待回答", "退回修订", "待人工"].includes(status)) return "warning";
  if (["人工处理中"].includes(status)) return "info";
  if (["已过期", "不采用", "已撤回"].includes(status)) return "danger";
  return "neutral";
}

function statusBadge(status) {
  return el("span", `status-badge ${statusClass(status)}`, status || "未知");
}

function refreshIcons(root = document) {
  window.lucide?.createIcons({ root });
}

window.CampusUI = {
  api,
  copyText,
  detectSensitiveClient,
  el,
  escapeHtml,
  featurePanel,
  formatTime,
  getVoterKey,
  icon,
  loadHealth,
  refreshIcons,
  renderShell,
  statusBadge,
  toast,
};
