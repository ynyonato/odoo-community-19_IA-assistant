# -*- coding: utf-8 -*-

from odoo.tests.common import TransactionCase
from odoo.exceptions import ValidationError


class TestIaQuota(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Quota = cls.env['res.ia.quota']
        cls.user = cls.env.user

    def test_get_or_create_for_user(self):
        quota = self.Quota.get_or_create_for_user(self.user)
        self.assertTrue(quota.exists())
        self.assertEqual(quota.user_id, self.user)

    def test_increment_and_block(self):
        quota = self.Quota.create({
            'user_id': self.user.id,
            'tokens_limit': 100,
            'tokens_used': 0,
        })
        quota.increment(40)
        self.assertEqual(quota.tokens_used, 40)
        self.assertFalse(quota.is_blocked)
        quota.increment(60)
        self.assertTrue(quota.is_blocked)

    def test_increment_raises_when_exceeded(self):
        quota = self.Quota.create({
            'user_id': self.env.ref('base.user_admin').id,
            'tokens_limit': 50,
            'tokens_used': 45,
        })
        with self.assertRaises(ValidationError):
            quota.increment(10)

    def test_tokens_remaining(self):
        quota = self.Quota.create({
            'user_id': self.user.id,
            'tokens_limit': 1000,
            'tokens_used': 300,
        })
        self.assertEqual(quota.tokens_remaining, 700)
