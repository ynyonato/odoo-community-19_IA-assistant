/** @odoo-module **/

import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";
import { Component, mount, useState } from "@odoo/owl";

// ---------------------------------------------------------------------------
// Surcharge globale — injecte ✦ IA dans TOUTES les fiches Odoo
// Se base sur le DOM : détecte le bouton "Action" ou la barre de statut
// et y insère le bouton IA. Fonctionne sur tout modèle sans XML par modèle.
// ---------------------------------------------------------------------------

const BUTTON_HTML = `
<button type="button" class="btn btn-primary btn-sm o_ia_global_btn"
        title="Ouvrir l'assistant IA">
    ✦ Assistant IA
</button>`;

let appEnv = null;
let observer = null;
let processed = new WeakSet();

// ---------------------------------------------------------------------------
// Récupère le modèle et l'ID depuis le DOM de la fiche
// ---------------------------------------------------------------------------
function getRecordInfo(formEl) {
    // Tenter via l'élément .o_form_view ou le control panel
    const viewEl = formEl.closest(".o_form_view") || formEl.closest(".o_action") || formEl;
    const controller = viewEl?.closest(".o_controller_with_searchpanel") || viewEl?.closest(".o_action");
    
    // Lire les data attributes
    let model = "";
    let resId = 0;
    
    // Chercher dans le dataset du control panel
    const cp = controller?.querySelector(".o_control_panel");
    if (cp) {
        model = cp.dataset.resModel || cp.dataset.model || "";
        resId = parseInt(cp.dataset.resId || cp.dataset.id || "0", 10);
    }
    
    // Fallback: chercher dans toute la hiérarchie
    if (!model || !resId) {
        let el = formEl;
        while (el && el !== document.body) {
            const m = el.dataset.resModel || el.dataset.model || "";
            const id = el.dataset.resId || el.dataset.id || "";
            if (m && id) {
                model = m;
                resId = parseInt(id, 10);
                break;
            }
            el = el.parentElement;
        }
    }
    
    return { model, resId };
}

// ---------------------------------------------------------------------------
// OWL overlay (panel IA)
// ---------------------------------------------------------------------------
class IaGlobalOverlay extends Component {
    static template = "module_ia_assistant.IaOverlay";
    static props = ["model", "resId", "close"];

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
                res_model: this.props.model,
                res_id: this.props.resId || false,
                thread_id: this.props.resId || false,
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
        if (!this.state.response || !this.props.model || !this.props.resId) return;
        try {
            await rpc("/web/ia_assistant/post_to_chatter", {
                res_model: this.props.model,
                res_id: this.props.resId,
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
// Ouvre le panel IA
// ---------------------------------------------------------------------------
async function openIaPanel(model, resId) {
    const container = document.createElement("div");
    container.className = "o_ia_overlay_host";
    document.body.appendChild(container);
    const app = await mount(IaGlobalOverlay, container, {
        env: appEnv,
        props: {
            model, resId,
            close() { app.destroy(); container.remove(); },
        },
    });
}

// ---------------------------------------------------------------------------
// Injecte le bouton ✦ IA dans une fiche
// ---------------------------------------------------------------------------
async function injectButton(formEl) {
    if (processed.has(formEl)) return;
    processed.add(formEl);

    const info = getRecordInfo(formEl);
    if (!info.model || !info.resId) return;

    // Vérifier si l'IA est activée pour cet utilisateur/modèle
    let enabled = false;
    try {
        const check = await rpc("/web/ia_assistant/check_model", { res_model: info.model });
        enabled = check.enabled;
    } catch {
        enabled = false;
    }
    if (!enabled) return;

    // Chercher la barre de statut (oe_button_box) ou la zone des boutons d'action
    const buttonBox = formEl.querySelector(".oe_button_box")
        || formEl.querySelector(".o_statusbar_buttons")
        || formEl.querySelector(".o_form_statusbar")
        || formEl.querySelector(".o_control_panel .o_statusbar_buttons");

    if (buttonBox && !buttonBox.querySelector(".o_ia_global_btn")) {
        const span = document.createElement("span");
        span.innerHTML = BUTTON_HTML;
        const btn = span.firstElementChild;
        btn.addEventListener("click", () => openIaPanel(info.model, info.resId));
        buttonBox.appendChild(btn);
    }
}

// ---------------------------------------------------------------------------
// Scanner toutes les fiches visibles
// ---------------------------------------------------------------------------
function scanForms() {
    document.querySelectorAll(".o_form_view").forEach(form => injectButton(form));
    // Aussi pour les vues kanban/activity
    document.querySelectorAll(".o_kanban_view, .o_activity_view").forEach(v => {
        v.querySelectorAll(".o_kanban_record, .o_activity_record").forEach(rec => {
            // Pour les kanbans, on injecte dans la barre d'actions si présente
            const info = getRecordInfo(rec);
            if (info.model && info.resId && !processed.has(rec)) {
                processed.add(rec);
                const actions = rec.querySelector(".oe_kanban_action, .oe_kanban_bottom_right");
                if (actions) {
                    const span = document.createElement("span");
                    span.innerHTML = `<button type="button" class="btn btn-sm btn-link o_ia_global_btn"
                        title="Assistant IA">✦ IA</button>`;
                    const btn = span.firstElementChild;
                    btn.addEventListener("click", () => openIaPanel(info.model, info.resId));
                    actions.appendChild(btn);
                }
            }
        });
    });
}

// ---------------------------------------------------------------------------
// Service Odoo
// ---------------------------------------------------------------------------
registry.category("services").add("ia_global_service", {
    start(env) {
        appEnv = env;
        scanForms();
        observer = new MutationObserver(() => scanForms());
        observer.observe(document.body, { childList: true, subtree: true });
        return {
            destroy() {
                if (observer) { observer.disconnect(); observer = null; }
                appEnv = null;
                processed = new WeakSet();
            },
        };
    },
    dependencies: [],
});
