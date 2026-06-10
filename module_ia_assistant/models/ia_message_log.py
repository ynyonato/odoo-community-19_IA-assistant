# -*- coding: utf-8 -*-

from odoo import fields, models


class IaMessageLog(models.Model):
    _name = 'ia.message.log'
    _description = 'Journal des messages IA'
    _order = 'create_date desc'

    user_id = fields.Many2one('res.users', string='Utilisateur', index=True)
    provider_id = fields.Many2one('res.ia.provider', string='Fournisseur', ondelete='set null')
    res_model = fields.Char(string='Modèle source', index=True)
    res_id = fields.Integer(string='ID source', index=True)
    prompt_tokens = fields.Integer(string='Tokens prompt')
    completion_tokens = fields.Integer(string='Tokens complétion')
    total_tokens = fields.Integer(string='Tokens total')
    cost_usd = fields.Float(string='Coût (USD)', digits=(10, 6))
    response_time_ms = fields.Integer(string='Temps de réponse (ms)')
    status = fields.Selection(
        selection=[
            ('ok', 'OK'),
            ('error', 'Erreur'),
            ('quota', 'Quota dépassé'),
        ],
        string='Statut',
        default='ok',
        required=True,
    )
    error_message = fields.Text(string='Message d\'erreur')
    language_detected = fields.Char(string='Langue détectée')
