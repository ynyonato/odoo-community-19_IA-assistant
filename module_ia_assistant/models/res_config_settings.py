# -*- coding: utf-8 -*-

from odoo import api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    ia_default_provider_id = fields.Many2one(
        'res.ia.provider',
        string='Fournisseur IA par défaut',
        config_parameter='module_ia_assistant.default_provider_id',
    )
    ia_default_quota = fields.Integer(
        string='Quota global par défaut (tokens)',
        default=50000,
        config_parameter='module_ia_assistant.default_quota',
    )
    ia_default_language = fields.Selection(
        selection=[
            ('fr', 'Français'),
            ('ew', 'Éwé'),
            ('kbp', 'Kabiyè'),
            ('auto', 'Auto-détection'),
        ],
        string='Langue IA par défaut',
        default='fr',
        config_parameter='module_ia_assistant.default_language',
    )
    ia_enabled_model_ids = fields.Many2many(
        'ir.model',
        'ia_config_settings_model_rel',
        'config_id',
        'model_id',
        string='Modèles Odoo activés pour l\'IA',
        domain=[('field_id.name', '=', 'message_ids')],
    )
    ia_whatsapp_enabled = fields.Boolean(
        string='Activer le chatbot WhatsApp',
        config_parameter='module_ia_assistant.whatsapp_enabled',
    )
    ia_whatsapp_verify_token = fields.Char(
        string='Token de vérification webhook',
        config_parameter='module_ia_assistant.whatsapp_verify_token',
    )
    ia_whatsapp_phone_id = fields.Char(
        string='WhatsApp Phone Number ID',
        config_parameter='module_ia_assistant.whatsapp_phone_id',
    )
    ia_whatsapp_token = fields.Char(
        string='Token d\'accès WhatsApp',
        config_parameter='module_ia_assistant.whatsapp_token',
    )
    ia_whatsapp_app_secret = fields.Char(
        string='App Secret (HMAC)',
        config_parameter='module_ia_assistant.whatsapp_app_secret',
    )
    ia_whatsapp_webhook_url = fields.Char(
        string='URL du webhook',
        compute='_compute_ia_whatsapp_webhook_url',
    )

    @api.model
    def get_values(self):
        res = super().get_values()
        icp = self.env['ir.config_parameter'].sudo()
        model_names = icp.get_param('module_ia_assistant.enabled_models', '')
        if model_names:
            models = self.env['ir.model'].search([
                ('model', 'in', [m.strip() for m in model_names.split(',') if m.strip()])
            ])
            res['ia_enabled_model_ids'] = [(6, 0, models.ids)]
        return res

    def set_values(self):
        super().set_values()
        icp = self.env['ir.config_parameter'].sudo()
        model_names = ','.join(self.ia_enabled_model_ids.mapped('model'))
        icp.set_param('module_ia_assistant.enabled_models', model_names)

    @api.model
    def ia_is_model_enabled(self, model_name):
        icp = self.env['ir.config_parameter'].sudo()
        enabled = icp.get_param('module_ia_assistant.enabled_models', '')
        if not enabled:
            return False
        return model_name in [m.strip() for m in enabled.split(',') if m.strip()]

    def _compute_ia_whatsapp_webhook_url(self):
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        for rec in self:
            rec.ia_whatsapp_webhook_url = '%s/ia/whatsapp/webhook' % base_url.rstrip('/') if base_url else ''
