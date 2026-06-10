/** @odoo-module **/

import { Component, mount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";

// ---------------------------------------------------------------------------
// Chatter IA Button — DOM-based injection.
// Finds mail.Chatter topbars and injects ✦ IA buttons.
// Works for backend forms and portal without depending on internal OWL
// component structures. Opens a lightweight IA panel on click.
// ---------------------------------------------------------------------------

const TOPBAR_SELECTORS = [
    ".o-mail-Chatter-topbar:not(.o_ia_processed)",
    ".o_Chatter_topbar:not(.o_ia_processed)",
];

function getThreadInfo(topbarEl) {
    // Walk up DOM to find thread model/id from data attributes
    let el = topbarEl;
    while (el) {
        const model = el.dataset.resModel || el.dataset.model || "";
        const id = el.dataset.resId || el.dataset.id || "";
        if (model && id) return { threadModel: model, threadId: parseInt(id, 10) };
        el = el.parentElement;
    }
    return { threadModel: "", threadId: false };
}

// ---------------------------------------------------------------------------
// OWL overlay component (built-in, no separate XML file needed)
// ---------------------------------------------------------------------------
class IaOverlay extends Component {
    static template = "module_ia_assistant.IaOverlay";
    static props = ["threadModel", "threadId", "close"];

    setup() {
        this.state = useState({
            input: "",
            response: "",
            loading: false,
            tokens: 0,
        });
    }

    async send() {
        const msg = this.state.input.trim();
        if (!msg) return;
        this.state.loading = true;
        try {
            const result = await rpc("/web/ia_assistant/chat", {
                message: msg,
                res_model: this.props.threadModel,
                res_id: this.props.threadId || false,
                thread_id: this.props.threadId || false,
                language: "auto",
            });
            if (result.error) {
                this.state.response = "❌ " + (result.message || "Erreur IA");
            } else {
                this.state.response = result.response;
                this.state.tokens = result.tokens_used || 0;
            }
        } catch (e) {
            this.state.response = "❌ Erreur: " + (e.message || e);
        } finally {
            this.state.loading = false;
            this.state.input = "";
        }
    }

    async insert() {
        if (!this.state.response || !this.props.threadModel || !this.props.threadId) return;
        try {
            await rpc("/web/ia_assistant/post_to_chatter", {
                res_model: this.props.threadModel,
                res_id: this.props.threadId,
                body: this.state.response,
                as_note: true,
            });
            this.props.close();
        } catch (e) {
            console.warn("[IA] Insert error:", e);
        }
    }

    onKeydown(ev) {
        if (ev.key === "Enter" && !ev.shiftKey) {
            ev.preventDefault();
            this.send();
        }
    }

    onOverlayClick(ev) {
        if (ev.target === ev.currentTarget) this.props.close();
    }
}

// ---------------------------------------------------------------------------
// Button injection
// ---------------------------------------------------------------------------
async function openIaPanel(threadModel, threadId) {
    const container = document.createElement("div");
    container.className = "o_ia_overlay_host";
    document.body.appendChild(container);

    const app = await mount(IaOverlay, container, {
        env: appEnv,
        props: {
            threadModel,
            threadId,
            close() {
                app.destroy();
                container.remove();
            },
        },
    });
}

function injectButton(topbarEl, threadInfo) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-secondary btn-sm o_ia_chatter_btn me-1";
    btn.innerHTML = '<span style="color:#714b67;font-weight:bold;">✦</span> IA';
    btn.title = "Ouvrir l'assistant IA";
    btn.addEventListener("click", () => {
        openIaPanel(threadInfo.threadModel, threadInfo.threadId);
    });

    const parent = topbarEl.querySelector(".btn-group, .d-flex, div:first-child") || topbarEl;
    parent.prepend(btn);
}

function scanAndInject() {
    for (const sel of TOPBAR_SELECTORS) {
        document.querySelectorAll(sel).forEach((el) => {
            el.classList.add("o_ia_processed");
            const info = getThreadInfo(el);
            if (info.threadModel && info.threadId) {
                injectButton(el, info);
            }
        });
    }
}

// ---------------------------------------------------------------------------
// Service registration
// ---------------------------------------------------------------------------
let observer = null;
let appEnv = null;

registry.category("services").add("ia_chatter_service", {
    start(env) {
        appEnv = env;
        scanAndInject();
        observer = new MutationObserver(() => scanAndInject());
        observer.observe(document.body, { childList: true, subtree: true });
        return {
            destroy() {
                if (observer) { observer.disconnect(); observer = null; }
                appEnv = null;
            },
        };
    },
    dependencies: [],
});
