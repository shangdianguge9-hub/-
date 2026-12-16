(() => {
  "use strict";

  const data = window.RANK_DATA;
  if (!data || !Array.isArray(data.snapshots) || data.snapshots.length === 0) {
    document.body.innerHTML = '<main class="empty-state">没有找到榜单数据，请先运行 build_site.py。</main>';
    return;
  }

  const snapshots = [...data.snapshots].sort((a, b) => a.meta.date.localeCompare(b.meta.date));
  const dates = snapshots.map((snapshot) => snapshot.meta.date);
  const listMeta = data.meta.listOrder || snapshots[0].lists.map((list) => ({ type: list.type, title: list.title }));
  const snapshotMap = new Map(snapshots.map((snapshot) => [snapshot.meta.date, snapshot]));

  const descriptions = {
    popularity: "基于微信小游戏人气与用户活跃表现排序",
    bestseller: "基于微信小游戏商业收入表现排序",
    most_played: "基于微信小游戏游玩热度与流量表现排序",
  };

  const state = {
    listType: listMeta[0]?.type || "popularity",
    date: dates[dates.length - 1],
  };

  const AUTO_REFRESH_INTERVAL_MS = 2 * 60 * 1000;
  const AUTO_REFRESH_STORAGE_KEY = "rankScopeAutoRefreshRevision";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  const listTabs = $("#listTabs");
  const summaryGrid = $("#summaryGrid");
  const podium = $("#podium");
  const rankingRows = $("#rankingRows");
  const datePicker = $("#datePicker");
  const prevDateButton = $("#prevDate");
  const nextDateButton = $("#nextDate");
  const activeListName = $("#activeListName");
  const activeListDescription = $("#activeListDescription");
  const snapshotDate = $("#snapshotDate");
  const snapshotTime = $("#snapshotTime");
  const infoDialog = $("#infoDialog");

  function escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function formatShortDate(value) {
    const [, month, day] = value.split("-");
    return `${month}.${day}`;
  }

  function formatLongDate(value) {
    const date = new Date(`${value}T00:00:00+08:00`);
    return new Intl.DateTimeFormat("zh-CN", {
      month: "long",
      day: "numeric",
      weekday: "short",
      timeZone: "Asia/Shanghai",
    }).format(date);
  }

  function parseTimestamp(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return null;
    return new Intl.DateTimeFormat("zh-CN", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
      timeZone: "Asia/Shanghai",
    }).format(date).replaceAll("/", "-");
  }

  function currentDateInShanghai() {
    const parts = new Intl.DateTimeFormat("en-US", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      timeZone: "Asia/Shanghai",
    }).formatToParts(new Date());
    const values = Object.fromEntries(parts.map((part) => [part.type, part.value]));
    return `${values.year}-${values.month}-${values.day}`;
  }

  function getSnapshot(date = state.date) {
    return snapshotMap.get(date) || snapshots[snapshots.length - 1];
  }

  function getList(snapshot, type = state.listType) {
    return snapshot?.lists?.find((list) => list.type === type) || snapshot?.lists?.[0];
  }

  function getPreviousSnapshot(date) {
    const index = dates.indexOf(date);
    if (index <= 0) return null;
    return snapshotMap.get(dates[index - 1]) || null;
  }

  function itemKey(item) {
    // DOM 抓取的历史数据可能没有 app_id，统一使用名称作为跨快照匹配键。
    return item.name || item.app_id || item.mini_app_id;
  }

  function calculateMovement(item, previousList) {
    if (!previousList) {
      return { type: "baseline", text: "首日", className: "baseline" };
    }

    const previous = previousList.items.find((candidate) => itemKey(candidate) === itemKey(item));
    if (!previous) {
      return { type: "new", text: "新上榜", className: "new" };
    }

    const delta = Number(previous.rank) - Number(item.rank);
    if (delta > 0) return { type: "up", text: `↑${delta}`, className: "up", delta };
    if (delta < 0) return { type: "down", text: `↓${Math.abs(delta)}`, className: "down", delta };
    return { type: "stable", text: "持平", className: "stable" };
  }

  function getStreak(item) {
    const match = String(item.change_text || "").match(/霸榜(\d+)天/);
    return match ? Number(match[1]) : null;
  }

  function movementPill(movement, extraClass = "") {
    return `<span class="change-pill ${movement.className} ${extraClass}">${escapeHtml(movement.text)}</span>`;
  }

  function imageTag(item, className) {
    const fallback = `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" width="120" height="120"><rect width="120" height="120" rx="28" fill="#173033"/><text x="60" y="70" text-anchor="middle" font-size="42" fill="#a4f36b">${escapeHtml(item.name?.[0] || "游")}</text></svg>`
    )}`;
    return `<img class="${className}" src="${escapeHtml(item.icon || fallback)}" alt="${escapeHtml(item.name)}" onerror="this.onerror=null;this.src='${fallback}'" />`;
  }

  function datasetRevision(payloadSnapshots, generatedAt) {
    const ordered = [...(payloadSnapshots || [])]
      .filter((snapshot) => snapshot?.meta?.date)
      .sort((a, b) => a.meta.date.localeCompare(b.meta.date));
    if (ordered.length === 0) return "";
    const latest = ordered[ordered.length - 1];
    return [
      generatedAt || "",
      latest.meta.date || "",
      latest.meta.captured_at || "",
      String(ordered.length),
    ].join("|");
  }

  function readRefreshAttempt() {
    try {
      return window.sessionStorage.getItem(AUTO_REFRESH_STORAGE_KEY) || "";
    } catch {
      return "";
    }
  }

  function writeRefreshAttempt(revision) {
    try {
      window.sessionStorage.setItem(AUTO_REFRESH_STORAGE_KEY, revision);
    } catch {
      // 本地 file:// 或隐私模式下禁用存储时，用 URL 时间戳防循环。
    }
  }

  function clearRefreshAttempt() {
    try {
      window.sessionStorage.removeItem(AUTO_REFRESH_STORAGE_KEY);
    } catch {
      // ignore
    }
  }

  let refreshRequestInFlight = false;
  async function checkForDataUpdate() {
    if (refreshRequestInFlight || document.hidden) return;
    refreshRequestInFlight = true;
    try {
      const endpoint = new URL(`data/rankings.json?_=${Date.now()}`, window.location.href);
      const response = await fetch(endpoint, { cache: "no-store" });
      if (!response.ok) return;
      const remotePayload = await response.json();
      const remoteRevision = datasetRevision(remotePayload.snapshots, remotePayload.generated_at);
      const localRevision = datasetRevision(snapshots, data.meta?.generatedAt);
      if (!remoteRevision || remoteRevision === localRevision) {
        clearRefreshAttempt();
        return;
      }

      if (readRefreshAttempt() === remoteRevision) return;
      const currentUrl = new URL(window.location.href);
      const lastRefreshAt = Number(currentUrl.searchParams.get("v"));
      if (Number.isFinite(lastRefreshAt) && Date.now() - lastRefreshAt < 10 * 60 * 1000) return;

      writeRefreshAttempt(remoteRevision);
      currentUrl.searchParams.set("v", String(Date.now()));
      window.location.replace(currentUrl.toString());
    } catch {
      // 离线打开或网络暂时失败时保持当前页面，不打扰用户。
    } finally {
      refreshRequestInFlight = false;
    }
  }

  function renderStaticMeta() {
    const latest = snapshots[snapshots.length - 1];
    const latestCaptured = parseTimestamp(latest.meta.captured_at) || latest.meta.captured_at || "—";
    const timePart = latestCaptured.split(" ").pop()?.slice(0, 5) || "—";

    const freshnessStatus = $("#freshnessStatus");
    const isStale = latest.meta.date < currentDateInShanghai();
    freshnessStatus.classList.toggle("stale", isStale);
    freshnessStatus.innerHTML = `<i></i>${isStale ? "数据待更新" : "数据已就绪"}`;
    freshnessStatus.title = isStale ? `最新数据日期为 ${latest.meta.date}` : `已更新至 ${latest.meta.date}`;

    $("#latestDate").textContent = latest.meta.date.replaceAll("-", ".");
    $("#dateRange").textContent = `${formatShortDate(dates[0])} — ${formatShortDate(dates[dates.length - 1])}`;
    $("#latestTime").textContent = timePart;
    $("#sourceLink").href = data.meta.sourceUrl;
    $("#footerSource").href = data.meta.sourceUrl;
    $("#dialogSourceText").textContent = `${data.meta.sourceName}（${data.meta.sourceUrl}）。榜单数据通过页面公开展示内容与账号权限范围内的历史日期页面采集。`;

    const chips = $$(".hero-chips b");
    if (chips.length >= 3) {
      chips[0].textContent = String(dates.length);
      chips[1].textContent = String(listMeta.length);
      chips[2].textContent = "10";
    }
  }

  function renderTabs() {
    listTabs.innerHTML = listMeta.map((list) => {
      const active = list.type === state.listType;
      const snapshot = getSnapshot();
      const group = getList(snapshot, list.type);
      const top = group?.items?.[0];
      return `
        <button class="list-tab ${active ? "active" : ""}" data-type="${escapeHtml(list.type)}" role="tab" aria-selected="${active}">
          <span class="tab-dot"></span>
          <span>${escapeHtml(list.title)}</span>
          <small>TOP ${group?.items?.length || 10}</small>
          ${top ? `<span class="sr-only">${escapeHtml(top.name)}</span>` : ""}
        </button>`;
    }).join("");
  }

  function renderSummary() {
    const snapshot = getSnapshot();
    const previous = getPreviousSnapshot(state.date);

    summaryGrid.innerHTML = listMeta.map((meta) => {
      const group = getList(snapshot, meta.type);
      const top = group?.items?.[0];
      if (!top) return "";
      const previousList = previous ? getList(previous, meta.type) : null;
      const movement = calculateMovement(top, previousList);
      const active = meta.type === state.listType;
      return `
        <article class="summary-card ${active ? "active" : ""}" data-type="${escapeHtml(meta.type)}" tabindex="0" role="button" aria-label="查看${escapeHtml(meta.title)}">
          <span class="summary-rank">NO.1</span>
          <div class="summary-main">
            <span>${escapeHtml(meta.title)} · 当日冠军</span>
            <strong>${escapeHtml(top.name)}</strong>
            <small>${escapeHtml(top.category || "未分类")} · ${movement.text}</small>
          </div>
          ${imageTag(top, "summary-icon")}
        </article>`;
    }).join("");

    $$(".summary-card", summaryGrid).forEach((card) => {
      const choose = () => {
        state.listType = card.dataset.type;
        render();
      };
      card.addEventListener("click", choose);
      card.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          choose();
        }
      });
    });
  }

  function renderPodium(snapshot, previous) {
    const group = getList(snapshot);
    const previousList = previous ? getList(previous) : null;
    const topThree = (group?.items || []).slice(0, 3);

    podium.innerHTML = topThree.map((item) => {
      const movement = calculateMovement(item, previousList);
      const streak = getStreak(item);
      const tags = [item.category, item.subcategory].filter(Boolean);
      return `
        <article class="podium-card rank-${item.rank}" data-rank="${item.rank}">
          <div class="podium-topline">
            <span class="rank-medal">NO.${item.rank}</span>
            ${streak ? `<span class="streak-badge">霸榜 ${streak} 天</span>` : ""}
          </div>
          <div class="podium-game">
            ${imageTag(item, "podium-icon")}
            <div class="podium-title">
              <h3 title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</h3>
              <p title="${escapeHtml(item.publisher || "")}">${escapeHtml(item.publisher || "发行商未公开")}</p>
            </div>
          </div>
          <div class="podium-bottom">
            <div class="tag-row">
              ${tags.map((tag) => `<span class="tag">${escapeHtml(tag)}</span>`).join("")}
            </div>
            ${movementPill(movement)}
          </div>
        </article>`;
    }).join("");
  }

  function renderRows(snapshot, previous) {
    const group = getList(snapshot);
    const previousList = previous ? getList(previous) : null;
    const items = (group?.items || []).slice(3);

    if (items.length === 0) {
      rankingRows.innerHTML = '<div class="empty-state">当前榜单没有更多数据。</div>';
      return;
    }

    rankingRows.innerHTML = items.map((item) => {
      const movement = calculateMovement(item, previousList);
      const streak = getStreak(item);
      const categoryText = [item.category, item.subcategory].filter(Boolean).join(" · ") || "未分类";
      return `
        <article class="ranking-row">
          <span class="rank-number"><small>NO.</small>${item.rank}</span>
          <div class="game-cell">
            ${imageTag(item, "")}
            <div class="game-copy">
              <strong title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</strong>
              <span>${item.genre_rank ? `${escapeHtml(item.genre_name || "分类")}第 ${item.genre_rank} 名` : escapeHtml(item.category || "小游戏")}</span>
            </div>
          </div>
          <span class="category-cell">${escapeHtml(categoryText)}</span>
          <span class="publisher-cell" title="${escapeHtml(item.publisher || "")}">${escapeHtml(item.publisher || "—")}</span>
          <div class="metric-cell">
            ${streak ? `<span class="streak-mini">霸榜${streak}天</span>` : ""}
            ${movementPill(movement)}
          </div>
        </article>`;
    }).join("");
  }

  function render() {
    const snapshot = getSnapshot();
    const previous = getPreviousSnapshot(state.date);
    const group = getList(snapshot);
    const capturedAt = snapshot.meta.captured_at ? parseTimestamp(snapshot.meta.captured_at) : "—";
    const capturedTime = capturedAt.includes(" ") ? capturedAt.split(" ").pop() : capturedAt;

    renderTabs();
    renderSummary();
    renderPodium(snapshot, previous);
    renderRows(snapshot, previous);

    activeListName.textContent = group?.title || "榜单";
    activeListDescription.textContent = descriptions[state.listType] || "微信小游戏当日榜单";
    snapshotDate.textContent = `${snapshot.meta.date} · ${formatLongDate(snapshot.meta.date)}`;
    snapshotTime.textContent = capturedTime;
    datePicker.value = state.date;

    const index = dates.indexOf(state.date);
    prevDateButton.disabled = index <= 0;
    nextDateButton.disabled = index < 0 || index >= dates.length - 1;
  }

  listTabs.addEventListener("click", (event) => {
    const button = event.target.closest(".list-tab");
    if (!button) return;
    state.listType = button.dataset.type;
    render();
  });

  datePicker.min = dates[0];
  datePicker.max = dates[dates.length - 1];
  datePicker.value = state.date;

  datePicker.addEventListener("change", () => {
    if (snapshotMap.has(datePicker.value)) {
      state.date = datePicker.value;
      render();
    } else {
      datePicker.value = state.date;
    }
  });

  prevDateButton.addEventListener("click", () => {
    const index = dates.indexOf(state.date);
    if (index > 0) {
      state.date = dates[index - 1];
      render();
    }
  });

  nextDateButton.addEventListener("click", () => {
    const index = dates.indexOf(state.date);
    if (index >= 0 && index < dates.length - 1) {
      state.date = dates[index + 1];
      render();
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.target.matches("input, textarea, select")) return;
    if (event.key === "ArrowLeft") prevDateButton.click();
    if (event.key === "ArrowRight") nextDateButton.click();
  });

  $("#openInfo").addEventListener("click", () => {
    if (typeof infoDialog.showModal === "function") infoDialog.showModal();
    else infoDialog.setAttribute("open", "");
  });

  $("#closeInfo").addEventListener("click", () => infoDialog.close());
  infoDialog.addEventListener("click", (event) => {
    if (event.target === infoDialog) infoDialog.close();
  });

  renderStaticMeta();
  render();

  window.setTimeout(() => void checkForDataUpdate(), 5000);
  window.setInterval(() => void checkForDataUpdate(), AUTO_REFRESH_INTERVAL_MS);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) void checkForDataUpdate();
  });
})();
