# -*- coding: utf-8 -*-
"""
Stock tools — inventory checking.
"""

from odoo import _

from .registry import register


# ---------------------------------------------------------------------------
# 10. check_stock
# ---------------------------------------------------------------------------

register(
    name='check_stock',
    description=_(
        'Vérifie le stock disponible d\'un produit dans Odoo Community 19. '
        'Utilise cet outil quand l\'utilisateur demande si un produit est en stock, '
        'combien il en reste, ou la disponibilité d\'un article.'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'product_query': {
                'type': 'string',
                'description': 'Nom ou référence du produit dont tu veux vérifier le stock',
            },
            'location_query': {
                'type': 'string',
                'description': 'Nom de l\'entrepôt ou emplacement (optionnel, défaut: stock principal)',
            },
        },
        'required': ['product_query'],
    },
    execute=lambda env, **kw: _check_stock(env, **kw),
)


def _check_stock(env, product_query, location_query=''):
    product = env['product.product'].sudo().search([
        '|',
        ('name', 'ilike', product_query),
        ('default_code', 'ilike', product_query),
    ], limit=1)

    if not product:
        return {'success': False, 'error': _('Produit « %s » introuvable.') % product_query}

    # Determine location
    location = env['stock.location'].sudo().browse()
    if location_query:
        location = env['stock.location'].sudo().search([
            ('name', 'ilike', location_query),
            ('usage', 'in', ('internal', 'view')),
        ], limit=1)

    if not location:
        # Default: stock principal
        location = env['stock.location'].sudo().search([
            ('usage', '=', 'internal'),
            ('location_id', '!=', False),
        ], limit=1)

    # Get actual stock
    qty_available = product.with_context(location=location.id if location else False).qty_available

    return {
        'success': True,
        'product_id': product.id,
        'product_name': product.display_name,
        'product_code': product.default_code or '',
        'qty_available': qty_available,
        'uom': product.uom_id.name if product.uom_id else '',
        'location': location.display_name if location else 'Stock principal',
        'message': _('Stock de « %s » : %s %s %s à %s.') % (
            product.display_name, qty_available, product.uom_id.name if product.uom_id else '',
            _('disponible(s)'),
            location.display_name if location else _('Stock principal'),
        ),
    }
