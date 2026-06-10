# -*- coding: utf-8 -*-

from unittest.mock import patch

from odoo.tests.common import TransactionCase
from odoo.exceptions import UserError


class TestIaSuggestion(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Suggestion = cls.env['ia.suggestion']
        cls.suggestion = cls.Suggestion.create({
            'res_model': 'res.partner',
            'res_id': cls.env.user.partner_id.id,
            'suggestion_type': 'followup',
            'message': 'Test relance client — message généré par IA.',
            'priority': '1',
            'state': 'pending',
            'assigned_to': cls.env.user.id,
        })

    def test_create_suggestion(self):
        self.assertTrue(self.suggestion.exists())
        self.assertEqual(self.suggestion.state, 'pending')
        self.assertEqual(self.suggestion.suggestion_type, 'followup')

    def test_action_dismiss(self):
        self.suggestion.action_dismiss()
        self.assertEqual(self.suggestion.state, 'dismissed')

    def test_action_reopen(self):
        self.suggestion.action_dismiss()
        self.suggestion.action_reopen()
        self.assertEqual(self.suggestion.state, 'pending')

    def test_action_apply_posts_to_chatter(self):
        partner = self.env.user.partner_id
        old_msgs = partner.message_ids.ids
        self.suggestion.action_apply()
        self.assertEqual(self.suggestion.state, 'done')
        # A note should have been posted
        new_msgs = partner.message_ids - self.env['mail.message'].browse(old_msgs)
        self.assertTrue(new_msgs)
        self.assertIn('Test relance client', new_msgs[-1].body)

    def test_res_display_name(self):
        name = self.suggestion.res_display_name
        self.assertTrue(name)  # should be the partner display_name

    @patch('odoo.addons.module_ia_assistant.models.ia_suggestion.IaSuggestion._detect_inactive_clients')
    @patch('odoo.addons.module_ia_assistant.models.ia_suggestion.IaSuggestion._detect_low_stock')
    @patch('odoo.addons.module_ia_assistant.models.ia_suggestion.IaSuggestion._detect_stale_quotations')
    @patch('odoo.addons.module_ia_assistant.models.ia_provider.ResIaProvider.call_api')
    def test_cron_generate_suggestions(self, mock_call_api, mock_stale, mock_low, mock_inactive):
        # Setup a provider for the cron
        provider = self.env['res.ia.provider'].create({
            'name': 'Test Cron Provider',
            'provider': 'anthropic',
            'api_key': 'sk-test-cron',
            'is_active': True,
        })
        self.env['ir.config_parameter'].sudo().set_param(
            'module_ia_assistant.default_provider_id', str(provider.id)
        )

        mock_call_api.return_value = 'Réponse mockée du cron.'
        mock_inactive.return_value = self.env.user.partner_id
        mock_low.return_value = self.env['product.product']
        mock_stale.return_value = self.env['sale.order']

        # Should not raise
        self.Suggestion._cron_generate_suggestions()
        suggestions = self.Suggestion.search([
            ('res_model', '=', 'res.partner'),
            ('suggestion_type', '=', 'followup'),
        ])
        self.assertTrue(suggestions)
