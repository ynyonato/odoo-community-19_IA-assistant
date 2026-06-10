# -*- coding: utf-8 -*-

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class IaComposeWizard(models.TransientModel):
    _name = 'ia.compose.wizard'
    _description = 'Assistant de composition IA'

    # ------------------------------------------------------------------
    # Fields
    # ------------------------------------------------------------------

    res_model = fields.Char(string='Modèle source', required=True)
    res_id = fields.Integer(string='ID source', required=True)

    template_id = fields.Many2one(
        'ia.prompt.template',
        string='Modèle de prompt',
        domain="[('language', 'in', [language, 'auto', 'fr'])]",
    )
    instruction = fields.Text(string='Instruction complémentaire')
    language = fields.Selection(
        selection=[
            ('fr', 'Français'),
            ('ew', 'Éwé'),
            ('kbp', 'Kabiyè'),
            ('auto', 'Auto-détection'),
        ],
        string='Langue de réponse',
        default='fr',
        required=True,
    )
    generated_text = fields.Text(string='Texte généré', readonly=True)
    state = fields.Selection(
        selection=[
            ('input', 'Saisie'),
            ('generating', 'Génération en cours…'),
            ('preview', 'Aperçu'),
            ('done', 'Terminé'),
        ],
        string='État',
        default='input',
    )

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if self._context.get('active_model'):
            res['res_model'] = self._context['active_model']
        if self._context.get('active_id'):
            res['res_id'] = self._context['active_id']
        return res

    def action_generate(self):
        """Call the IA and populate generated_text."""
        self.ensure_one()
        provider = self.env['res.ia.provider'].get_default_provider()
        if not provider:
            raise UserError(_('Aucun fournisseur IA actif.'))

        quota = self.env['res.ia.quota'].get_or_create_for_user()
        if quota.is_blocked:
            raise UserError(_('Quota IA dépassé.'))

        record = self.env[self.res_model].browse(self.res_id)
        if not record.exists():
            raise UserError(_('Enregistrement introuvable.'))

        context_odoo = record.ia_build_context() if hasattr(record, 'ia_build_context') else {}

        # Build messages
        messages = []

        if self.template_id:
            variables = context_odoo
            prompt = self.template_id.render(variables)
            if self.instruction:
                prompt = '%s\n\n%s' % (prompt, self.instruction)
            messages.append({'role': 'user', 'content': prompt})
        elif self.instruction:
            lang_instruction = {
                'fr': 'Réponds en français.',
                'ew': 'Ŋlɔɖo ɖe Eʋegbe me.',
                'kbp': 'Ŋmaɖoɖo sʋʋŋʋ na Kabɩyɛ.',
                'auto': '',
            }.get(self.language, '')
            content = self.instruction
            if lang_instruction:
                content = '%s\n\n%s' % (lang_instruction, self.instruction)
            messages.append({'role': 'user', 'content': content})
        else:
            raise UserError(_('Veuillez saisir une instruction ou sélectionner un modèle.'))

        self.state = 'generating'
        try:
            result = provider.call_api(
                messages,
                context_odoo=context_odoo,
                log_vals={
                    'res_model': self.res_model,
                    'res_id': self.res_id,
                    'language_detected': self.language,
                },
            )
            self.generated_text = result
            if self.template_id:
                self.template_id.action_use_template()
            self.state = 'preview'
            # Return action to reload the wizard with the preview
            return self._reopen_wizard()
        except Exception as err:
            self.state = 'input'
            raise UserError(_('Erreur lors de la génération : %s', str(err)))

    def _reopen_wizard(self):
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'context': self._context,
        }

    def action_post_to_chatter(self):
        """Post the generated text as a note in the record's chatter."""
        self.ensure_one()
        record = self.env[self.res_model].browse(self.res_id)
        if not record.exists() or not hasattr(record, 'message_post'):
            raise UserError(_("Ce modèle ne supporte pas le chatter."))
        body = _('[IA Assistant]\n%s') % self.generated_text
        record.message_post(
            body=body,
            message_type='comment',
            subtype_xmlid='mail.mt_note',
        )
        self.state = 'done'

    def action_send_email(self):
        """Open the email compose window with the generated text."""
        self.ensure_one()
        record = self.env[self.res_model].browse(self.res_id)
        if not record.exists():
            raise UserError(_('Enregistrement introuvable.'))

        partner = None
        if hasattr(record, 'partner_id') and record.partner_id:
            partner = record.partner_id
        elif self.res_model == 'res.partner':
            partner = record

        compose_ctx = {
            'default_model': self.res_model,
            'default_res_ids': [self.res_id],
            'default_body_html': self.generated_text,
            'default_subject': _('Généré par IA Assistant'),
        }
        if partner and partner.email:
            compose_ctx['default_partner_ids'] = partner.ids
            compose_ctx['default_email_to'] = partner.email

        self.state = 'done'
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mail.compose.message',
            'view_mode': 'form',
            'target': 'new',
            'context': compose_ctx,
        }

    def action_copy_to_clipboard(self):
        """Notify user that text has been copied (actual copy via JS)."""
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Texte copié'),
                'message': _('Le texte généré a été copié dans le presse-papier.'),
                'type': 'success',
                'sticky': False,
            },
        }

    def action_back(self):
        self.state = 'input'
        return self._reopen_wizard()
