# -*- coding: utf-8 -*-
"""
Sales tools — quotations (sale.order) and products (product.product).
"""

from odoo import _

from .registry import register


# ---------------------------------------------------------------------------
# 7. create_quotation
# ---------------------------------------------------------------------------

register(
    name='create_quotation',
    description=_(
        'Crée un devis (bon de commande préliminaire) dans Odoo Community 19. '
        'Utilise cet outil quand l\'utilisateur demande de créer un devis pour un client.'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'contact_id': {
                'type': 'integer',
                'description': 'ID du contact client (obligatoire). '
                               'Utilise search_contacts d\'abord si tu ne connais pas l\'ID.',
            },
            'lines': {
                'type': 'array',
                'description': 'Lignes du devis. Chaque ligne doit avoir product_name et quantity.',
                'items': {
                    'type': 'object',
                    'properties': {
                        'product_name': {
                            'type': 'string',
                            'description': 'Nom du produit (sera recherché dans Odoo Community 19)',
                        },
                        'quantity': {
                            'type': 'number',
                            'description': 'Quantité',
                        },
                        'price_unit': {
                            'type': 'number',
                            'description': 'Prix unitaire (optionnel, sinon prix catalogue)',
                        },
                    },
                    'required': ['product_name', 'quantity'],
                },
            },
            'notes': {
                'type': 'string',
                'description': 'Notes ou conditions particulières du devis',
            },
        },
        'required': ['contact_id'],
    },
    execute=lambda env, **kw: _create_quotation(env, **kw),
)


def _create_quotation(env, contact_id, lines=None, notes=''):
    partner = env['res.partner'].sudo().browse(contact_id)
    if not partner.exists():
        return {'success': False, 'error': _('Contact ID %s introuvable.') % contact_id}

    vals = {
        'partner_id': contact_id,
        'note': notes,
    }

    order = env['sale.order'].sudo().create(vals)
    products_added = []

    if lines:
        for line in lines:
            product_name = line.get('product_name', '')
            quantity = line.get('quantity', 1)
            price_unit = line.get('price_unit', 0.0)

            # Search product
            product = env['product.product'].sudo().search([
                ('name', 'ilike', product_name),
            ], limit=1)

            if product:
                order_line_vals = {
                    'order_id': order.id,
                    'product_id': product.id,
                    'product_uom_qty': quantity,
                }
                if price_unit:
                    order_line_vals['price_unit'] = price_unit
                env['sale.order.line'].sudo().create(order_line_vals)
                products_added.append(product.display_name)
            else:
                # Create line with description only
                env['sale.order.line'].sudo().create({
                    'order_id': order.id,
                    'name': product_name,
                    'product_uom_qty': quantity,
                    'price_unit': price_unit or 0.0,
                })
                products_added.append('%s (non trouvé dans le catalogue)' % product_name)

    return {
        'success': True,
        'quotation_id': order.id,
        'quotation_name': order.name,
        'client': partner.display_name,
        'products_added': products_added,
        'total': order.amount_total,
        'message': _('Devis %s créé pour %s — %s produit(s) ajouté(s), total %s.') % (
            order.name, partner.display_name,
            len(products_added), order.amount_total),
    }


# ---------------------------------------------------------------------------
# 8. search_quotations
# ---------------------------------------------------------------------------

register(
    name='search_quotations',
    description=_(
        'Recherche des devis ou commandes dans Odoo Community 19. '
        'Utilise cet outil pour retrouver un devis par nom, client ou état.'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'query': {
                'type': 'string',
                'description': 'Texte de recherche (nom du devis, client...)',
            },
            'limit': {
                'type': 'integer',
                'description': 'Nombre maximum de résultats (défaut: 5)',
            },
        },
        'required': ['query'],
    },
    execute=lambda env, **kw: _search_quotations(env, **kw),
)


def _search_quotations(env, query, limit=5):
    domain = [
        '|',
        ('name', 'ilike', query),
        ('partner_id.name', 'ilike', query),
    ]
    orders = env['sale.order'].sudo().search(domain, limit=limit)
    results = [{
        'id': o.id,
        'name': o.name,
        'client': o.partner_id.display_name,
        'state': o.state,
        'amount_total': o.amount_total,
        'date_order': str(o.date_order) if o.date_order else '',
    } for o in orders]

    if not results:
        return {'success': True, 'results': [], 'message': _('Aucun devis trouvé pour « %s ».') % query}

    return {
        'success': True,
        'results': results,
        'count': len(results),
        'message': _('%s devis trouvé(s) pour « %s ».') % (len(results), query),
    }


# ---------------------------------------------------------------------------
# 9. search_products
# ---------------------------------------------------------------------------

register(
    name='search_products',
    description=_(
        'Recherche des articles/produits dans le catalogue Odoo Community 19. '
        'Utilise cet outil pour vérifier la disponibilité, les prix ou les références '
        'd\'un produit.'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'query': {
                'type': 'string',
                'description': 'Nom ou référence du produit à rechercher',
            },
            'limit': {
                'type': 'integer',
                'description': 'Nombre maximum de résultats (défaut: 5)',
            },
        },
        'required': ['query'],
    },
    execute=lambda env, **kw: _search_products(env, **kw),
)


def _search_products(env, query, limit=5):
    domain = [
        '|',
        ('name', 'ilike', query),
        ('default_code', 'ilike', query),
    ]
    products = env['product.product'].sudo().search(domain, limit=limit)
    results = [{
        'id': p.id,
        'name': p.display_name,
        'code': p.default_code or '',
        'list_price': p.list_price,
        'qty_available': p.qty_available,
        'uom': p.uom_id.name if p.uom_id else '',
    } for p in products]

    if not results:
        return {'success': True, 'results': [], 'message': _('Aucun produit trouvé pour « %s ».') % query}

    return {
        'success': True,
        'results': results,
        'count': len(results),
        'message': _('%s produit(s) trouvé(s) pour « %s ».') % (len(results), query),
    }
