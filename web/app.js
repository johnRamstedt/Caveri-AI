"use strict";

const $ = id => document.getElementById(id);
const files = { tes: [], ohje: [], varasto: [] };
const defaults = { tes: "Valitse PDF:t", ohje: "Demo-ohje käytössä", varasto: "Demovarasto käytössä" };
const limits = { tes: 3, ohje: 1, varasto: 1 };
const fileLimit = 8 * 1024 * 1024;
const allLimit = 24 * 1024 * 1024;
const controls = [...document.querySelectorAll("input[type=file]")];
let history = [];
let busy = false;
let modelReady = false;
let statusTimer;

function el(tag, className = "", text = "") {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (text) item.textContent = text;
  return item;
}

function showOllama(status) {
  modelReady = status.vaihe === "valmis";
  const progress = $("ollama-progress");
  const percentage = status.tiedoston_prosentti;
  progress.hidden = !Number.isInteger(percentage);
  if (!progress.hidden) progress.value = percentage;

  const label = $("ollama-status");
  if (label.textContent !== status.viesti) label.textContent = status.viesti;
  $("ollama-tools").hidden = status.vaihe !== "virhe";
  $("send").textContent = modelReady ? "Lähetä" : "Hae";
  $("mode-help").textContent = modelReady
    ? ""
    : "Aineistohaku toimii ilman mallia. Kokeile TES: ylityö tai Tuote: KII-080.";
}

async function checkOllama(retry = false) {
  clearTimeout(statusTimer);
  try {
    const response = retry
      ? await fetch("/api/ollama/uudelleen", { method: "POST", headers: { "X-Caveri-Client": "ui" } })
      : await fetch("/api/status");
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (data.tes_oletus && defaults.tes !== "aineisto/tes.pdf käytössä") {
      defaults.tes = "aineisto/tes.pdf käytössä";
      updateFiles("tes");
    }
    showOllama(data.ollama);
    if (!["valmis", "virhe"].includes(data.ollama.vaihe)) {
      statusTimer = setTimeout(checkOllama, 1500);
    }
  } catch {
    showOllama({ vaihe: "virhe", viesti: "Yhteyttä Caveriin ei saatu." });
  }
}

function updateFiles(kind) {
  $(`${kind}-caption`).textContent = files[kind].length
    ? `${files[kind].length} valittu` : defaults[kind];
  const area = $(`${kind}-picked`);
  area.replaceChildren();
  files[kind].forEach((file, index) => {
    const row = el("div", "file-chip");
    const name = el("span", "", file.name);
    name.title = file.name;
    const button = el("button", "remove-file", "×");
    button.type = "button";
    button.disabled = busy;
    button.setAttribute("aria-label", `Poista ${file.name}`);
    button.addEventListener("click", () => {
      files[kind].splice(index, 1);
      $("file-error").textContent = "";
      history = [];
      updateFiles(kind);
    });
    row.append(name, button);
    area.append(row);
  });
}

function setBusy(next) {
  busy = next;
  for (const control of [...controls, ...document.querySelectorAll(".remove-file"),
    $("new"), $("send"), $("demo")]) control.disabled = next;
}

for (const input of controls) {
  input.addEventListener("change", () => {
    const picked = [...input.files];
    input.value = "";
    if (!picked.length) return;
    const kind = input.dataset.kind;
    const extension = kind === "varasto" ? ".xlsx" : ".pdf";
    const currentSize = Object.keys(files)
      .filter(key => key !== kind)
      .flatMap(key => files[key]).reduce((total, file) => total + file.size, 0);
    if (picked.length > limits[kind] || picked.some(file => !file.name.toLowerCase().endsWith(extension))) {
      $("file-error").textContent = `Valitse enintään ${limits[kind]} ${extension}-tiedostoa.`;
    } else if (picked.some(file => file.size > fileLimit) ||
        currentSize + picked.reduce((total, file) => total + file.size, 0) > allLimit) {
      $("file-error").textContent = "Tiedoston enimmäiskoko on 8 Mt. Rajaa liitteet yhteensä 24 megatavuun.";
    } else {
      files[kind] = picked;
      $("file-error").textContent = "";
      history = [];
      updateFiles(kind);
    }
  });
}

function readFile(file, kind) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.addEventListener("load", () => resolve({
      nimi: file.name,
      laji: kind,
      data: reader.result.split(",", 2)[1],
    }), { once: true });
    reader.addEventListener("error", () => reject(new Error(`Tiedostoa ${file.name} ei voitu lukea.`)), { once: true });
    reader.readAsDataURL(file);
  });
}

function appendTurn(question) {
  $("results").hidden = false;
  const turn = el("article", "turn");
  const answer = el("div", "answer loading");
  answer.append(el("p", "message-text", "Haetaan tietoa…"));
  turn.append(el("h3", "asked", question), answer);
  $("messages").prepend(turn);
  return answer;
}

function showResults(message, results, openFirst) {
  const sources = new Set();
  const passages = new Map();
  for (const [tool, result] of results) {
    for (const source of result.lahteet || []) sources.add(source);
    for (const hit of result.osumat || []) {
      const title = `${hit.tiedosto} · PDF-sivu ${hit.pdf_sivu}`;
      const passagesOnPage = passages.get(title) || [];
      if (!passagesOnPage.includes(hit.katkelma)) passages.set(title, [...passagesOnPage, hit.katkelma]);
      sources.delete(`${hit.tiedosto}, PDF-sivu ${hit.pdf_sivu}`);
    }
    const error = result.virhe || result.viesti;
    if (error) message.append(el("p", "result error-message", error));
    if (tool === "hae_tuote" && result.tuote) {
      const row = result.tuote;
      const card = el("div", "result");
      card.append(el("strong", "", `${row.mallikoodi} · ${row.tuote}`),
        el("p", "", `Saldo ${row.saldo === null ? "tuntematon" : `${row.saldo} kpl`} · sähkönumero ${row.sahkonumero || "puuttuu"}`));
      message.append(card);
    }
    if (tool === "tee_puutelista" && result.rivit) {
      const card = el("div", "result");
      card.append(el("strong", "", "Puutelista"));
      const list = el("div", "stock-list");
      for (const row of result.rivit) {
        const line = el("div", "stock-line");
        let text = `Tarve ${row.tarvitaan} kpl · `;
        if (row.tila === "nimike_puuttuu") text += "nimikettä ei löytynyt";
        else if (row.tila === "saldo_puuttuu") text += "saldo tuntematon";
        else text += `varastossa ${row.saldo} kpl · puuttuu ${row.puuttuu} kpl`;
        line.append(el("b", "", row.mallikoodi), el("span", "", text));
        list.append(line);
      }
      card.append(list);
      message.append(card);
    }
  }

  if (passages.size || sources.size) {
    const card = el("div", "result");
    card.append(el("strong", "", "Lähteet"));
    for (const [title, matches] of passages) {
      const detail = el("details");
      detail.open = openFirst;
      openFirst = false;
      detail.append(el("summary", "", title));
      for (const match of matches) detail.append(el("pre", "", match));
      card.append(detail);
    }
    if (sources.size) {
      const list = el("ul");
      for (const source of sources) list.append(el("li", "", source));
      card.append(list);
    }
    message.append(card);
  }
}

async function submit(text, demo = false) {
  const question = text.trim();
  if (!question || busy) return;
  setBusy(true);
  $("question").value = "";
  const answer = appendTurn(question);

  try {
    const liitteet = demo ? [] : await Promise.all(Object.entries(files)
      .flatMap(([kind, entries]) => entries.map(file => readFile(file, kind))));
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Caveri-Client": "ui" },
      body: JSON.stringify({ kysymys: question, demo, liitteet, historia: history }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.virhe || "Pyyntö epäonnistui.");
    answer.querySelector(".message-text").textContent = data.teksti;
    showResults(answer, data.tulokset, data.tapa === "haku");
    if (data.tapa === "malli") {
      const facts = data.tulokset.flatMap(([, result]) => result.rivit || (result.tuote ? [result.tuote] : []));
      const context = facts.length ? `\n\nTyökalujen laskemat tiedot: ${JSON.stringify(facts)}` : "";
      history = [...history,
        { role: "user", content: question },
        { role: "assistant", content: (data.teksti + context).slice(0, 8000) },
      ].slice(-8);
    }
  } catch (error) {
    answer.querySelector(".message-text").textContent = error.message || "Yhteyttä Caveriin ei saatu.";
    answer.classList.add("error-message");
    if (!demo) void checkOllama();
  } finally {
    answer.classList.remove("loading");
    setBusy(false);
  }
}

$("new").addEventListener("click", () => {
  history = [];
  $("messages").replaceChildren();
  $("results").hidden = true;
  $("question").value = "";
  $("question").focus();
});
$("retry-ollama").addEventListener("click", () => { void checkOllama(true); });
$("composer").addEventListener("submit", event => {
  event.preventDefault();
  void submit($("question").value);
});
$("question").addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    $("composer").requestSubmit();
  }
});
$("demo").addEventListener("click", () => {
  void submit("Mitä työkeikalle A-104 pitää hankkia?", true);
});
$("tes-prompt").addEventListener("click", () => {
  $("question").value = !modelReady ? "TES: ylityö"
    : "Mitä eroa on vuorokautisella ja viikoittaisella ylityöllä?";
  $("question").focus();
});
$("stock-prompt").addEventListener("click", () => {
  $("question").value = !modelReady ? "Tuote: KII-080" : "Paljonko KII-080-osia on varastossa?";
  $("question").focus();
});
if (matchMedia("(max-width: 620px)").matches) $("files-panel").open = false;
void checkOllama();
