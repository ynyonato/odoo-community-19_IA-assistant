/** @odoo-module **/

import { Component } from "@odoo/owl";

export class IaQuotaBadge extends Component {
    static template = "module_ia_assistant.IaQuotaBadge";
    static props = {
        remaining: { type: Number, optional: true },
        limit: { type: Number, optional: true },
    };
}
