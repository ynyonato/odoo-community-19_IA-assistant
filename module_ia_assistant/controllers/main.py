# -*- coding: utf-8 -*-

import logging

from odoo import http, _
from odoo.exceptions import AccessError, UserError
from odoo.http import request

_logger = logging.getLogger(__name__)

LANGUAGE_INSTRUCTIONS = {
    'fr': 'Réponds en français.',
    'ew': 'Ŋlɔɖo ɖe Eʋegbe me.',
    'kbp': 'Ŋmaɖoɖo sʋʋŋʋ na Kabɩyɛ.',
    'auto': 'Détecte la langue de l\'utilisateur et réponds dans la même langue '
            '(français, éwé ou kabiyè de préférence).',
}


class IaAssistantController(http.Controller):

    def _check_model_access(self, res_model, res_id):
        if not res_model or not res_id:
            return None
        if not request.env['res.config.settings'].ia_is_model_enabled(res_model):
            raise AccessError(_('L\'assistant IA n\'est pas activé pour le modèle %s.') % res_model)
        record = request.env[res_model].browse(res_id)
        if not record.exists():
            raise UserError(_('Enregistrement introuvable.'))
        record.check_access('read')
        return record

    def _build_messages(self, message, language, template_id, record):
        messages = []
        lang_instruction = LANGUAGE_INSTRUCTIONS.get(language, LANGUAGE_INSTRUCTIONS['auto'])
        user_content = message

        if template_id:
            template = request.env['ia.prompt.template'].browse(template_id)
            if template.exists():
                variables = record.ia_build_context() if record and hasattr(record, 'ia_build_context') else {}
                user_content = template.render(variables)
                if message:
                    user_content = '%s\n\n%s' % (user_content, message)
                template.action_use_template()

        messages.append({
            'role': 'user',
            'content': '%s\n\n%s' % (lang_instruction, user_content),
        })
        return messages

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    @http.route('/web/ia_assistant/check_model', type='jsonrpc', auth='user')
    def check_model(self, res_model):
        """Check if model is enabled AND current user has IA access."""
        user = request.env.user
        if not user.ia_enabled:
            return {'enabled': False, 'reason': 'disabled'}
        enabled = request.env['res.config.settings'].ia_is_model_enabled(res_model)
        return {'enabled': enabled}

    @http.route('/web/ia_assistant/quota', type='jsonrpc', auth='user')
    def get_quota(self):
        quota = request.env['res.ia.quota'].get_or_create_for_user()
        return {
            'tokens_used': quota.tokens_used,
            'tokens_limit': quota.tokens_limit,
            'tokens_remaining': quota.tokens_remaining,
            'is_blocked': quota.is_blocked,
            'period': quota.period,
        }

    @http.route('/web/ia_assistant/templates', type='jsonrpc', auth='user')
    def get_templates(self, language='auto'):
        templates = request.env['ia.prompt.template'].get_templates_for_language(language)
        return [{
            'id': t.id,
            'name': t.name,
            'template_type': t.template_type,
            'language': t.language,
        } for t in templates]

    @http.route('/web/ia_assistant/chat', type='jsonrpc', auth='user')
    def ia_chat(
        self,
        message,
        res_model=None,
        res_id=None,
        thread_id=None,
        language='auto',
        template_id=None,
    ):
        """Main IA chat endpoint — quota check, API call, chatter note."""
        if not request.env.user.ia_enabled:
            return {
                'error': 'ia_disabled',
                'message': _("L'assistant IA est désactivé pour votre compte. Contactez un administrateur."),
            }

        quota = request.env['res.ia.quota'].get_or_create_for_user()
        if quota.is_blocked:
            request.env['ia.message.log'].sudo().create({
                'user_id': request.env.user.id,
                'res_model': res_model,
                'res_id': res_id,
                'status': 'quota',
                'error_message': _('Quota IA dépassé'),
            })
            return {
                'error': 'quota_exceeded',
                'message': _('Quota IA dépassé. Tokens restants : 0'),
                'tokens_remaining': 0,
            }

        record = self._check_model_access(res_model, res_id) if res_model and res_id else None
        context_odoo = record.ia_build_context() if record else {}

        icp = request.env['ir.config_parameter'].sudo()
        if language == 'auto':
            language = icp.get_param('module_ia_assistant.default_language', 'fr')

        provider = request.env['res.ia.provider'].get_default_provider()
        if not provider:
            raise UserError(_('Aucun fournisseur IA actif configuré.'))

        messages = self._build_messages(message, language, template_id, record)

        fallback_used = False
        response_text = ''
        provider_used = provider

        try:
            response_text = provider.call_api_with_tools(
                messages,
                context_odoo=context_odoo,
                use_tools=True,
                log_vals={
                    'res_model': res_model,
                    'res_id': res_id,
                    'language_detected': language,
                },
            )
        except Exception as err:
            _logger.warning('IA primary provider failed: %s', err)
            response_text = ''

        # --- Fallback si réponse vide ou trop courte ---
        if not response_text or len(response_text.strip()) < 5:
            fallback = request.env['res.ia.provider'].get_fallback_provider(
                exclude_id=provider.id
            )
            if fallback and fallback != provider:
                _logger.info('IA fallback: switching to %s', fallback.name)
                fallback_used = True
                provider_used = fallback
                try:
                    response_text = fallback.call_api_with_tools(
                        messages,
                        context_odoo=context_odoo,
                        use_tools=True,
                        log_vals={
                            'res_model': res_model,
                            'res_id': res_id,
                            'language_detected': language,
                        },
                    )
                except Exception as err2:
                    _logger.exception('IA fallback also failed')
                    return {
                        'error': 'api_error',
                        'message': _("Aucun fournisseur IA n'a pu répondre. Vérifiez vos connexions."),
                    }
            elif not response_text or len(response_text.strip()) < 5:
                return {
                    'error': 'api_error',
                    'message': _("L'assistant n'a pas pu générer de réponse. Réessayez."),
                }

        # Estimate tokens for quota (actual count is in log)
        last_log = request.env['ia.message.log'].search([
            ('user_id', '=', request.env.user.id),
            ('res_model', '=', res_model),
            ('res_id', '=', res_id),
        ], limit=1, order='id desc')
        tokens_used = last_log.total_tokens if last_log else 0

        try:
            quota.increment(tokens_used)
        except Exception:
            return {
                'error': 'quota_exceeded',
                'message': _('Quota IA dépassé après cet appel.'),
                'response': response_text,
            }

        if thread_id and res_model:
            thread_record = request.env[res_model].browse(res_id)
            if thread_record.exists():
                thread_record.message_post(
                    body=_('[IA Assistant]\n%s') % response_text,
                    message_type='comment',
                    subtype_xmlid='mail.mt_note',
                )

        return {
            'response': response_text,
            'tokens_used': tokens_used,
            'tokens_remaining': quota.tokens_remaining,
            'cost_usd': last_log.cost_usd if last_log else 0.0,
            'fallback_used': fallback_used,
        }

    @http.route('/web/ia_assistant/post_to_chatter', type='jsonrpc', auth='user')
    def post_to_chatter(self, res_model, res_id, body, as_note=True):
        """Post IA response as a chatter message."""
        record = self._check_model_access(res_model, res_id)
        subtype = 'mail.mt_note' if as_note else 'mail.mt_comment'
        record.message_post(
            body=body,
            message_type='comment',
            subtype_xmlid=subtype,
        )
        return {'success': True}
