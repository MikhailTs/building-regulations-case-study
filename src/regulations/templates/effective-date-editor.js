import { pagePicker } from "./amendment-editor.js";

function setup(form) {
  const rows = document.getElementById("date-source-rows");
  const template = document.getElementById("date-source-template");
  const add = document.getElementById("add-date-source");
  const boundary = form.elements.namedItem("boundary");
  const basis = form.elements.namedItem("basis");
  const payload = form.elements.namedItem("source_spans");
  const submit = form.querySelector('button[type="submit"]');
  const evidence = new Map();
  let next = 0;

  function update() {
    const spans = Array.from(evidence.values(), ({ picker, page, key }) => {
      const range = picker.range(key);
      return range && { passage_id: page.value, start: range[0], end: range[1] };
    });
    const complete = spans.length > 0 && spans.every(Boolean);
    submit.disabled = !complete;
    payload.value = JSON.stringify(complete ? spans : []);
  }

  function addEvidence(saved) {
    const key = "evidence-" + next++;
    const fieldset = template.content.firstElementChild.cloneNode(true);
    for (const control of fieldset.querySelectorAll("[id], [name], [for], [data-mark]")) {
      for (const name of ["id", "name", "for", "data-mark"]) {
        if (control.hasAttribute(name)) {
          control.setAttribute(name, control.getAttribute(name).replace("evidence-INDEX", key));
        }
      }
    }
    rows.append(fieldset);
    const source = fieldset.querySelector("[data-document]");
    const page = form.elements.namedItem(key + "_passage_id");
    const picker = pagePicker(form, key, [key], update);
    evidence.set(fieldset, { picker, key, page });

    if (saved) {
      source.value = saved.passage_id.split(":")[0];
      form.elements.namedItem(key + "_start").value = saved.start;
      form.elements.namedItem(key + "_end").value = saved.end;
      picker.chooseDocument(source.value, saved.passage_id);
    }
    source.addEventListener("change", () => {
      picker.clearRanges();
      picker.chooseDocument(source.value);
    });
    fieldset.querySelector("[data-remove]").addEventListener("click", () => {
      evidence.delete(fieldset);
      fieldset.remove();
      update();
      add.focus();
    });
    update();
    return source;
  }

  function updateBasis() {
    const cessation = basis.querySelector('option[value="day_before_cessation"]');
    cessation.disabled = boundary.value !== "effective_to";
    if (cessation.disabled && cessation.selected) basis.value = "stated";
  }

  let previous;
  try {
    previous = JSON.parse(payload.value);
  } catch {
    previous = [];
  }
  const saved = Array.isArray(previous) ? previous.filter(
    (span) => span && typeof span.passage_id === "string"
      && Number.isSafeInteger(span.start) && Number.isSafeInteger(span.end)
  ) : [];
  if (saved.length) saved.forEach(addEvidence);
  else addEvidence();

  boundary.addEventListener("change", updateBasis);
  updateBasis();
  add.addEventListener("click", () => addEvidence().focus());
  form.addEventListener("submit", (event) => {
    if (submit.disabled) event.preventDefault();
  });
  // The individual pickers use names for shared lookup, but the server accepts
  // only the structured list of complete spans.
  form.addEventListener("formdata", (event) => {
    for (const control of rows.querySelectorAll("[name]")) event.formData.delete(control.name);
  });
}

const form = globalThis.document?.getElementById("date-editor");
if (form) setup(form);
