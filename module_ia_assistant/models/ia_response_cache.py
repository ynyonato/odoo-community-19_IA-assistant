# -*- coding: utf-8 -*-

import hashlib
import json
import logging
import time

from odoo import api, fields, models, _

_logger = logging.getLogger(__name__)

CACHE_TTL_SEC = 3600  # 1 hour default


class IaResponseCache(models.Model):
    _name = 'ia.response.cache'
    _description = 'Cache des réponses IA'

    cache_key = fields.Char(string='Clé de cache', required=True, index=True)
    provider_id = fields.Many2one(
        'res.ia.provider',
        string='Fournisseur',
        ondelete='cascade',
    )
    res_model = fields.Char(string='Modèle source', index=True)
    res_id = fields.Integer(string='ID source', index=True)
    prompt_hash = fields.Char(string='Hash du prompt', index=True)
    response_text = fields.Text(string='Réponse')

    prompt_tokens = fields.Integer(string='Tokens prompt')
    completion_tokens = fields.Integer(string='Tokens complétion')
    total_tokens = fields.Integer(string='Tokens total')
    cost_usd = fields.Float(string='Coût (USD)', digits=(10, 6))
    response_time_ms = fields.Integer(string='Temps de réponse (ms)')
    cached_at = fields.Datetime(string='Mis en cache', default=fields.Datetime.now)
    hit_count = fields.Integer(string='Accès', default=1)

    _unique_cache_key = models.Constraint(
        'UNIQUE(cache_key)',
        'Une seule entrée de cache par clé.',
    )

    @api.model
    def _build_cache_key(self, provider_id, messages, context_odoo, res_model, res_id):
        """Build a deterministic cache key from the request parameters."""
        payload = {
            'provider_id': provider_id,
            'messages': messages,
            'context_odoo': context_odoo or {},
            'res_model': res_model or '',
            'res_id': res_id or 0,
        }
        raw = json.dumps(payload, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode('utf-8')).hexdigest()

    @api.model
    def get_cached(self, provider_id, messages, context_odoo, res_model, res_id):
        """Look up a cached response. Returns dict or None."""
        cache_key = self._build_cache_key(
            provider_id, messages, context_odoo, res_model, res_id
        )
        entry = self.sudo().search([
            ('cache_key', '=', cache_key),
        ], limit=1, order='cached_at desc')

        if not entry:
            return None

        age_sec = (fields.Datetime.now() - entry.cached_at).total_seconds()
        if age_sec > CACHE_TTL_SEC:
            # Expired — clean up
            entry.unlink()
            return None

        # Increment hit count
        entry.sudo().write({'hit_count': entry.hit_count + 1})
        _logger.debug('IA cache HIT for key=%s (hits=%s)', cache_key, entry.hit_count)

        return {
            'text': entry.response_text,
            'prompt_tokens': entry.prompt_tokens,
            'completion_tokens': entry.completion_tokens,
            'total_tokens': entry.total_tokens,
            'cost_usd': entry.cost_usd,
            'response_time_ms': entry.response_time_ms,
        }

    @api.model
    def put_cache(self, provider_id, messages, context_odoo, res_model, res_id, result):
        """Store a response in cache."""
        cache_key = self._build_cache_key(
            provider_id, messages, context_odoo, res_model, res_id
        )
        self.sudo().create({
            'cache_key': cache_key,
            'provider_id': provider_id,
            'res_model': res_model,
            'res_id': res_id,
            'response_text': result.get('text', ''),
            'prompt_tokens': result.get('prompt_tokens', 0),
            'completion_tokens': result.get('completion_tokens', 0),
            'total_tokens': result.get('total_tokens', 0),
            'cost_usd': result.get('cost_usd', 0),
            'response_time_ms': result.get('response_time_ms', 0),
            'cached_at': fields.Datetime.now(),
        })
        _logger.debug('IA cache PUT for key=%s', cache_key)

    @api.model
    def clear_expired(self):
        """Clean up expired cache entries. Can be called by cron."""
        threshold = fields.Datetime.subtract(fields.Datetime.now(), seconds=CACHE_TTL_SEC)
        expired = self.sudo().search([('cached_at', '<=', threshold)])
        count = len(expired)
        if count:
            expired.unlink()
            _logger.info('IA cache: cleared %s expired entries.', count)
        return count

    @api.model
    def clear_all(self):
        """Flush the entire cache."""
        count = self.sudo().search_count([])
        self.sudo().search([]).unlink()
        _logger.info('IA cache: flushed all %s entries.', count)
        return count
