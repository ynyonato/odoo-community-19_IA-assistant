/** @odoo-module **/

import { Component, useState, onWillStart } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { IaPanel } from "@module_ia_assistant/components/IaPanel";
import { IaQuotaBadge } from "@module_ia_assistant/components/IaQuotaBadge";

export class IaButton extends Component {
    static template = "module_ia_assistant.IaButton";
    static components = { IaPanel, IaQuotaBadge };
    static props = {
        threadModel: String,
        threadId: { type: [Number, Boolean], optional: true },
    };

    setup() {
        this.state = useState({
            enabled: false,
            panelOpen: false,
            quotaRemaining: 0,
            quotaLimit: 0,
            language: "auto",
        });

        onWillStart(async () => {
            if (!this.props.threadModel || !this.props.threadId) {
                return;
            }
            try {
                const [check, quota] = await Promise.all([
                    rpc("/web/ia_assistant/check_model", { res_model: this.props.threadModel }),
                    rpc("/web/ia_assistant/quota"),
                ]);
                this.state.enabled = check.enabled;
                this.state.quotaRemaining = quota.tokens_remaining;
                this.state.quotaLimit = quota.tokens_limit;
            } catch {
                this.state.enabled = false;
            }
        });
    }

    openPanel() {
        if (!this.props.threadId) {
            return;
        }
        this.state.panelOpen = true;
    }

    closePanel() {
        this.state.panelOpen = false;
    }

    async onInsert(body) {
        await rpc("/web/ia_assistant/post_to_chatter", {
            res_model: this.props.threadModel,
            res_id: this.props.threadId,
            body,
            as_note: true,
        });
        this.closePanel();
    }
}
