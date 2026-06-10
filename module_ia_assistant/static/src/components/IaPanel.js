/** @odoo-module **/

import { Component, useState, onWillStart } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

const PLACEHOLDERS = {
    fr: "Posez votre question à l'assistant IA…",
    ew: "Biɖe nèwò ɖe wò mɔ̃a ŋu…",
    kbp: "Ŋmaɖʋʋ nɩtʋʋ sʋʋŋʋ nɩŋ…",
    auto: "Posez votre question…",
};

export class IaPanel extends Component {
    static template = "module_ia_assistant.IaPanel";
    static props = {
        resModel: String,
        resId: { type: Number, optional: true },
        threadId: { type: Number, optional: true },
        language: { type: String, optional: true },
        onClose: Function,
        onInsert: { type: Function, optional: true },
    };
    static defaultProps = {
        language: "auto",
    };

    setup() {
        this.notification = useService("notification");
        this.state = useState({
            messages: [],
            input: "",
            loading: false,
            loadingDots: "",
            loadingText: "",
            templates: [],
            selectedTemplateId: null,
            tokensUsed: 0,
            costUsd: 0,
        });
        this._loadingInterval = null;

        onWillStart(async () => {
            try {
                this.state.templates = await rpc("/web/ia_assistant/templates", {
                    language: this.props.language,
                });
            } catch {
                this.state.templates = [];
            }
        });
    }

    get placeholder() {
        return PLACEHOLDERS[this.props.language] || PLACEHOLDERS.auto;
    }

    _startLoadingAnimation(text) {
        this.state.loadingText = text || "Réflexion";
        let step = 0;
        this._loadingInterval = setInterval(() => {
            step = (step + 1) % 4;
            this.state.loadingDots = ".".repeat(step);
        }, 400);
    }

    _stopLoadingAnimation() {
        if (this._loadingInterval) {
            clearInterval(this._loadingInterval);
            this._loadingInterval = null;
        }
        this.state.loadingDots = "";
        this.state.loadingText = "";
    }

    async onSend() {
        const text = this.state.input.trim();
        if (!text || this.state.loading) {
            return;
        }
        this.state.messages.push({ role: "user", content: text });
        this.state.input = "";
        this.state.loading = true;
        this._startLoadingAnimation();

        try {
            const result = await rpc("/web/ia_assistant/chat", {
                message: text,
                res_model: this.props.resModel,
                res_id: this.props.resId || false,
                thread_id: this.props.threadId || false,
                language: this.props.language,
                template_id: this.state.selectedTemplateId,
            });

            if (result.error) {
                this.notification.add(result.message || _t("Erreur IA"), { type: "danger" });
                this.state.messages.push({
                    role: "error",
                    content: result.message || _t("Une erreur est survenue."),
                });
            } else {
                if (result.fallback_used) {
                    this.state.messages.push({
                        role: "system",
                        content: _t("Je n'ai pas pu répondre avec ma source principale. Je consulte une source externe…"),
                    });
                }
                this.state.messages.push({ role: "assistant", content: result.response });
                this.state.tokensUsed = result.tokens_used || 0;
                this.state.costUsd = result.cost_usd || 0;
            }
        } catch (err) {
            this.notification.add(_t("Erreur de communication avec l'assistant IA."), {
                type: "danger",
            });
            this.state.messages.push({ role: "error", content: String(err) });
        } finally {
            this.state.loading = false;
            this._stopLoadingAnimation();
        }
    }

    onKeydown(ev) {
        if (ev.key === "Enter" && !ev.shiftKey) {
            ev.preventDefault();
            this.onSend();
        }
    }

    async onInsertInChatter() {
        const last = [...this.state.messages].reverse().find((m) => m.role === "assistant");
        if (!last) {
            return;
        }
        if (this.props.onInsert) {
            await this.props.onInsert(last.content);
            return;
        }
        await rpc("/web/ia_assistant/post_to_chatter", {
            res_model: this.props.resModel,
            res_id: this.props.resId,
            body: last.content,
            as_note: true,
        });
        this.notification.add(_t("Réponse insérée dans le chatter."), { type: "success" });
    }
}
