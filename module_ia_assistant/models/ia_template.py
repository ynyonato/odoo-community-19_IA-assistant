# -*- coding: utf-8 -*-

import re

from odoo import api, fields, models, _


class IaPromptTemplate(models.Model):
    _name = 'ia.prompt.template'
    _description = 'Modèle de prompt IA'
    _order = 'template_type, language, name'

    name = fields.Char(string='Nom', required=True)
    template_type = fields.Selection(
        selection=[
            ('quotation', 'Devis'),
            ('email', 'E-mail client'),
            ('social', 'Réseaux sociaux'),
            ('report', 'Rapport'),
            ('custom', 'Personnalisé'),
        ],
        string='Type',
        required=True,
        default='custom',
    )
    language = fields.Selection(
        selection=[
            ('fr', 'Français'),
            ('ew', 'Éwé'),
            ('kbp', 'Kabiyè'),
            ('auto', 'Auto-détection'),
        ],
        string='Langue',
        default='fr',
        required=True,
    )
    prompt_body = fields.Text(string='Corps du prompt', required=True)
    is_default = fields.Boolean(string='Par défaut', default=False)
    usage_count = fields.Integer(string='Utilisations', readonly=True)

    def render(self, variables=None):
        """Substitute {variable} placeholders in prompt_body."""
        self.ensure_one()
        text = self.prompt_body or ''
        variables = variables or {}
        for key, value in variables.items():
            text = text.replace('{%s}' % key, str(value or ''))
        # Remove unreplaced placeholders
        text = re.sub(r'\{[a-zA-Z_]+\}', '', text)
        return text.strip()

    def action_use_template(self):
        self.ensure_one()
        self.sudo().write({'usage_count': self.usage_count + 1})

    @api.model
    def get_templates_for_language(self, language='auto'):
        domain = [('language', 'in', [language, 'auto', 'fr'])]
        return self.search(domain, order='is_default desc, usage_count desc')
