# -*- coding: utf-8 -*-

from odoo import api, models


class MailThreadIaMixin(models.AbstractModel):
    _inherit = 'mail.thread'

    @api.model
    def _ia_get_context_fields(self):
        """Return a mapping of model -> list of field names for IA context."""
        return {
            'res.partner': ['name', 'email', 'phone', 'city', 'country_id'],
            'crm.lead': ['name', 'partner_id', 'email_from', 'phone', 'stage_id', 'expected_revenue'],
            'sale.order': ['name', 'partner_id', 'amount_total', 'state', 'date_order'],
            'product.product': ['name', 'default_code', 'qty_available', 'list_price'],
            'account.move': ['name', 'partner_id', 'amount_total', 'state', 'invoice_date'],
        }

    def ia_build_context(self):
        """Build a dict of relevant field values for IA consumption."""
        self.ensure_one()
        model = self._name
        field_names = self._ia_get_context_fields().get(model, [])
        if not field_names:
            # Fallback: safe readable fields
            field_names = [
                f for f, fo in self._fields.items()
                if fo.type in ('char', 'text', 'integer', 'float', 'monetary', 'selection', 'date', 'datetime')
                and not fo.related and f not in ('display_name',)
            ][:10]
        ctx = {'model': model, 'id': self.id, 'display_name': self.display_name}
        for fname in field_names:
            if fname not in self._fields:
                continue
            value = self[fname]
            if hasattr(value, 'display_name'):
                value = value.display_name
            elif isinstance(value, models.BaseModel):
                value = ', '.join(value.mapped('display_name'))
            ctx[fname] = value
        return ctx
