# -*- coding: utf-8 -*-

from unittest.mock import MagicMock, patch

from odoo.tests.common import TransactionCase
from odoo.exceptions import UserError

class TestIaProvider(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Provider = cls.env['res.ia.provider']
        cls.provider = cls.Provider.create({
            'name': 'Test Anthropic',
            'provider': 'anthropic',
            'api_key': 'sk-test-key-anthropic',
            'model_name': 'claude-sonnet-4-20250514',
            'is_active': True,
        })

    def test_api_key_encryption_at_rest(self):
        stored = self.provider.api_key
        self.assertTrue(stored.startswith('ia_enc:'))

    def test_onchange_provider_sets_defaults(self):
        provider = self.Provider.new({'provider': 'deepseek'})
        provider._onchange_provider()
        self.assertEqual(provider.model_name, 'deepseek-chat')

    def test_estimate_cost(self):
        cost = self.provider._estimate_cost(1000, 500)
        self.assertGreater(cost, 0)

    @patch('odoo.addons.module_ia_assistant.models.ia_provider.ResIaProvider._call_anthropic')
    def test_call_api_success(self, mock_call):
        mock_call.return_value = {
            'text': 'Bonjour !',
            'prompt_tokens': 10,
            'completion_tokens': 5,
            'total_tokens': 15,
        }
        result = self.provider.call_api(
            [{'role': 'user', 'content': 'Dis bonjour'}],
            context_odoo={'partner': 'Test'},
            log_vals={'res_model': 'res.partner', 'res_id': 1},
        )
        self.assertEqual(result, 'Bonjour !')
        log = self.env['ia.message.log'].search([
            ('provider_id', '=', self.provider.id),
        ], limit=1, order='id desc')
        self.assertEqual(log.status, 'ok')
        self.assertEqual(log.total_tokens, 15)

    @patch('odoo.addons.module_ia_assistant.models.ia_provider.ResIaProvider._call_anthropic')
    def test_call_api_inactive_provider(self, mock_call):
        self.provider.is_active = False
        with self.assertRaises(UserError):
            self.provider.call_api([{'role': 'user', 'content': 'test'}])
        mock_call.assert_not_called()

    def test_get_default_provider(self):
        self.env['ir.config_parameter'].sudo().set_param(
            'module_ia_assistant.default_provider_id', str(self.provider.id)
        )
        default = self.Provider.get_default_provider()
        self.assertEqual(default, self.provider)
