"use strict";

const form = document.querySelector("form");
const update = document.querySelector("#update");
const download = document.querySelector("#download");
const loadCsv = document.querySelector("#load-csv");
const preview = document.querySelector("#csv-preview");
const csvText = preview.querySelector("textarea");
const status = document.querySelector("#status");
const resultView = document.querySelector("#result");
const pending = new Map();
let origin;
let current;
let selection;

function post(message) {
  window.parent.postMessage({ jsonrpc: "2.0", ...message }, origin && origin !== "null" ? origin : "*");
}

function request(method, params) {
  const bytes = crypto.getRandomValues(new Uint32Array(4));
  const id = bytes.join("-");
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => {
      pending.delete(id);
      reject(new Error("İstek zaman aşımına uğradı."));
    }, 30_000);
    pending.set(id, { resolve, reject, timeout });
    post({ id, method, params });
  });
}

window.addEventListener("message", ({ source, origin: sender, data }) => {
  if (source !== window.parent || (origin && sender !== origin)) return;
  if (data?.jsonrpc !== "2.0") return;
  if (pending.has(data.id)) {
    const { resolve, reject, timeout } = pending.get(data.id);
    pending.delete(data.id);
    clearTimeout(timeout);
    origin ??= sender;
    if (data.error) reject(new Error("İstemci isteği tamamlayamadı."));
    else resolve(data.result);
  } else if (origin && data.method === "ui/notifications/tool-result" && !current) {
    show(data.params);
  } else if (origin && data.id !== undefined && ["ping", "ui/resource-teardown"].includes(data.method)) {
    post({ id: data.id, result: {} });
  }
});

function text(selector, value) {
  document.querySelector(selector).textContent = value;
}

function row(values, columnHeaders = false) {
  const tr = document.createElement("tr");
  values.forEach((value, index) => {
    const header = columnHeaders || index === 0;
    const cell = document.createElement(header ? "th" : "td");
    if (header) cell.scope = columnHeaders ? "col" : "row";
    cell.textContent = value === "" ? "—" : value;
    tr.append(cell);
  });
  return tr;
}

function applySelection(values) {
  for (const [name, value] of Object.entries(values)) form.elements.namedItem(name).value = value;
}

function show(response) {
  const payload = response?.structuredContent;
  if (!payload?.table || !payload.selection_id) {
    if (selection) applySelection(selection);
    status.textContent = payload?.message || "Seçilen veri yüklenemedi.";
    return;
  }
  const image = response.content.find(item => item.type === "image" && item.mimeType === "image/png");
  const chart = document.querySelector("#chart");
  chart.hidden = !image;
  if (image) chart.src = "data:image/png;base64," + image.data;
  chart.alt = payload.alt_text || "Aylık işsizlik oranı grafiği";
  const { rows, columns } = payload.table;
  document.querySelector("thead").replaceChildren(row(columns, true));
  document.querySelector("tbody").replaceChildren(...rows.map(values => row(values)));
  selection = payload.selection;
  applySelection(selection);
  const filters = payload.filters;
  text("#coverage", [
    payload.frequency, payload.unit, filters["Mevsimsel Düzeltme"],
    filters.Cinsiyet || "Tüm cinsiyet serileri",
    `${rows[0][0]} – ${rows.at(-1)[0]} (${rows.length} dönem)`,
  ].join(" · "));
  text("#citation", `Kaynak: TÜİK · ${payload.source_url} · ${payload.retrieved_at}`);
  const csv = response.content.find(item =>
    item.type === "resource_link" && item.name === "chart-data.csv" &&
    item.uri === `tuik-artifact://${payload.selection_id}/chart-data.csv`
  );
  current = csv;
  preview.hidden = true;
  csvText.value = "";
  loadCsv.disabled = download.disabled = !current;
  resultView.hidden = false;
  status.textContent = "Seçim güncellendi.";
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  update.disabled = true;
  loadCsv.disabled = download.disabled = true;
  status.textContent = "Seçim yükleniyor…";
  const values = new FormData(form);
  try {
    show(await request("tools/call", {
      name: "explore_tuik_labour",
      arguments: {
        adjustment: values.get("adjustment"), group: values.get("group"),
        months: Number(values.get("months")),
      },
    }));
  } catch (error) {
    if (selection) applySelection(selection);
    status.textContent = error.message;
  } finally {
    update.disabled = false;
    loadCsv.disabled = download.disabled = !current;
  }
});

loadCsv.addEventListener("click", async () => {
  if (!current) return;
  const { uri } = current;
  loadCsv.disabled = true;
  try {
    const response = await request("resources/read", { uri });
    if (current?.uri !== uri) return;
    const file = response.contents.find(item => item.uri === uri && typeof item.text === "string");
    if (!file) throw new Error("CSV dosyası kullanılamıyor.");
    csvText.value = file.text;
    preview.hidden = false;
    csvText.focus();
    status.textContent = "CSV dosyası alındı.";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    loadCsv.disabled = !current;
  }
});

download.addEventListener("click", async () => {
  if (!current) return;
  try {
    const reply = await request("ui/download-file", { contents: [current] });
    if (reply?.isError) throw new Error("Dosya indirilemedi. CSV içeriğini açabilirsiniz.");
    status.textContent = "CSV dosyası istemciye gönderildi.";
  } catch (error) {
    status.textContent = error.message;
  }
});

request("ui/initialize", {
  appInfo: { name: "TÜİK İşgücü Verileri", version: "0.1.0" },
  appCapabilities: {},
  protocolVersion: "2026-01-26",
}).then(host => {
  download.hidden = !host?.hostCapabilities?.downloadFile;
  post({ method: "ui/notifications/initialized" });
  update.disabled = false;
  new ResizeObserver(() => post({
    method: "ui/notifications/size-changed",
    params: { height: document.documentElement.offsetHeight },
  })).observe(document.querySelector("main"));
}).catch(error => { status.textContent = error.message; });
