# -*- coding: utf-8 -*-

from odoo import fields, models


class IaToolExecution(models.Model):
    _name = 'ia.tool.execution'
    _description = 'Exécution d\'outil IA'
    _order = 'create_date desc'

    user_id = fields.Many2one('res.users', string='Utilisateur', required=True)
    tool_name = fields.Char(string='Outil', required=True)
    arguments = fields.Text(string='Arguments (JSON)')
    result = fields.Text(string='Résultat (JSON)')
    status = fields.Selection([
        ('success', 'Succès'),
        ('error', 'Erreur'),
    ], string='Statut', default='success')
    error_message = fields.Char(string='Message d\'erreur')
    message_log_id = fields.Many2one(
        'ia.message.log', string='Log message IA',
        help='Log du message IA qui a déclenché cet outil',
    )
