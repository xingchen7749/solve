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
  try {
    const response = await fetch("/versions.json", {
      credentials: "omit", redirect: "error", cache: "no-store", signal: controller.signal
    });
    if (!response.ok) throw new Error();
    const snapshot = await response.json();
    const synced = Date.parse(snapshot.syncedAt);
    if (!Number.isFinite(synced) || !Array.isArray(snapshot.releases)) throw new Error();
    const latest = snapshot.releases.find(item => item.tag_name === snapshot.latest);
    const data = latest && androidRelease(latest);
    if (!data) throw new Error();
    if (history) {
      const versions = snapshot.releases.map(androidRelease);
      if (versions.some(item => !item)) throw new Error();
      for (const item of versions.sort((a, b) => b.code - a.code)) {
        const entry = document.createElement("article");
        const title = document.createElement("h2");
        const date = document.createElement("time");
        title.textContent = "v" + item.version;
        date.textContent = item.date;
        entry.append(title, date);
        const lines = (item.notes || "优化使用体验。").split(/\r?\n/);
        for (const raw of lines) {
          const line = raw.trim();
          if (!line) continue;
          if (line.startsWith("#")) {
            const h3 = document.createElement("h3");
            h3.textContent = line.replace(/^#+\s*/, "");
            entry.append(h3);
          } else {
            const notes = document.createElement("p");
            notes.textContent = line;
            entry.append(notes);
          }
        }
        history.append(entry);
      }
      status.hidden = true;
    } else {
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
    const time = new Date(synced + 8 * 3600000).toISOString().slice(0, 16).replace("T", " ");
    connection.textContent = "上次同步 " + time + "（北京时间）";
  } catch {
    connection.textContent = controller.signal.aborted ? "版本查询超时" : "版本信息暂不可用";
    if (status) status.textContent = history ? "版本记录暂不可用，请稍后再试。" : "暂时无法获取版本，请前往 GitHub 查看。";
    if ($("#fallback")) $("#fallback").hidden = false;
  } finally {
    clearTimeout(timeout);
  }
}
releases();
