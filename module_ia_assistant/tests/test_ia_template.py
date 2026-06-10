# -*- coding: utf-8 -*-

from odoo.tests.common import TransactionCase


class TestIaTemplate(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Template = cls.env['ia.prompt.template']
        cls.template = cls.Template.create({
            'name': 'Test Template',
            'template_type': 'email',
            'language': 'fr',
            'prompt_body': 'Bonjour {partner_name}, votre devis {name} est prêt.',
        })

    def test_render_with_variables(self):
        rendered = self.template.render({
            'partner_name': 'Jean Dupont',
            'name': 'DEV2024-001',
        })
        self.assertIn('Jean Dupont', rendered)
        self.assertIn('DEV2024-001', rendered)

    def test_render_removes_unused_variables(self):
        rendered = self.template.render({'partner_name': 'Jean'})
        self.assertIn('Jean', rendered)
        self.assertNotIn('{name}', rendered)

    def test_get_templates_for_language(self):
        fr_templates = self.Template.get_templates_for_language('fr')
        self.assertIn(self.template, fr_templates)
        # 'auto' should also return templates
        auto_templates = self.Template.get_templates_for_language('auto')
        self.assertIn(self.template, auto_templates)

    def test_action_use_template(self):
        old_count = self.template.usage_count
        self.template.action_use_template()
        self.assertEqual(self.template.usage_count, old_count + 1)

    def test_get_templates_for_unknown_language(self):
        # Falls back to 'fr' and 'auto'
        es_templates = self.Template.get_templates_for_language('es')
        self.assertIn(self.template, es_templates)
