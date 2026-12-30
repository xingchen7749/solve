"use strict";
const $ = selector => document.querySelector(selector);
const scan = $("#scan");
if (scan && $("#qr").showModal) {
  scan.hidden = false;
  scan.onclick = () => $("#qr").showModal();
  $("#qr button").onclick = () => $("#qr").close();
}
const choices = document.querySelectorAll(".choices button");
for (const button of choices) {
  button.onclick = () => {
    for (const item of choices) item.setAttribute("aria-pressed", String(item === button));
    $("#screen").src = "/media/" + button.dataset.src + ".png";
    $("#screen").alt = button.dataset.alt;
  };
}

const api = "https://api.github.com/repos/xingchen7749/solve/releases";
const releasesPage = "https://github.com/xingchen7749/solve/releases";

function androidRelease(item) {
  const tag = /^android-v(\d{1,6}\.\d{1,6}\.\d{1,6})-([1-9]\d{0,9})$/.exec(item.tag_name);
  if (!tag || item.draft !== false || item.prerelease !== false || Number(tag[2]) > 2100000000) return null;
  const name = "Solve-" + tag[1] + "-" + tag[2] + ".apk";
  const files = item.assets.filter(a => a.name === name && a.state === "uploaded");
  const apk = files[0];
  if (files.length !== 1 || !Number.isSafeInteger(apk.size) || apk.size <= 0 || apk.size > 134217728 ||
      !/^sha256:[a-f0-9]{64}$/.test(apk.digest) || !Number.isFinite(Date.parse(item.published_at))) return null;
  return {
    version: tag[1], code: Number(tag[2]), size: apk.size, sha256: apk.digest.slice(7),
    date: new Date(Date.parse(item.published_at) + 8 * 3600000).toISOString().slice(0, 10),
    notes: (item.body || "").trim().slice(0, 1500),
    url: releasesPage + "/download/" + tag[0] + "/" + name
  };
}

async function releases() {
  const history = $("#history");
  const status = $("#status");
  const connection = $("#github");
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12000);
  async function request(path) {
    const response = await fetch(api + path, {
      credentials: "omit", redirect: "error", signal: controller.signal
    });
    if (response.status === 429 || (response.status === 403 && response.headers.get("x-ratelimit-remaining") === "0")) {
      throw new Error("limited");
    }
    if (!response.ok) throw new Error("http " + response.status);
    return response.json();
  }
  try {
    if (history) {
      const versions = [];
      for (let page = 1; ; page++) {
        const items = await request("?per_page=100&page=" + page);
        if (!Array.isArray(items)) throw new Error();
        versions.push(...items.map(androidRelease).filter(Boolean));
        if (items.length < 100) break;
      }
      if (!versions.length) throw new Error();
      for (const item of versions.sort((a, b) => b.code - a.code)) {
        const entry = document.createElement("article");
        const title = document.createElement("h2");
        const date = document.createElement("time");
        const notes = document.createElement("p");
        title.textContent = "v" + item.version;
        date.textContent = item.date;
        notes.textContent = item.notes || "优化使用体验。";
        entry.append(title, date, notes);
        history.append(entry);
      }
      status.hidden = true;
    } else {
      const data = androidRelease(await request("/latest"));
      if (!data) throw new Error();
      const info = "v" + data.version + "　·　" + (data.size / 1048576).toFixed(1) + " MB　·　Android 8.0 及以上";
      if ($("#platform")) $("#platform").textContent = info;
      if ($("#apk")) {
        status.textContent = info + "　·　" + data.date;
        $("#apk").href = data.url;
        $("#apk").hidden = false;
        $("#verify code").textContent = data.sha256;
        $("#verify").hidden = false;
      }
    }
    connection.textContent = "GitHub · 版本查询成功";
  } catch (error) {
    connection.textContent = "GitHub · " + (controller.signal.aborted ? "连接超时" :
      error.message === "limited" ? "请求已达限额" :
      error instanceof TypeError ? "连接失败" : "版本信息不可用");
    if (status) status.textContent = history ? "版本记录暂不可用，请稍后再试。" : "正式安装包暂不可用，请稍后再试。";
    if ($("#fallback")) $("#fallback").hidden = false;
  } finally {
    clearTimeout(timeout);
  }
}
releases();
