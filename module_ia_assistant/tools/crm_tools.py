# -*- coding: utf-8 -*-
"""
CRM tools — contact (res.partner) and lead (crm.lead) operations.
"""

from odoo import _

from .registry import register


# ---------------------------------------------------------------------------
# 1. create_contact
# ---------------------------------------------------------------------------

register(
    name='create_contact',
    description=_(
        'Crée un nouveau contact (client, prospect, fournisseur) dans Odoo Community 19. '
        'Utilise cet outil quand l\'utilisateur demande de créer ou d\'ajouter une '
        'personne ou une entreprise dans la base.'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'name': {
                'type': 'string',
                'description': 'Nom complet du contact (obligatoire)',
            },
            'phone': {
                'type': 'string',
                'description': 'Numéro de téléphone (ex: +22890000001)',
            },
            'email': {
                'type': 'string',
                'description': 'Adresse email',
            },
            'company_name': {
                'type': 'string',
                'description': 'Nom de la société/entreprise',
            },
            'is_company': {
                'type': 'boolean',
                'description': 'True si c\'est une entreprise, False pour un individu',
            },
            'street': {
                'type': 'string',
                'description': 'Adresse postale',
            },
            'city': {
                'type': 'string',
                'description': 'Ville',
            },
            'comment': {
                'type': 'string',
                'description': 'Notes ou commentaires sur le contact',
            },
        },
        'required': ['name'],
    },
    execute=lambda env, **kw: _create_contact(env, **kw),
)


def _create_contact(env, name, phone='', email='', company_name='',
                    is_company=False, street='', city='', comment=''):
    partner = env['res.partner'].sudo().create({
        'name': name,
        'phone': phone,
        'email': email,
        'company_name': company_name,
        'is_company': is_company,
        'street': street,
        'city': city,
        'comment': comment,
    })
    return {
        'success': True,
        'contact_id': partner.id,
        'contact_name': partner.display_name,
        'message': _('Contact « %s » créé avec succès (ID %s).') % (partner.display_name, partner.id),
    }


# ---------------------------------------------------------------------------
# 2. search_contacts
# ---------------------------------------------------------------------------

register(
    name='search_contacts',
    description=_(
        'Recherche des contacts dans Odoo Community 19 par nom, téléphone, email ou ville. '
        'Utilise cet outil quand l\'utilisateur demande de trouver ou chercher '
        'un contact existant.'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'query': {
                'type': 'string',
                'description': 'Texte de recherche (nom, téléphone, email...)',
            },
            'limit': {
                'type': 'integer',
                'description': 'Nombre maximum de résultats (défaut: 5)',
            },
        },
        'required': ['query'],
    },
    execute=lambda env, **kw: _search_contacts(env, **kw),
)


def _search_contacts(env, query, limit=5):
    domain = [
        '|', '|', '|',
        ('name', 'ilike', query),
        ('phone', 'ilike', query),
        ('email', 'ilike', query),
        ('city', 'ilike', query),
    ]
    partners = env['res.partner'].sudo().search(domain, limit=limit)
    results = [{
        'id': p.id,
        'name': p.display_name,
        'phone': p.phone or '',
        'email': p.email or '',
        'city': p.city or '',
        'is_company': p.is_company,
    } for p in partners]

    if not results:
        return {'success': True, 'results': [], 'message': _('Aucun contact trouvé pour « %s ».') % query}

    return {
        'success': True,
        'results': results,
        'count': len(results),
        'message': _('%s contact(s) trouvé(s) pour « %s ».') % (len(results), query),
    }


# ---------------------------------------------------------------------------
# 3. update_contact
# ---------------------------------------------------------------------------

register(
    name='update_contact',
    description=_(
        'Met à jour les informations d\'un contact existant. '
        'L\'ID du contact est obligatoire — utilise d\'abord search_contacts '
        'pour trouver le bon ID si tu ne le connais pas.'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'contact_id': {
                'type': 'integer',
                'description': 'ID Odoo Community 19 du contact à modifier (obligatoire)',
            },
            'name': {
                'type': 'string',
                'description': 'Nouveau nom',
            },
            'phone': {
                'type': 'string',
                'description': 'Nouveau téléphone',
            },
            'email': {
                'type': 'string',
                'description': 'Nouvel email',
            },
            'comment': {
                'type': 'string',
                'description': 'Nouvelles notes',
            },
        },
        'required': ['contact_id'],
    },
    execute=lambda env, **kw: _update_contact(env, **kw),
)


def _update_contact(env, contact_id, **kwargs):
    partner = env['res.partner'].sudo().browse(contact_id)
    if not partner.exists():
        return {'success': False, 'error': _('Contact ID %s introuvable.') % contact_id}

    # Only keep non-empty values
    vals = {k: v for k, v in kwargs.items() if v and k in ('name', 'phone', 'email', 'comment')}
    if not vals:
        return {'success': False, 'error': _('Aucune valeur à mettre à jour.')}

    partner.write(vals)
    return {
        'success': True,
        'contact_id': partner.id,
        'contact_name': partner.display_name,
        'updated_fields': list(vals.keys()),
        'message': _('Contact « %s » mis à jour. Champs modifiés : %s.') % (
            partner.display_name, ', '.join(vals.keys())),
    }


# ---------------------------------------------------------------------------
# 4. create_lead
# ---------------------------------------------------------------------------

register(
    name='create_lead',
    description=_(
        'Crée une nouvelle piste ou opportunité commerciale (crm.lead) dans Odoo Community 19. '
        'Utilise cet outil quand l\'utilisateur signale un nouveau prospect, une demande '
        'commerciale ou une opportunité.'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'name': {
                'type': 'string',
                'description': 'Titre ou nom de la piste/opportunité (obligatoire)',
            },
            'contact_id': {
                'type': 'integer',
                'description': 'ID du contact (res.partner) associé',
            },
            'contact_name': {
                'type': 'string',
                'description': 'Nom du contact si pas encore créé dans Odoo Community 19',
            },
            'email_from': {
                'type': 'string',
                'description': 'Email du contact',
            },
            'phone': {
                'type': 'string',
                'description': 'Téléphone du contact',
            },
            'description': {
                'type': 'string',
                'description': 'Description ou notes sur la piste',
            },
            'expected_revenue': {
                'type': 'number',
                'description': 'Revenu estimé (montant)',
            },
        },
        'required': ['name'],
    },
    execute=lambda env, **kw: _create_lead(env, **kw),
)


def _create_lead(env, name, contact_id=0, contact_name='', email_from='',
                 phone='', description='', expected_revenue=0.0):
    vals = {
        'name': name,
        'type': 'lead',
        'description': description,
    }
    if contact_id:
        partner = env['res.partner'].sudo().browse(contact_id)
        if partner.exists():
            vals['partner_id'] = contact_id
            if not email_from:
                vals['email_from'] = partner.email or ''
            if not phone:
                vals['phone'] = partner.phone or ''
    if contact_name:
        vals['contact_name'] = contact_name
    if email_from:
        vals['email_from'] = email_from
    if phone:
        vals['phone'] = phone
    if expected_revenue:
        vals['expected_revenue'] = expected_revenue

    lead = env['crm.lead'].sudo().create(vals)
    return {
        'success': True,
        'lead_id': lead.id,
        'lead_name': lead.name,
        'message': _('Piste « %s » créée avec succès (ID %s).') % (lead.name, lead.id),
    }


# ---------------------------------------------------------------------------
# 5. search_leads
# ---------------------------------------------------------------------------

register(
    name='search_leads',
    description=_(
        'Recherche des pistes/opportunités CRM dans Odoo Community 19. '
        'Utilise cet outil pour retrouver une piste existante par nom, contact ou étape.'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'query': {
                'type': 'string',
                'description': 'Texte de recherche (nom de la piste, contact...)',
            },
            'limit': {
                'type': 'integer',
                'description': 'Nombre maximum de résultats (défaut: 5)',
            },
        },
        'required': ['query'],
    },
    execute=lambda env, **kw: _search_leads(env, **kw),
)


def _search_leads(env, query, limit=5):
    domain = [
        '|', '|',
        ('name', 'ilike', query),
        ('contact_name', 'ilike', query),
        ('email_from', 'ilike', query),
    ]
    leads = env['crm.lead'].sudo().search(domain, limit=limit)
    results = [{
        'id': l.id,
        'name': l.name,
        'stage': l.stage_id.name if l.stage_id else '',
        'contact_name': l.contact_name or '',
        'email_from': l.email_from or '',
        'expected_revenue': l.expected_revenue or 0.0,
        'type': l.type,
    } for l in leads]

    if not results:
        return {'success': True, 'results': [], 'message': _('Aucune piste trouvée pour « %s ».') % query}

    return {
        'success': True,
        'results': results,
        'count': len(results),
        'message': _('%s piste(s) trouvée(s) pour « %s ».') % (len(results), query),
    }


# ---------------------------------------------------------------------------
# 6. update_lead_stage
# ---------------------------------------------------------------------------

register(
    name='update_lead_stage',
    description=_(
        'Change l\'étape d\'une piste/opportunité CRM (ex: Nouveau → Qualifié → Gagné). '
        'Utilise cet outil quand l\'utilisateur demande de faire avancer ou de qualifier '
        'une piste.'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'lead_id': {
                'type': 'integer',
                'description': 'ID de la piste à modifier (obligatoire)',
            },
            'stage_name': {
                'type': 'string',
                'description': 'Nom de la nouvelle étape (ex: Qualifié, Proposition, Gagné, Perdu). '
                               'Cherche une correspondance approximative.',
            },
        },
        'required': ['lead_id', 'stage_name'],
    },
    execute=lambda env, **kw: _update_lead_stage(env, **kw),
)


def _update_lead_stage(env, lead_id, stage_name):
    lead = env['crm.lead'].sudo().browse(lead_id)
    if not lead.exists():
        return {'success': False, 'error': _('Piste ID %s introuvable.') % lead_id}

    stage = env['crm.stage'].sudo().search([
        ('name', 'ilike', stage_name),
    ], limit=1)
    if not stage:
        return {'success': False, 'error': _('Étape « %s » introuvable.') % stage_name}

    old_stage = lead.stage_id.name or 'N/A'
    lead.write({'stage_id': stage.id})
    return {
        'success': True,
        'lead_id': lead.id,
        'old_stage': old_stage,
        'new_stage': stage.name,
        'message': _('Piste « %s » : %s → %s.') % (lead.name, old_stage, stage.name),
    }
