/** @odoo-module **/

import { Component } from "@odoo/owl";

/**
 * Carte suggestion proactive — utilisée en phase 2 (cron suggestions).
 */
export class IaSuggestionCard extends Component {
    static template = "module_ia_assistant.IaSuggestionCard";
    static props = {
        suggestion: Object,
        onDismiss: { type: Function, optional: true },
        onApply: { type: Function, optional: true },
    };
}
