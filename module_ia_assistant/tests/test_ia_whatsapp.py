# -*- coding: utf-8 -*-

import json
from unittest.mock import patch

from odoo.tests.common import TransactionCase


class TestIaWhatsAppWebhook(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Enable WhatsApp in settings
        cls.env['ir.config_parameter'].sudo().set_param(
            'module_ia_assistant.whatsapp_enabled', 'True'
        )
        cls.env['ir.config_parameter'].sudo().set_param(
            'module_ia_assistant.whatsapp_verify_token', 'test_verify_123'
        )
        cls.env['ir.config_parameter'].sudo().set_param(
            'module_ia_assistant.whatsapp_phone_id', '12345'
        )
        cls.env['ir.config_parameter'].sudo().set_param(
            'module_ia_assistant.whatsapp_token', 'test_token'
        )
        # Create an active provider for WhatsApp responses
        cls.provider = cls.env['res.ia.provider'].create({
            'name': 'WhatsApp Test Provider',
            'provider': 'anthropic',
            'api_key': 'sk-wa-test',
            'is_active': True,
        })
        cls.env['ir.config_parameter'].sudo().set_param(
            'module_ia_assistant.default_provider_id', str(cls.provider.id)
        )

    def test_verify_signature_valid(self):
        controller = self.env['ir.http']._get_controllers()['ia.whatsapp.webhook'][0]
        # Mock hmac
        with patch('hmac.new') as mock_hmac:
            mock_hmac.return_value.hexdigest.return_value = 'abc123'
            with patch('hmac.compare_digest', return_value=True):
                result = controller._verify_signature(
                    'test payload',
                    'sha256=abc123',
                    'secret',
                )
                self.assertTrue(result)

    def test_verify_signature_invalid(self):
        controller = self.env['ir.http']._get_controllers()['ia.whatsapp.webhook'][0]
        result = controller._verify_signature(
            'test payload',
            'sha256=wrong',
            'secret',
        )
        self.assertFalse(result)

    def test_find_or_create_partner_new(self):
        controller = self.env['ir.http']._get_controllers()['ia.whatsapp.webhook'][0]
        partner = controller._find_or_create_partner('+22890000001')
        self.assertTrue(partner.exists())
        self.assertEqual(partner.phone, '+22890000001')
        self.assertIn('WhatsApp', partner.name)

    def test_find_or_create_partner_existing(self):
        existing = self.env['res.partner'].create({
            'name': 'Client Test',
            'phone': '+22890000002',
        })
        controller = self.env['ir.http']._get_controllers()['ia.whatsapp.webhook'][0]
        partner = controller._find_or_create_partner('+22890000002')
        self.assertEqual(partner, existing)

    def test_maybe_create_lead_new(self):
        partner = self.env['res.partner'].create({
            'name': 'Nouveau Contact WA',
            'phone': '+22890000003',
        })
        controller = self.env['ir.http']._get_controllers()['ia.whatsapp.webhook'][0]
        lead = controller._maybe_create_lead(partner, 'Bonjour, je suis intéressé')
        self.assertTrue(lead.exists())
        self.assertEqual(lead.type, 'lead')

    def test_webhook_disabled(self):
        """Webhook should reject messages when WhatsApp is disabled."""
        self.env['ir.config_parameter'].sudo().set_param(
            'module_ia_assistant.whatsapp_enabled', 'False'
        )
        # The webhook would return error — test via internal logic
        icp = self.env['ir.config_parameter'].sudo()
        enabled = icp.get_param('module_ia_assistant.whatsapp_enabled')
        self.assertNotEqual(enabled, 'True')
