# -*- coding: utf-8 -*-

import logging

from odoo import api, fields, models, _

_logger = logging.getLogger(__name__)

SUGGESTION_TYPES = [
    ('followup', 'Relance client'),
    ('restock', 'Réapprovisionnement'),
    ('upsell', 'Opportunité upsell'),
    ('anomaly', 'Anomalie détectée'),
]

SUGGESTION_PRIORITY = [
    ('0', 'Normal'),
    ('1', 'Important'),
    ('2', 'Urgent'),
]

SUGGESTION_STATE = [
    ('pending', 'En attente'),
    ('done', 'Traitée'),
    ('dismissed', 'Ignorée'),
]


class IaSuggestion(models.Model):
    _name = 'ia.suggestion'
    _description = 'Suggestion proactive IA'
    _order = 'priority desc, create_date desc'

    res_model = fields.Char(string='Modèle source', index=True)
    res_id = fields.Integer(string='ID source', index=True)
    res_display_name = fields.Char(
        string='Enregistrement',
        compute='_compute_res_display_name',
    )
    suggestion_type = fields.Selection(
        selection=SUGGESTION_TYPES,
        string='Type',
        required=True,
        default='followup',
    )
    message = fields.Text(string='Message', required=True)
    priority = fields.Selection(
        selection=SUGGESTION_PRIORITY,
        string='Priorité',
        default='0',
        required=True,
    )
    state = fields.Selection(
        selection=SUGGESTION_STATE,
        string='État',
        default='pending',
        required=True,
    )
    assigned_to = fields.Many2one('res.users', string='Assigné à')
    due_date = fields.Date(string='Échéance')
    log_id = fields.Many2one(
        'ia.message.log',
        string='Appel IA associé',
        readonly=True,
        ondelete='set null',
    )

    def _compute_res_display_name(self):
        for rec in self:
            if rec.res_model and rec.res_id:
                record = self.env[rec.res_model].browse(rec.res_id)
                if record.exists():
                    rec.res_display_name = record.display_name
                else:
                    rec.res_display_name = '%s#%s' % (rec.res_model, rec.res_id)
            else:
                rec.res_display_name = ''

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def action_apply(self):
        """Mark suggestion as done and post a note in the source record's chatter."""
        for rec in self:
            if rec.state != 'pending':
                continue
            if rec.res_model and rec.res_id:
                record = self.env[rec.res_model].browse(rec.res_id)
                if record.exists() and hasattr(record, 'message_post'):
                    record.message_post(
                        body=_(
                            '[Suggestion IA — %(type)s]\n%(message)s',
                            type=dict(SUGGESTION_TYPES).get(rec.suggestion_type, ''),
                            message=rec.message,
                        ),
                        message_type='comment',
                        subtype_xmlid='mail.mt_note',
                    )
            rec.state = 'done'

    def action_dismiss(self):
        self.write({'state': 'dismissed'})

    def action_reopen(self):
        self.write({'state': 'pending'})

    # ------------------------------------------------------------------
    # Cron — génération proactive
    # ------------------------------------------------------------------

    def _detect_inactive_clients(self):
        """Clients sans activité depuis 30 jours (crm.lead ou res.partner)."""
        today = fields.Date.today()
        threshold = fields.Date.subtract(today, days=30)
        domain = [
            ('type', '=', 'contact'),
            ('write_date', '<=', threshold),
        ]
        return self.env['res.partner'].search(domain, limit=20)

    def _detect_low_stock(self):
        """Produits sous le seuil de réapprovisionnement."""
        domain = [
            ('type', '=', 'product'),
            ('detailed_type', '=', 'product'),
        ]
        products = self.env['product.product'].search(domain)
        low_stock = products.filtered(
            lambda p: p.qty_available <= (p.reorder_min_qty or 0) and (p.reorder_min_qty or 0) > 0
        )
        return low_stock[:20]

    def _detect_stale_quotations(self):
        """Devis envoyés non relancés depuis 7 jours."""
        today = fields.Date.today()
        threshold = fields.Date.subtract(today, days=7)
        domain = [
            ('state', '=', 'sent'),
            ('write_date', '<=', threshold),
        ]
        return self.env['sale.order'].search(domain, limit=20)

    def _build_suggestion_prompt(self, record, scenario):
        """Build an IA prompt for a specific scenario."""
        context = record.ia_build_context() if hasattr(record, 'ia_build_context') else {}
        prompts = {
            'inactive_client': _(
                "Rédige un message de relance poli pour le client {partner_name} "
                "(dernière activité il y a plus de 30 jours). Propose nos services, "
                "demande si tout va bien. Ton professionnel et chaleureux. "
                "80 mots maximum. Signé : l'équipe commerciale."
            ).format(**{k: str(v) for k, v in context.items()}),
            'low_stock': _(
                "Rédige une alerte de réapprovisionnement pour le produit {product_name} "
                "(stock actuel : {qty_available}). Indique l'urgence et recommande "
                "une commande fournisseur. 60 mots maximum."
            ).format(**{k: str(v) for k, v in context.items()}),
            'stale_quote': _(
                "Rédige un e-mail de relance poli pour le devis {quotation_name} "
                "du client {partner_name}. Rappelle le montant, propose un appel "
                "pour répondre aux questions. Ton professionnel. 80 mots maximum."
            ).format(**{k: str(v) for k, v in context.items()}),
        }
        return prompts.get(scenario, '')

    @api.model
    def _cron_generate_suggestions(self):
        """Cron job — génère des suggestions proactives toutes les 4 heures."""
        self = self.sudo()
        provider = self.env['res.ia.provider'].get_default_provider()
        if not provider:
            _logger.info('IA cron: no active provider, skipping suggestions.')
            return

        created = 0

        # 1. Inactive clients
        for partner in self._detect_inactive_clients():
            try:
                prompt = self._build_suggestion_prompt(partner, 'inactive_client')
                if not prompt:
                    continue
                response = provider.call_api(
                    [{'role': 'user', 'content': prompt}],
                    context_odoo=partner.ia_build_context() if hasattr(partner, 'ia_build_context') else {},
                    log_vals={'res_model': 'res.partner', 'res_id': partner.id},
                )
                log = self.env['ia.message.log'].search([
                    ('res_model', '=', 'res.partner'),
                    ('res_id', '=', partner.id),
                ], limit=1, order='id desc')
                self.create({
                    'res_model': 'res.partner',
                    'res_id': partner.id,
                    'suggestion_type': 'followup',
                    'message': response,
                    'priority': '0',
                    'assigned_to': partner.user_id.id or self.env.user.id,
                    'due_date': fields.Date.add(fields.Date.today(), days=3),
                    'log_id': log.id if log else False,
                })
                created += 1
            except Exception:
                _logger.exception('IA cron: failed suggesting client %s', partner.display_name)

        # 2. Low stock
        for product in self._detect_low_stock():
            try:
                prompt = self._build_suggestion_prompt(product, 'low_stock')
                if not prompt:
                    continue
                response = provider.call_api(
                    [{'role': 'user', 'content': prompt}],
                    context_odoo=product.ia_build_context() if hasattr(product, 'ia_build_context') else {},
                    log_vals={'res_model': 'product.product', 'res_id': product.id},
                )
                log = self.env['ia.message.log'].search([
                    ('res_model', '=', 'product.product'),
                    ('res_id', '=', product.id),
                ], limit=1, order='id desc')
                self.create({
                    'res_model': 'product.product',
                    'res_id': product.id,
                    'suggestion_type': 'restock',
                    'message': response,
                    'priority': '1',
                    'due_date': fields.Date.add(fields.Date.today(), days=2),
                    'log_id': log.id if log else False,
                })
                created += 1
            except Exception:
                _logger.exception('IA cron: failed suggesting product %s', product.display_name)

        # 3. Stale quotations
        for order in self._detect_stale_quotations():
            try:
                prompt = self._build_suggestion_prompt(order, 'stale_quote')
                if not prompt:
                    continue
                response = provider.call_api(
                    [{'role': 'user', 'content': prompt}],
                    context_odoo=order.ia_build_context() if hasattr(order, 'ia_build_context') else {},
                    log_vals={'res_model': 'sale.order', 'res_id': order.id},
                )
                log = self.env['ia.message.log'].search([
                    ('res_model', '=', 'sale.order'),
                    ('res_id', '=', order.id),
                ], limit=1, order='id desc')
                self.create({
                    'res_model': 'sale.order',
                    'res_id': order.id,
                    'suggestion_type': 'followup',
                    'message': response,
                    'priority': '1',
                    'assigned_to': order.user_id.id or self.env.user.id,
                    'due_date': fields.Date.add(fields.Date.today(), days=5),
                    'log_id': log.id if log else False,
                })
                created += 1
            except Exception:
                _logger.exception('IA cron: failed suggesting order %s', order.display_name)

        if created:
            _logger.info('IA cron: %s proactive suggestions generated.', created)
        else:
            _logger.info('IA cron: no actionable suggestions found.')
