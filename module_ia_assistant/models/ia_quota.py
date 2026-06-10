# -*- coding: utf-8 -*-

import logging
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class ResIaQuota(models.Model):
    _name = 'res.ia.quota'
    _description = 'Quota IA utilisateur'
    _order = 'user_id'

    user_id = fields.Many2one(
        'res.users',
        string='Utilisateur',
        required=True,
        ondelete='cascade',
        index=True,
    )
    department_id = fields.Many2one(
        'hr.department',
        string='Département',
        related='user_id.employee_id.department_id',
        store=True,
        readonly=True,
    )
    tokens_used = fields.Integer(string='Tokens utilisés', default=0, readonly=True)
    tokens_limit = fields.Integer(string='Limite de tokens', default=50000)
    period = fields.Selection(
        selection=[
            ('daily', 'Jour'),
            ('weekly', 'Semaine'),
            ('monthly', 'Mois'),
        ],
        string='Période',
        default='monthly',
        required=True,
    )
    reset_date = fields.Date(string='Prochaine réinitialisation')
    is_blocked = fields.Boolean(
        string='Quota dépassé',
        compute='_compute_is_blocked',
        store=True,
    )
    tokens_remaining = fields.Integer(
        string='Tokens restants',
        compute='_compute_tokens_remaining',
    )

    _user_unique = models.Constraint(
        'UNIQUE(user_id)',
        'Un seul quota IA par utilisateur.',
    )

    @api.depends('tokens_used', 'tokens_limit')
    def _compute_is_blocked(self):
        for rec in self:
            rec.is_blocked = rec.tokens_used >= rec.tokens_limit

    @api.depends('tokens_used', 'tokens_limit', 'is_blocked')
    def _compute_tokens_remaining(self):
        for rec in self:
            rec.tokens_remaining = max(rec.tokens_limit - rec.tokens_used, 0)

    @api.model
    def _default_tokens_limit(self):
        param = self.env['ir.config_parameter'].sudo().get_param(
            'module_ia_assistant.default_quota', '50000'
        )
        try:
            return int(param)
        except (TypeError, ValueError):
            return 50000

    @api.model
    def _next_reset_date(self, period, from_date=None):
        base = from_date or date.today()
        if period == 'daily':
            return base + timedelta(days=1)
        if period == 'weekly':
            return base + timedelta(days=7)
        return base + relativedelta(months=1)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('tokens_limit'):
                vals['tokens_limit'] = self._default_tokens_limit()
            if not vals.get('reset_date'):
                period = vals.get('period', 'monthly')
                vals['reset_date'] = self._next_reset_date(period)
        return super().create(vals_list)

    def reset_if_due(self):
        today = date.today()
        for rec in self:
            if rec.reset_date and rec.reset_date <= today:
                rec.write({
                    'tokens_used': 0,
                    'reset_date': rec._next_reset_date(rec.period, today),
                })
                _logger.info('IA quota reset for user %s', rec.user_id.login)

    def increment(self, tokens):
        self.ensure_one()
        self.reset_if_due()
        if self.tokens_used + tokens > self.tokens_limit:
            raise ValidationError(
                _('Quota IA dépassé (%s / %s tokens). Contactez votre administrateur.')
                % (self.tokens_used, self.tokens_limit)
            )
        self.tokens_used += tokens

    @api.model
    def get_or_create_for_user(self, user=None):
        user = user or self.env.user
        quota = self.search([('user_id', '=', user.id)], limit=1)
        if not quota:
            quota = self.create({'user_id': user.id})
        else:
            quota.reset_if_due()
        return quota

    @api.model
    def check_and_increment(self, user, tokens):
        quota = self.get_or_create_for_user(user)
        if quota.tokens_used + tokens > quota.tokens_limit and quota.is_blocked:
            return False
        if quota.tokens_used >= quota.tokens_limit:
            return False
        quota.increment(tokens)
        return True
