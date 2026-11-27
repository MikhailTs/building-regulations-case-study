import assert from "node:assert/strict";
import { test } from "node:test";
import { install, PreviewSelection } from "../src/regulations/templates/import-preview.js";

function deferred() {
    let resolve;
    const promise = new Promise(yes => { resolve = yes; });
    return { promise, resolve };
}

function fixture(overrides = {}) {
    const observed = { resets: 0, result: null, busy: false };
    const controller = new PreviewSelection({
        identify: file => file.bytes,
        request: file => file.bytes,
        reset: () => observed.resets++,
        show: result => { observed.result = result; },
        busy: value => { observed.busy = value; },
        ...overrides,
    });
    return { controller, observed };
}

const first = { name: "same.pdf", size: 10, bytes: "A" };
const second = { name: "same.pdf", size: 10, bytes: "B" };

test("late hash cannot replace a newer same-name file or unlock it early", async () => {
    const oldHash = deferred();
    const currentHash = deferred();
    const { controller, observed } = fixture({
        identify: file => file === first ? oldHash.promise : currentHash.promise,
    });
    const pending = controller.select(first);
    const active = controller.select(second);
    oldHash.resolve("A");
    await pending;
    assert.equal(observed.busy, true);
    assert.equal(controller.file, null);
    currentHash.resolve("B");
    await active;
    assert.equal(observed.result, "B");
});

test("a late preview response cannot restore decisions from replaced bytes", async () => {
    const oldResponse = deferred();
    const started = deferred();
    const { controller, observed } = fixture({
        request(file, signal) {
            if (file !== first) return "B";
            started.resolve(signal);
            return oldResponse.promise;
        },
    });
    const pending = controller.select(first);
    const signal = await started.promise;
    await controller.select(second);
    assert.equal(signal.aborted, true);
    assert.equal(observed.resets, 1);
    oldResponse.resolve("A");
    await pending;
    assert.equal(observed.result, "B");
});

test("refresh and re-selection of identical bytes preserve decisions", async () => {
    const { controller, observed } = fixture();
    await controller.select(first);
    await controller.refresh();
    await controller.select({ ...first, name: "different.pdf" });
    assert.equal(observed.resets, 0);
    await controller.select(second);
    assert.equal(observed.resets, 1);
});

test("a pending save freezes fields and late suggestions, then unlocks after a validation error", async () => {
    function node(name) {
        return {
            name, value: "", children: [], events: {}, disabled: false,
            addEventListener(type, handler) { this.events[type] = handler; },
            append(...children) { this.children.push(...children); },
            replaceChildren() { this.children = []; },
            scrollIntoView() {},
        };
    }
    const names = ["title", "languages", "edition_label"];
    const inputs = Object.fromEntries([...names, "pdf", "document_type", "source_name", "csrf_token"]
        .map(name => [name, node(name)]));
    inputs.pdf.files = [];
    const panels = Object.fromEntries(names.map(name => ['[data-suggestions="' + name + '"]', node(name)]));
    const submit = node("submit");
    const form = Object.assign(node("form"), {
        elements: inputs, action: "/admin/import",
        querySelector(selector) { return selector.startsWith("button") ? submit : panels[selector]; },
        querySelectorAll() { return Object.values(inputs); },
    });
    const refresh = node("refresh"), status = node("status"), alert = node("alert");
    const selectors = { "#preview-pdf": refresh, "#preview-status": status, "#import-status": alert };
    const preview = deferred(), saves = deferred(), requested = deferred();
    const globals = { document: globalThis.document, FormData: globalThis.FormData,
                      DOMParser: globalThis.DOMParser, fetch: globalThis.fetch };
    let sent;
    try {
        globalThis.document = { querySelector: selector => selectors[selector], createElement: node };
        globalThis.FormData = class {
            constructor(form) { if (form) sent = form.elements.title.value; }
            append() {}
        };
        globalThis.DOMParser = class {
            parseFromString() { return { querySelector: () => ({ textContent: "Fix the language." }) }; }
        };
        globalThis.fetch = url => {
            if (url.endsWith("/preview")) {
                requested.resolve();
                return preview.promise;
            }
            return saves.promise;
        };
        install(form);
        inputs.pdf.files = [{ size: 1, arrayBuffer: async () => new ArrayBuffer(1) }];
        // Trigger a preview but hold its response until the form is saving.
        inputs.pdf.events.change();
        await requested.promise;
        inputs.title.value = "Manual title";
        const saving = form.events.submit({ preventDefault() {} });
        assert.equal(sent, "Manual title");
        assert.equal(inputs.title.disabled, true);
        assert.equal(inputs.document_type.disabled, true);
        assert.equal(inputs.source_name.disabled, true);
        assert.equal(inputs.pdf.disabled, true);
        assert.equal(submit.disabled, true);
        const options = [{ value: "Late title", evidence: [] }];
        preview.resolve({ ok: true, json: async () => ({
            fields: { title: { options }, languages: { options: [] }, edition_label: { options: [] } },
            missing_pages: [],
        }) });
        await new Promise(resolve => setImmediate(resolve));
        const panel = panels['[data-suggestions="title"]'];
        const use = panel.children.find(child => child.textContent === "Use this value");
        assert.equal(use.disabled, true);
        use.events.click();
        assert.equal(inputs.title.value, "Manual title");
        saves.resolve({ redirected: false, text: async () => "" });
        await saving;
        assert.equal(alert.textContent, "Fix the language.");
        assert.equal(inputs.title.disabled, false);
        assert.equal(inputs.pdf.disabled, false);
        assert.equal(submit.disabled, false);
        assert.equal(panel.children.find(child => child.textContent === "Use this value").disabled, false);
        assert.equal(inputs.title.value, "Manual title");
    } finally {
        Object.assign(globalThis, globals);
    }
});
