# -*- coding: utf-8 -*-
"""
Calendar tools — meetings and events (calendar.event).
"""

from odoo import _

from .registry import register


# ---------------------------------------------------------------------------
# 11. create_meeting
# ---------------------------------------------------------------------------

register(
    name='create_meeting',
    description=_(
        'Crée un rendez-vous ou un événement dans l\'agenda Odoo Community 19. '
        'Utilise cet outil quand l\'utilisateur demande de planifier ou programmer '
        'un rendez-vous avec un client.'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'name': {
                'type': 'string',
                'description': 'Titre ou objet du rendez-vous (obligatoire)',
            },
            'start_date': {
                'type': 'string',
                'description': 'Date et heure de début au format ISO (YYYY-MM-DD HH:MM). '
                               'Si seule la date est fournie, l\'heure par défaut sera 08:00.',
            },
            'duration_hours': {
                'type': 'number',
                'description': 'Durée en heures (défaut: 1.0)',
            },
            'contact_id': {
                'type': 'integer',
                'description': 'ID du contact participant. Utilise search_contacts d\'abord si nécessaire.',
            },
            'location': {
                'type': 'string',
                'description': 'Lieu du rendez-vous (physique ou virtuel)',
            },
            'description': {
                'type': 'string',
                'description': 'Description, ordre du jour ou notes du rendez-vous',
            },
        },
        'required': ['name', 'start_date'],
    },
    execute=lambda env, **kw: _create_meeting(env, **kw),
)


def _create_meeting(env, name, start_date, duration_hours=1.0, contact_id=0,
                    location='', description=''):
    # Parse start date
    start = start_date.strip()
    if 'T' in start:
        start = start.replace('T', ' ')
    # If no time provided, default 08:00
    if len(start.split(' ')) == 1:
        start = '%s 08:00:00' % start
    elif len(start.split(' ')[1].split(':')) == 1:
        start = '%s:00:00' % start
    elif len(start.split(' ')[1].split(':')) == 2:
        start = '%s:00' % start

    hours = float(duration_hours)
    # Compute stop
    from datetime import datetime, timedelta
    try:
        start_dt = datetime.strptime(start, '%Y-%m-%d %H:%M:%S')
    except ValueError:
        try:
            start_dt = datetime.strptime(start, '%Y-%m-%d')
            start_dt = start_dt.replace(hour=8)
            start = start_dt.strftime('%Y-%m-%d %H:%M:%S')
        except ValueError:
            return {'success': False, 'error': _('Format de date invalide. Utilise YYYY-MM-DD HH:MM.')}

    stop_dt = start_dt + timedelta(hours=hours)
    stop = stop_dt.strftime('%Y-%m-%d %H:%M:%S')

    vals = {
        'name': name,
        'start': start,
        'stop': stop,
        'location': location,
        'description': description,
    }

    if contact_id:
        partner = env['res.partner'].sudo().browse(contact_id)
        if partner.exists():
            vals['partner_ids'] = [(4, contact_id)]

    event = env['calendar.event'].sudo().create(vals)

    return {
        'success': True,
        'event_id': event.id,
        'event_name': event.name,
        'start': start,
        'stop': stop,
        'duration': hours,
        'message': _('Rendez-vous « %s » créé le %s (%s h).') % (event.name, start, hours),
    }


# ---------------------------------------------------------------------------
# 12. search_meetings
# ---------------------------------------------------------------------------

register(
    name='search_meetings',
    description=_(
        'Recherche des rendez-vous ou événements dans l\'agenda Odoo Community 19. '
        'Utilise cet outil pour vérifier les disponibilités ou retrouver un rendez-vous.'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'query': {
                'type': 'string',
                'description': 'Texte de recherche (nom du rendez-vous, participant...)',
            },
            'from_date': {
                'type': 'string',
                'description': 'Date de début au format YYYY-MM-DD (optionnel)',
            },
            'limit': {
                'type': 'integer',
                'description': 'Nombre maximum de résultats (défaut: 5)',
            },
        },
        'required': ['query'],
    },
    execute=lambda env, **kw: _search_meetings(env, **kw),
)


def _search_meetings(env, query, from_date='', limit=5):
    domain = [
        ('name', 'ilike', query),
    ]
    if from_date:
        domain.append(('start', '>=', '%s 00:00:00' % from_date))

    events = env['calendar.event'].sudo().search(domain, limit=limit)
    results = [{
        'id': e.id,
        'name': e.name,
        'start': str(e.start) if e.start else '',
        'stop': str(e.stop) if e.stop else '',
        'location': e.location or '',
        'attendees': ', '.join(e.partner_ids.mapped('display_name')),
    } for e in events]

    if not results:
        return {'success': True, 'results': [], 'message': _('Aucun rendez-vous trouvé pour « %s ».') % query}

    return {
        'success': True,
        'results': results,
        'count': len(results),
        'message': _('%s rendez-vous trouvé(s) pour « %s ».') % (len(results), query),
    }
