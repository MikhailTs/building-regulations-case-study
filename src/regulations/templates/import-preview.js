const fields = ["title", "languages", "edition_label"];
const maxUploadBytes = 64 * 1024 * 1024;

export class PreviewSelection {
    constructor({ identify, request, reset, show, busy }) {
        Object.assign(this, { identify, request, reset, show, busy });
        this.generation = 0;
    }

    async select(file) {
        const generation = ++this.generation;
        this.controller?.abort();
        this.file = null;
        this.busy(Boolean(file));
        this.show(null, file ? "Preparing suggestions…" : "");
        if (!file) return;
        try {
            if (file.size >= maxUploadBytes) {
                this.remember(null);
                this.show(null, "The upload must fit within 64 MiB, including form fields.");
                return;
            }
            const identity = await this.identify(file);
            if (generation !== this.generation) return;
            this.remember(identity);
            this.file = file;
        } catch {
            if (generation !== this.generation) return;
            this.remember(null);
            this.show(null, "Could not read this file. Choose it again or continue with manual import.");
        } finally {
            if (generation === this.generation) this.busy(false);
        }
        if (generation === this.generation && this.file) await this.refresh();
    }

    remember(identity) {
        if (this.identity !== undefined && (identity === null || identity !== this.identity)) this.reset();
        this.identity = identity;
    }

    async refresh() {
        if (!this.file) return;
        const generation = ++this.generation;
        this.controller?.abort();
        const controller = this.controller = new AbortController();
        this.show(null, "Reading the PDF for suggestions…");
        try {
            const result = await this.request(this.file, controller.signal);
            if (generation === this.generation) this.show(result, "");
        } catch (error) {
            if (generation === this.generation)
                this.show(null, error.message || "Could not read suggestions. You can continue manually.");
        }
    }
}

function element(tag, text, className) {
    const node = document.createElement(tag);
    node.textContent = text;
    if (className) node.className = className;
    return node;
}

function action(text, run) {
    const button = element("button", text, "secondary");
    button.type = "button";
    button.addEventListener("click", run);
    return button;
}

export function install(form) {
    const file = form.elements.pdf;
    const submit = form.querySelector("button[type=submit]");
    const refresh = document.querySelector("#preview-pdf");
    const status = document.querySelector("#preview-status");
    const saveError = document.querySelector("#import-status");
    const panels = Object.fromEntries(fields.map(name => [name, form.querySelector('[data-suggestions="' + name + '"]')]));
    const decisions = new Map();
    let current = null;
    let identifying = false;
    let saving = false;

    function lock() {
        submit.disabled = identifying || saving;
        refresh.disabled = identifying || saving;
        refresh.hidden = !file.files.length;
        for (const input of form.querySelectorAll("input:not([type=hidden]), select"))
            input.disabled = saving || (identifying && fields.includes(input.name));
    }

    function suggestionAction(text, run, selected = false) {
        const button = action(text, () => {
            if (!saving) run();
        });
        button.disabled = saving || selected;
        return button;
    }

    function render() {
        for (const name of fields) {
            const panel = panels[name];
            const input = form.elements[name];
            const decision = decisions.get(name);
            panel.replaceChildren();
            panel.hidden = !current;
            if (!current) continue;
            if (decision?.dismissed) {
                panel.append(element("p", "Suggestions dismissed.", "hint"));
                panel.append(suggestionAction("Show suggestions again", () => {
                    decisions.delete(name);
                    render();
                }));
                continue;
            }
            const result = current.fields[name];
            if (!result.options.length) {
                panel.append(element("p", "No suggestion.", "hint"));
                continue;
            }
            if (result.status === "conflict")
                panel.append(element("p", "Conflicting evidence. Choose a value or enter your own.", "hint"));
            for (const option of result.options) {
                panel.append(element("strong", option.value));
                for (const evidence of option.evidence) {
                    const label = "PDF page " + evidence.page + (evidence.tag ? " · " + evidence.tag : "");
                    panel.append(element("blockquote", label + "\n" + evidence.quote));
                }
                const selected = decision?.accepted === option.value;
                panel.append(suggestionAction(selected ? "Accepted" : "Use this value", () => {
                    input.value = option.value;
                    decisions.set(name, { accepted: option.value });
                    render();
                    input.focus();
                }, selected));
            }
            panel.append(suggestionAction("Dismiss suggestions", () => {
                if (decision?.accepted === input.value) input.value = "";
                decisions.set(name, { dismissed: true });
                render();
                input.focus();
            }));
        }
    }

    const selection = new PreviewSelection({
        identify: async chosen => {
            const hash = await crypto.subtle.digest("SHA-256", await chosen.arrayBuffer());
            return Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, "0")).join("");
        },
        async request(chosen, signal) {
            const body = new FormData();
            body.append("pdf", chosen);
            body.append("csrf_token", form.elements.csrf_token.value);
            const response = await fetch("/admin/import/preview", { method: "POST", body, signal });
            const result = await response.json();
            if (!response.ok) throw new Error(result.message);
            return result;
        },
        reset() {
            decisions.clear();
            for (const name of fields) form.elements[name].value = "";
        },
        show(result, message) {
            current = result;
            if (result) {
                message = result.message || "Review the suggestions next to each field.";
                if (result.missing_pages.length)
                    message += " Pages without readable text: " + result.missing_pages.join(", ") + ".";
            }
            status.textContent = message;
            status.hidden = !message;
            render();
        },
        busy(value) {
            identifying = value;
            lock();
        },
    });
    for (const name of fields) {
        form.elements[name].addEventListener("input", () => {
            if (decisions.get(name)?.accepted !== undefined) {
                decisions.delete(name);
                render();
            }
        });
    }
    file.addEventListener("change", () => {
        saveError.hidden = true;
        selection.select(file.files[0]);
    });
    refresh.addEventListener("click", () => selection.refresh());
    form.addEventListener("submit", async event => {
        event.preventDefault();
        if (saving || identifying) return;
        const body = new FormData(form);
        saving = true;
        lock();
        render();
        saveError.hidden = true;
        try {
            const response = await fetch(form.action, { method: "POST", body });
            if (response.redirected) {
                location.assign(response.url);
                return;
            }
            const html = new DOMParser().parseFromString(await response.text(), "text/html");
            const error = html.querySelector("[data-import-error]");
            if (error) {
                saveError.textContent = error.textContent;
                saveError.hidden = false;
                saveError.scrollIntoView({ block: "nearest" });
                return;
            }
            const main = html.querySelector("main");
            if (!main || ![200, 409, 422].includes(response.status)) throw new Error();
            document.title = html.title;
            document.querySelector("main").replaceWith(main);
            window.scrollTo(0, 0);
        } catch {
            saveError.textContent = "Could not complete the import request. Check the connection and retry.";
            saveError.hidden = false;
        } finally {
            saving = false;
            lock();
            render();
        }
    });
    if (file.files.length) selection.select(file.files[0]);
}

if (typeof document !== "undefined" && globalThis.crypto?.subtle) {
    const form = document.querySelector("#pdf-import");
    if (form) install(form);
}
