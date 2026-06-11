# -*- coding: utf-8 -*-

import hashlib
import hmac
import json
import logging

from odoo import _, http
from odoo.http import request

_logger = logging.getLogger(__name__)


class IaWhatsAppWebhookController(http.Controller):

    # ------------------------------------------------------------------
    # Webhook verification (GET — Meta challenge)
    # ------------------------------------------------------------------

    @http.route('/ia/whatsapp/webhook', type='http', auth='public', methods=['GET'], csrf=False)
    def whatsapp_verify(self, **kwargs):
        """Handle Meta webhook verification challenge."""
        icp = request.env['ir.config_parameter'].sudo()
        verify_token = icp.get_param('module_ia_assistant.whatsapp_verify_token', '')

        mode = kwargs.get('hub.mode', '')
        token = kwargs.get('hub.verify_token', '')
        challenge = kwargs.get('hub.challenge', '')

        if mode == 'subscribe' and token == verify_token:
            _logger.info('WhatsApp webhook verified successfully.')
            return request.make_response(challenge, [('Content-Type', 'text/plain')])

        _logger.warning('WhatsApp webhook verification failed: mode=%s token=%s', mode, token)
        return request.make_response('Forbidden', [('Content-Type', 'text/plain')], status=403)

    # ------------------------------------------------------------------
    # Incoming message handler (POST)
    # ------------------------------------------------------------------

    @http.route('/ia/whatsapp/webhook', type='http', auth='public', methods=['POST'], csrf=False)
    def whatsapp_webhook(self, **kwargs):
        """Receive incoming messages from Meta WhatsApp Business API."""
        # Check if WhatsApp is enabled in settings
        icp = request.env['ir.config_parameter'].sudo()
        if not icp.get_param('module_ia_assistant.whatsapp_enabled'):
            _logger.warning('WhatsApp webhook: chatbot disabled in settings.')
            return {'status': 'error', 'message': 'WhatsApp chatbot is disabled'}

        try:
            body = request.httprequest.get_data().decode('utf-8')
            data = json.loads(body)
        except (ValueError, UnicodeDecodeError) as err:
            _logger.error('WhatsApp webhook: invalid JSON body - %s', err)
            return {'status': 'error', 'message': 'Invalid payload'}

        # --- HMAC signature verification ---
        icp = request.env['ir.config_parameter'].sudo()
        app_secret = icp.get_param('module_ia_assistant.whatsapp_app_secret', '')
        if app_secret:
            signature = request.httprequest.headers.get('X-Hub-Signature-256', '')
            if not self._verify_signature(body, signature, app_secret):
                _logger.warning('WhatsApp webhook: invalid HMAC signature.')
                return {'status': 'error', 'message': 'Invalid signature'}

        # --- Process each entry ---
        entries = data.get('entry', [])
        for entry in entries:
            changes = entry.get('changes', [])
            for change in changes:
                value = change.get('value', {})
                messages = value.get('messages', [])
                for msg in messages:
                    if msg.get('type') != 'text':
                        _logger.debug('WhatsApp: ignoring non-text message type=%s', msg.get('type'))
                        continue

                    from_number = msg.get('from', '')
                    text_body = msg.get('text', {}).get('body', '')
                    if not from_number or not text_body:
                        continue

                    try:
                        self._handle_incoming_message(from_number, text_body)
                    except Exception:
                        _logger.exception('WhatsApp: failed to handle message from %s', from_number)

        return {'status': 'ok'}

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _verify_signature(self, payload, signature_header, app_secret):
        """Verify HMAC-SHA256 signature from Meta."""
        if not signature_header.startswith('sha256='):
            return False
        expected_sig = signature_header[7:]
        computed_sig = hmac.new(
            app_secret.encode('utf-8'),
            payload.encode('utf-8'),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected_sig, computed_sig)

    def _find_or_create_partner(self, phone_number):
        """Look up res.partner by phone, create if not found."""
        partner = request.env['res.partner'].sudo().search([
            ('phone', '=', phone_number),
        ], limit=1)
        if partner:
            return partner

        partner = request.env['res.partner'].sudo().create({
            'name': _('Contact WhatsApp %s') % phone_number,
            'phone': phone_number,
            'type': 'contact',
        })
        _logger.info('WhatsApp: created new partner for %s', phone_number)
        return partner

    def _maybe_create_lead(self, partner, message_body):
        """Create a crm.lead for new WhatsApp contacts."""
        lead = request.env['crm.lead'].sudo().search([
            ('partner_id', '=', partner.id),
        ], limit=1)
        if not lead:
            lead = request.env['crm.lead'].sudo().create({
                'name': _('WhatsApp — %s') % partner.name,
                'partner_id': partner.id,
                'type': 'lead',
                'description': message_body[:200],
            })
            _logger.info('WhatsApp: created new lead for partner %s', partner.id)
        return lead

    def _send_whatsapp_response(self, to_number, message_text):
        """Send a message back via Meta Graph API."""
        icp = request.env['ir.config_parameter'].sudo()
        phone_id = icp.get_param('module_ia_assistant.whatsapp_phone_id', '')
        access_token = icp.get_param('module_ia_assistant.whatsapp_token', '')

        if not phone_id or not access_token:
            raise ValueError(_(
                'WhatsApp configuration incomplete. Set phone_id and token in IA Assistant settings.'
            ))

        import requests
        url = 'https://graph.facebook.com/v19.0/%s/messages' % phone_id
        headers = {
            'Authorization': 'Bearer %s' % access_token,
            'Content-Type': 'application/json',
        }
        payload = {
            'messaging_product': 'whatsapp',
            'to': to_number,
            'type': 'text',
            'text': {'body': message_text},
        }
        resp = requests.post(url, json=payload, headers=headers, timeout=30)
        resp.raise_for_status()
        _logger.info('WhatsApp: sent response to %s', to_number)
        return resp.json()

    def _handle_incoming_message(self, from_number, text_body):
        """Process an incoming WhatsApp text message."""
        partner = self._find_or_create_partner(from_number)
        lead = self._maybe_create_lead(partner, text_body)

        # --- Get IA provider ---
        provider = request.env['res.ia.provider'].sudo().get_default_provider()
        if not provider:
            _logger.warning('WhatsApp: no active IA provider, skipping response.')
            return

        # --- Build context ---
        context_odoo = {
            'partner_name': partner.display_name,
            'partner_phone': partner.phone,
            'partner_email': partner.email or '',
            'channel': 'WhatsApp',
        }
        if lead and lead.exists():
            context_odoo['lead_name'] = lead.name

        # --- Call IA ---
        system_extra = _(
            "Tu réponds à un message WhatsApp. Ton client est {partner_name}. "
            "Sois concis, chaleureux et professionnel. "
            "150 mots maximum. Langue : français."
        ).format(**context_odoo)

        try:
            response_text = provider.sudo().call_api_with_tools(
                [{'role': 'user', 'content': text_body}],
                context_odoo=context_odoo,
                use_tools=True,
                log_vals={
                    'res_model': 'res.partner',
                    'res_id': partner.id,
                    'language_detected': 'fr',
                },
            )
        except Exception:
            _logger.exception('WhatsApp: IA call failed for %s', from_number)
            return

        # --- Post note in Odoo ---
        if hasattr(partner, 'message_post'):
            partner.message_post(
                body=_(
                    '[WhatsApp — %(phone)s]\n➡️ %(in_msg)s\n\n⬅️ IA: %(response)s',
                    phone=from_number,
                    in_msg=text_body,
                    response=response_text,
                ),
                message_type='comment',
                subtype_xmlid='mail.mt_note',
            )

        # --- Send WhatsApp response ---
        self._send_whatsapp_response(from_number, response_text)
