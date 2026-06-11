# -*- coding: utf-8 -*-

from odoo import fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    ia_enabled = fields.Boolean(
        string='Assistant IA activé',
        default=True,
        help='Décochez pour désactiver le bouton IA pour cet utilisateur.',
    )
