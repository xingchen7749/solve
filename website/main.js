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

function valid(item) {
  return /^\d+\.\d+\.\d+$/.test(item.version) && /^[0-9a-f]{64}$/.test(item.sha256) &&
    Number.isSafeInteger(item.size) && item.size > 0 && Number.isSafeInteger(item.version_code) &&
    Number.isSafeInteger(item.min_sdk) && /^\d{4}-\d{2}-\d{2}$/.test(item.date);
}

async function releases() {
  const history = $("#history");
  const status = $("#status");
  try {
    const response = await fetch(history ? "/downloads/history.json" : "/downloads/latest.json",
      {cache: "no-store", credentials: "omit", redirect: "error"});
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (history) {
      if (!Array.isArray(data) || !data.length || !data.every(valid)) throw new Error();
      for (const item of data) {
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
      return;
    }
    if (!valid(data)) throw new Error();
    const system = data.min_sdk === 26 ? "Android 8.0 及以上" : "Android API " + data.min_sdk + " 及以上";
    const info = "v" + data.version + "　·　" + (data.size / 1048576).toFixed(1) + " MB　·　" + system;
    if ($("#platform")) $("#platform").textContent = info;
    if ($("#apk")) {
      status.textContent = info + "　·　" + data.date;
      $("#apk").href = "/downloads/" + data.sha256 + ".apk";
      $("#apk").hidden = false;
      $("#verify code").textContent = data.sha256;
      $("#verify").hidden = false;
    }
  } catch {
    if (status) status.textContent = history ? "版本记录暂不可用，请稍后再试。" : "正式安装包暂不可用，请稍后再试。";
  }
}
releases();
