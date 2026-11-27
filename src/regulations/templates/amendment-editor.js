// The server stores character offsets in the original extraction. A textarea
// folds CRLF and CR to LF, and selectionStart/End count UTF-16 code units.
export function selectionText(source) {
  const characters = Array.from(source);
  const displayed = [];
  const offsets = [0];
  let length = 0;
  for (let i = 0; i < characters.length; i++) {
    let character = characters[i];
    if (character === "\r") {
      if (characters[i + 1] === "\n") i++;
      character = "\n";
    }
    displayed.push(character);
    length += character.length;
    offsets[length] = i + 1;
  }
  return { text: displayed.join(""), offsets, characters };
}

async function request(path) {
  const response = await fetch(path);
  const data = await response.json();
  if (!response.ok) throw new Error(data.message || "Could not load page data.");
  return data;
}

export function pagePicker(form, side, keys, changed) {
  const select = form.elements.namedItem(side + "_passage_id");
  const textarea = document.getElementById(side + "-text");
  const original = document.getElementById(side + "-original");
  const status = document.getElementById(side + "-status");
  const retry = document.getElementById(side + "-retry");
  const marks = Object.fromEntries(keys.map((key) => [key, {
    start: form.elements.namedItem(key + "_start"),
    end: form.elements.namedItem(key + "_end"),
    button: form.querySelector('[data-mark="' + key + '"]'),
    quote: document.getElementById(key + "-selection"),
  }]));
  let documentPath = "";
  let generation = 0;
  let loaded = null;
  let retryAction;

  function range(key) {
    if (!loaded) return null;
    const mark = marks[key];
    const { start, end } = mark;
    if (!/^[0-9]+$/.test(start.value) || !/^[0-9]+$/.test(end.value)) return null;
    const first = Number(start.value);
    const last = Number(end.value);
    return first < last && last <= loaded.characters.length ? [first, last] : null;
  }

  function updateMarks() {
    for (const key of keys) {
      const mark = marks[key];
      const current = range(key);
      mark.button.disabled = !loaded;
      mark.quote.hidden = !current;
      mark.quote.textContent = current ? loaded.characters.slice(...current).join("") : "";
    }
    changed();
  }

  function clearPage() {
    loaded = null;
    textarea.value = "";
    textarea.disabled = true;
    original.hidden = true;
    original.removeAttribute("href");
    status.textContent = "";
    retry.hidden = true;
    updateMarks();
  }

  function clearRanges() {
    for (const mark of Object.values(marks)) {
      mark.start.value = "";
      mark.end.value = "";
    }
  }

  async function loadPage() {
    const current = ++generation;
    clearPage();
    const passage = select.value;
    if (!passage) return;
    const number = passage.slice(passage.lastIndexOf(":") + 1);
    status.textContent = "Loading extracted page text…";
    try {
      const row = await request(documentPath + "/" + encodeURIComponent(number));
      if (current !== generation) return;
      loaded = selectionText(row.text);
      textarea.value = loaded.text;
      textarea.disabled = false;
      original.href = row.original_url;
      original.hidden = false;
      status.textContent = "";
      updateMarks();
    } catch (error) {
      if (current !== generation) return;
      status.textContent = error.message;
      retryAction = loadPage;
      retry.hidden = false;
    }
  }

  async function chooseDocument(fileId, saved = "") {
    const current = ++generation;
    documentPath = "/admin/files/" + encodeURIComponent(fileId) + "/amendment-pages";
    clearPage();
    select.replaceChildren(new Option("Choose a page", ""));
    select.disabled = true;
    if (!fileId) return;
    status.textContent = "Loading pages…";
    try {
      const { pages } = await request(documentPath);
      if (current !== generation) return;
      for (const row of pages) {
        const label = row.page_label ? " · Printed " + row.page_label : "";
        select.add(new Option("Physical page " + row.page_number + label, row.passage_id));
      }
      select.disabled = pages.length === 0;
      status.textContent = pages.length ? "" : "No pages with extracted text are available.";
      if (saved && pages.some((page) => page.passage_id === saved)) {
        select.value = saved;
        await loadPage();
      } else if (saved) {
        status.textContent = "The previous page is unavailable. Choose a page to mark again.";
      }
    } catch (error) {
      if (current !== generation) return;
      status.textContent = error.message;
      retryAction = () => chooseDocument(fileId, saved);
      retry.hidden = false;
    }
  }

  retry.addEventListener("click", () => retryAction());
  select.addEventListener("change", () => {
    clearRanges();
    loadPage();
  });
  for (const mark of Object.values(marks)) {
    mark.button.addEventListener("click", () => {
      const first = loaded?.offsets[textarea.selectionStart];
      const last = loaded?.offsets[textarea.selectionEnd];
      if (first === undefined || last === undefined || first >= last) {
        status.textContent = "Select a non-empty span of whole characters in the page text.";
        return;
      }
      mark.start.value = first;
      mark.end.value = last;
      status.textContent = "";
      updateMarks();
    });
  }
  return { chooseDocument, clearRanges, range, saved: select.dataset.saved };
}

function setup(form) {
  const submit = form.querySelector('button[type="submit"]');
  const source = form.elements.namedItem("instruction_file_id");
  const error = document.getElementById("amendment-range-error");
  const target = pagePicker(form, "target", ["target", "affected"], update);
  const instruction = pagePicker(form, "instruction", ["instruction"], update);

  function update() {
    const position = target.range("target");
    const affected = target.range("affected");
    const outside = position && affected && (affected[0] < position[0] || affected[1] > position[1]);
    error.hidden = !outside;
    submit.disabled = !position || !affected || outside || !instruction.range("instruction");
  }

  target.chooseDocument(form.dataset.targetFile, target.saved);
  instruction.chooseDocument(source.value, instruction.saved);
  source.addEventListener("change", () => {
    instruction.clearRanges();
    instruction.chooseDocument(source.value);
  });
}

const form = globalThis.document?.getElementById("amendment-form");
if (form) setup(form);

function setupReplacement(form) {
  const instruction = document.getElementById("replacement-instruction");
  const mark = document.getElementById("mark-replacement");
  const status = document.getElementById("replacement-selection-status");
  const quote = document.getElementById("replacement-selection-text");
  const submit = form.querySelector('button[type="submit"]');
  const confirm = document.querySelector('#confirm-replacement button[type="submit"]');
  const start = form.elements.namedItem("replacement_start");
  const end = form.elements.namedItem("replacement_end");
  const instructionStart = Number(form.dataset.instructionStart);
  const { text, offsets, characters } = selectionText(JSON.parse(form.dataset.instruction));
  const savedStart = start.value;
  const savedEnd = end.value;

  function showSelection(first, last) {
    quote.textContent = characters.slice(first, last).join("");
    quote.hidden = false;
  }

  instruction.value = text;
  mark.disabled = false;
  if (savedStart && savedEnd) {
    showSelection(Number(savedStart) - instructionStart, Number(savedEnd) - instructionStart);
  }
  mark.addEventListener("click", () => {
    const first = offsets[instruction.selectionStart];
    const last = offsets[instruction.selectionEnd];
    if (first === undefined || last === undefined || first >= last || !characters.slice(first, last).join("").trim()) {
      status.textContent = "Select the exact new words in the instruction.";
      return;
    }
    start.value = first + instructionStart;
    end.value = last + instructionStart;
    status.textContent = "";
    showSelection(first, last);
    submit.disabled = false;
    if (confirm) confirm.disabled = start.value !== savedStart || end.value !== savedEnd;
  });
}

const replacement = globalThis.document?.getElementById("replacement-selection");
if (replacement) setupReplacement(replacement);
