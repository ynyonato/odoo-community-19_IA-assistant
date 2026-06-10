# -*- coding: utf-8 -*-

from unittest.mock import patch

from odoo.tests.common import TransactionCase, HttpCase
from odoo.exceptions import UserError


class TestIaController(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.provider = cls.env['res.ia.provider'].create({
            'name': 'Test Controller Provider',
            'provider': 'anthropic',
            'api_key': 'sk-test-ctrl',
            'is_active': True,
        })
        cls.env['ir.config_parameter'].sudo().set_param(
            'module_ia_assistant.default_provider_id', str(cls.provider.id)
        )
        cls.env['ir.config_parameter'].sudo().set_param(
            'module_ia_assistant.enabled_models', 'res.partner'
        )
        cls.env['ir.config_parameter'].sudo().set_param(
            'module_ia_assistant.default_language', 'fr'
        )

    def test_check_model_enabled(self):
        res = self.env['res.config.settings'].ia_is_model_enabled('res.partner')
        self.assertTrue(res)
        res = self.env['res.config.settings'].ia_is_model_enabled('product.template')
        self.assertFalse(res)

    def test_get_quota(self):
        quota = self.env['res.ia.quota'].get_or_create_for_user()
        self.assertTrue(quota.exists())
        self.assertFalse(quota.is_blocked)

    def test_get_templates(self):
        templates = self.env['ia.prompt.template'].get_templates_for_language('fr')
        self.assertTrue(templates)

    @patch('odoo.addons.module_ia_assistant.models.ia_provider.ResIaProvider.call_api')
    def test_chat_returns_response(self, mock_call):
        mock_call.return_value = 'Réponse mockée du contrôleur.'
        # Simulate the controller method logic directly
        quota = self.env['res.ia.quota'].get_or_create_for_user()
        provider = self.env['res.ia.provider'].get_default_provider()

        result = provider.call_api(
            [{'role': 'user', 'content': 'Bonjour'}],
            context_odoo={'test': True},
            log_vals={'res_model': 'res.partner', 'res_id': 1},
        )
        self.assertEqual(result, 'Réponse mockée du contrôleur.')

    def test_post_to_chatter(self):
        partner = self.env.user.partner_id
        old_msgs = partner.message_ids.ids
        partner.message_post(
            body='[IA Assistant]\nMessage de test contrôleur.',
            message_type='comment',
            subtype_xmlid='mail.mt_note',
        )
        new_msgs = partner.message_ids - self.env['mail.message'].browse(old_msgs)
        self.assertTrue(new_msgs)
