/** 爬蟲API用戶端；瀏覽器或Node.js 20以上可用，不內建網址或權杖。 */
export function createCrawlerClient(baseUrl, token) {
  const root = baseUrl.replace(/\/+$/, "");
  async function request(path, options = {}) {
    const headers = new Headers(options.headers);
    headers.set("Authorization", `Bearer ${token}`);
    if (options.body !== undefined) headers.set("Content-Type", "application/json");
    const response = await fetch(`${root}${path}`, { ...options, headers });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const error = new Error(data?.error?.message ?? `HTTP ${response.status}`);
      Object.assign(error, { status: response.status, code: data?.error?.code, details: data?.error?.details });
      throw error;
    }
    if (data === null) throw new Error("服務未回傳JSON");
    return data;
  }

  function pause(ms, signal) {
    return new Promise((resolve, reject) => {
      if (signal?.aborted) return reject(signal.reason ?? new DOMException("已停止輪詢", "AbortError"));
      const finish = () => { signal?.removeEventListener("abort", cancel); resolve(); };
      const timer = setTimeout(finish, ms);
      const cancel = () => { clearTimeout(timer); reject(signal.reason ?? new DOMException("已停止輪詢", "AbortError")); };
      signal?.addEventListener("abort", cancel, { once: true });
    });
  }

  return {
    listDocuments(filters = {}, signal) {
      const query = new URLSearchParams(Object.entries(filters).filter(([, value]) => value != null));
      return request(`/api/v1/documents?${query}`, { signal });
    },
    getDocument(id, signal) { return request(`/api/v1/documents/${encodeURIComponent(id)}`, { signal }); },
    createJob(parameters, idempotencyKey, signal) {
      // 呼叫者保存冪等鍵，同一個操作的重送必須重用，勿每次自動產生新鍵。
      return request("/api/v1/crawl-jobs", { method: "POST", signal,
        headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {},
        body: JSON.stringify(parameters) });
    },
    getJob(id, signal) { return request(`/api/v1/crawl-jobs/${encodeURIComponent(id)}`, { signal }); },
    async waitForJob(id, { intervalMs = 2000, timeoutMs = 600000, signal, onUpdate = () => {} } = {}) {
      // 此逾時會中止前端請求，不取消後端的資料蒐集。
      const timeout = AbortSignal.timeout(timeoutMs);
      const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
      const terminal = new Set(["succeeded", "partial", "failed", "interrupted"]);
      while (true) {
        const job = await request(`/api/v1/crawl-jobs/${encodeURIComponent(id)}`, { signal: combined });
        onUpdate(job);
        if (terminal.has(job.status)) return job;
        await pause(intervalMs, combined);
      }
    },
  };
}
