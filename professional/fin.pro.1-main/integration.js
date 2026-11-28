(() => {
  "use strict";

  const form = document.getElementById("research-api-filter-form");
  if (!form) return;

  const tokenInput = document.getElementById("research-api-token");
  const caseInput = document.getElementById("research-api-case-number");
  const statusInput = document.getElementById("research-api-status");
  const codeInput = document.getElementById("research-api-r-code");
  const message = document.getElementById("research-api-message");
  const summary = document.getElementById("research-api-summary");
  const tableBody = document.getElementById("research-api-results-body");
  const previousButton = document.getElementById("research-api-previous");
  const nextButton = document.getElementById("research-api-next");
  const pageLabel = document.getElementById("research-api-page-label");
  const downloadButton = document.getElementById("research-api-download");
  const pageSize = 20;

  let currentPage = 1;
  let lastSnapshotId = "";
  let lastFilters = new URLSearchParams();
  let lastPageData = null;

  const setMessage = (text, kind = "info") => {
    message.textContent = text;
    message.className = kind === "error"
      ? "text-sm font-semibold text-rose-700"
      : "text-sm font-medium text-slate-600";
  };

  const authHeaders = () => ({ Authorization: `Bearer ${tokenInput.value.trim()}` });

  async function readJson(response) {
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(body.error?.message || `API 回應 HTTP ${response.status}`);
      error.status = response.status;
      error.code = body.error?.code || "";
      throw error;
    }
    return body;
  }

  function makeFilters() {
    const filters = new URLSearchParams();
    const caseNumber = caseInput.value.trim();
    const status = statusInput.value;
    const code = codeInput.value;
    if (caseNumber) filters.set("case_number", caseNumber);
    if (status) filters.set("status", status);
    if (code) filters.set("r_code", code);
    filters.set("sort_by", "decision_date");
    filters.set("sort_order", "desc");
    return filters;
  }

  function setSummary(page, stats) {
    const values = [
      ["符合篩選", page.total],
      ["已分類", stats.classified],
      ["待確認", stats.needs_review],
      ["明列疑義碼", stats.explicit_uncertain_documents],
    ];
    summary.replaceChildren();
    for (const [label, value] of values) {
      const card = document.createElement("div");
      card.className = "rounded-xl border border-slate-200 bg-white p-4 shadow-sm";
      const heading = document.createElement("div");
      heading.className = "text-xs font-semibold text-slate-500";
      heading.textContent = label;
      const number = document.createElement("div");
      number.className = "mt-1 text-2xl font-black text-gov-800";
      number.textContent = Number(value || 0).toLocaleString("zh-TW");
      card.append(heading, number);
      summary.append(card);
    }
  }

  function makeCell(text) {
    const cell = document.createElement("td");
    cell.className = "px-3 py-3 align-top text-sm text-slate-700";
    cell.textContent = text || "—";
    return cell;
  }

  function renderRows(items) {
    tableBody.replaceChildren();
    if (!items.length) {
      const row = document.createElement("tr");
      const cell = makeCell("沒有符合條件的 API 分類結果。");
      cell.colSpan = 6;
      row.append(cell);
      tableBody.append(row);
      return;
    }

    for (const item of items) {
      const row = document.createElement("tr");
      row.className = "border-t border-slate-100";
      const caseNumbers = item.case_numbers?.join("、") || item.original_case_no || "—";
      const codeText = [
        ...(item.r_codes || []),
        ...(item.uncertain_codes || []).map((code) => `${code}（待確認）`),
      ].join("、");
      row.append(
        makeCell(caseNumbers),
        makeCell(item.decision_date),
        makeCell(item.dispute_category),
        makeCell(codeText),
        makeCell(item.status === "classified" ? "機器分類完成" : "待人工確認"),
        makeCell(item.document_id),
      );
      tableBody.append(row);
    }
  }

  async function runSearch(pageNumber = 1) {
    if (!tokenInput.value.trim()) {
      setMessage("請貼上本機啟動視窗顯示的 API 權杖；權杖只保留在此頁記憶體中。", "error");
      tokenInput.focus();
      return;
    }

    currentPage = pageNumber;
    lastFilters = makeFilters();
    const query = new URLSearchParams(lastFilters);
    query.set("page", String(pageNumber));
    query.set("page_size", String(pageSize));
    previousButton.disabled = true;
    nextButton.disabled = true;
    downloadButton.disabled = true;
    setMessage("正在讀取固定查詢快照…");

    try {
      const page = await readJson(await fetch(`/api/v1/rcode/results?${query}`, {
        headers: authHeaders(),
        cache: "no-store",
      }));
      lastSnapshotId = page.snapshot_id;

      const summaryQuery = new URLSearchParams(lastFilters);
      summaryQuery.set("snapshot_id", page.snapshot_id);
      const stats = await readJson(await fetch(`/api/v1/rcode/summary?${summaryQuery}`, {
        headers: authHeaders(),
        cache: "no-store",
      }));

      lastPageData = page;
      renderRows(page.items || []);
      setSummary(page, stats);
      pageLabel.textContent = `${page.page} / ${Math.max(1, Math.ceil(page.total / pageSize))} 頁`;
      previousButton.disabled = page.page <= 1;
      nextButton.disabled = page.page * pageSize >= page.total;
      downloadButton.disabled = false;
      const warningCount = (page.warnings || []).reduce((sum, warning) => sum + (warning.affected_count || 0), 0);
      setMessage(`資料已載入：${page.total.toLocaleString("zh-TW")} 個 PDF 版本；同一快照統計完成。${warningCount ? `另有 ${warningCount} 項來源資料提醒。` : ""}`);
    } catch (error) {
      renderRows([]);
      summary.replaceChildren();
      pageLabel.textContent = "— / — 頁";
      if (error.status === 401) {
        setMessage("API 權杖無效或已失效。請重新啟動服務後，貼上本次啟動時顯示的權杖。", "error");
      } else if (error.status === 409 || error.code === "snapshot_expired") {
        setMessage("查詢快照已過期，請重新查詢以取得最新資料。", "error");
      } else {
        setMessage(error.message || "無法連線至研究 API。", "error");
      }
    }
  }

  async function downloadCsv() {
    if (!lastSnapshotId || !lastPageData) return;
    const query = new URLSearchParams(lastFilters);
    query.set("snapshot_id", lastSnapshotId);
    downloadButton.disabled = true;
    try {
      const response = await fetch(`/api/v1/rcode/exports/main.csv?${query}`, {
        headers: authHeaders(),
        cache: "no-store",
      });
      if (!response.ok) await readJson(response);
      if (response.headers.get("X-Snapshot-Id") !== lastSnapshotId) {
        throw new Error("下載回應的資料快照與目前列表不一致，請重新查詢。");
      }
      const blobUrl = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = blobUrl;
      link.download = "R01-R09_分類結果.csv";
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
      setMessage("已下載與目前列表相同篩選及快照的主表 CSV。");
    } catch (error) {
      setMessage(error.message || "CSV 下載失敗。", "error");
    } finally {
      downloadButton.disabled = false;
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    runSearch(1);
  });
  previousButton.addEventListener("click", () => runSearch(Math.max(1, currentPage - 1)));
  nextButton.addEventListener("click", () => runSearch(currentPage + 1));
  downloadButton.addEventListener("click", downloadCsv);
})();
