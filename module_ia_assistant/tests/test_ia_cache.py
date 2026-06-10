# -*- coding: utf-8 -*-

from unittest.mock import patch

from odoo.tests.common import TransactionCase


class TestIaResponseCache(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Cache = cls.env['ia.response.cache']
        cls.provider = cls.env['res.ia.provider'].create({
            'name': 'Test Cache Provider',
            'provider': 'anthropic',
            'api_key': 'sk-test-cache',
            'is_active': True,
        })

    def test_put_and_get_cache(self):
        self.Cache.put_cache(
            self.provider.id,
            [{'role': 'user', 'content': 'Hello'}],
            {'test': True},
            'res.partner',
            1,
            {'text': 'Bonjour!', 'prompt_tokens': 5, 'completion_tokens': 3,
             'total_tokens': 8, 'cost_usd': 0.0001, 'response_time_ms': 200},
        )
        cached = self.Cache.get_cached(
            self.provider.id,
            [{'role': 'user', 'content': 'Hello'}],
            {'test': True},
            'res.partner',
            1,
        )
        self.assertIsNotNone(cached)
        self.assertEqual(cached['text'], 'Bonjour!')
        self.assertEqual(cached['total_tokens'], 8)

    def test_cache_miss_on_different_input(self):
        self.Cache.put_cache(
            self.provider.id,
            [{'role': 'user', 'content': 'Hello'}],
            {},
            'res.partner',
            1,
            {'text': 'Bonjour!'},
        )
        cached = self.Cache.get_cached(
            self.provider.id,
            [{'role': 'user', 'content': 'Different'}],
            {},
            'res.partner',
            1,
        )
        self.assertIsNone(cached)

    def test_cache_key_unique(self):
        key1 = self.Cache._build_cache_key(
            self.provider.id, [{'role': 'user', 'content': 'A'}], {}, 'x', 1
        )
        key2 = self.Cache._build_cache_key(
            self.provider.id, [{'role': 'user', 'content': 'B'}], {}, 'x', 1
        )
        self.assertNotEqual(key1, key2)

    def test_clear_all(self):
        self.Cache.put_cache(
            self.provider.id, [{'role': 'user', 'content': 'X'}], {},
            'model', 1, {'text': 'Y'}
        )
        count = self.Cache.clear_all()
        self.assertGreater(count, 0)
        cached = self.Cache.get_cached(
            self.provider.id, [{'role': 'user', 'content': 'X'}], {},
            'model', 1
        )
        self.assertIsNone(cached)

    def test_cache_hit_increments_counter(self):
        self.Cache.put_cache(
            self.provider.id, [{'role': 'user', 'content': 'Hit'}], {},
            'model', 1, {'text': 'Result'}
        )
        self.Cache.get_cached(
            self.provider.id, [{'role': 'user', 'content': 'Hit'}], {},
            'model', 1
        )
        entry = self.Cache.search([], limit=1)
        self.assertEqual(entry.hit_count, 2)  # 1 create + 1 hit
