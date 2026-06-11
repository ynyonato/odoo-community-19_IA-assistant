# -*- coding: utf-8 -*-

import json
import logging
import os
import time

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .ia_crypto import decrypt_api_key, encrypt_api_key, mask_api_key

_logger = logging.getLogger(__name__)

MAX_RETRIES = 3
RETRY_DELAY_SEC = 1.5
MAX_TOOL_CALLS = 5

PROVIDER_DEFAULTS = {
    'anthropic': {
        'model_name': 'claude-sonnet-4-20250514',
        'input_price': 3.0,
        'output_price': 15.0,
    },
    'openai': {
        'model_name': 'gpt-4o',
        'input_price': 2.5,
        'output_price': 10.0,
    },
    'deepseek': {
        'model_name': 'deepseek-chat',
        'input_price': 0.14,
        'output_price': 0.28,
    },
    'gemini': {
        'model_name': 'gemini-2.5-flash',
        'input_price': 0.15,
        'output_price': 0.60,
    },
    'ollama': {
        'model_name': 'llama3.2',
        'input_price': 0.0,
        'output_price': 0.0,
    },
}

ENV_KEY_MAP = {
    'anthropic': 'ANTHROPIC_API_KEY',
    'openai': 'OPENAI_API_KEY',
    'deepseek': 'DEEPSEEK_API_KEY',
    'gemini': 'GEMINI_API_KEY',
    'ollama': None,  # no key needed for local
}


class ResIaProvider(models.Model):
    _name = 'res.ia.provider'
    _description = 'Fournisseur IA'
    _order = 'sequence, id'

    name = fields.Char(
        string='Nom',
        required=True,
        default=lambda self: _('Provider IA'),
    )
    sequence = fields.Integer(default=10)
    provider = fields.Selection(
        selection=[
            ('anthropic', 'Anthropic Claude'),
            ('openai', 'OpenAI GPT-4o'),
            ('deepseek', 'DeepSeek'),
            ('gemini', 'Google Gemini'),
            ('ollama', 'Ollama (local / hors-ligne)'),
        ],
        string='Fournisseur',
        required=True,
        default='anthropic',
    )
    api_key = fields.Char(
        string='Clé API',
        copy=False,
        groups='module_ia_assistant.group_ia_admin',
    )
    api_key_masked = fields.Char(
        string='Clé API (masquée)',
        compute='_compute_api_key_masked',
    )
    model_name = fields.Char(
        string='Modèle',
        required=True,
        default='claude-sonnet-4-20250514',
    )
    max_tokens = fields.Integer(string='Tokens max.', default=1024)
    temperature = fields.Float(string='Température', default=0.3)
    is_active = fields.Boolean(string='Actif', default=True)
    is_fallback = fields.Boolean(
        string='Fournisseur de secours',
        default=False,
        help='Utilisé automatiquement si le fournisseur principal échoue.',
    )
    timeout_sec = fields.Integer(string='Timeout (s)', default=30)
    ollama_host = fields.Char(
        string='URL du serveur Ollama',
        default='http://localhost:11434',
        help='Adresse du serveur Ollama (local ou distant). Ex: http://192.168.1.50:11434',
    )
    system_prompt = fields.Text(
        string='Prompt système',
        default=lambda self: _(
            'Tu es un assistant professionnel intégré à Odoo Community 19. '
            'Réponds de façon concise, utile et adaptée au contexte métier fourni. '
            'Langues supportées : français, éwé, kabiyè. '
            'Tu peux utiliser des outils (tools) pour créer ou rechercher des contacts, '
            'pistes CRM, devis, produits, rendez-vous et vérifier les stocks. '
            'Quand un utilisateur te demande une action concrète (créer, modifier, '
            'rechercher), utilise l\'outil approprié plutôt que de simplement décrire '
            'ce qu\'il faudrait faire.'
        ),
    )
    input_price_per_mtok = fields.Float(
        string='Prix entrée ($/M tokens)',
        digits=(10, 4),
        default=3.0,
        help='Tarif en dollars US par million de tokens en entrée.',
    )
    output_price_per_mtok = fields.Float(
        string='Prix sortie ($/M tokens)',
        digits=(10, 4),
        default=15.0,
        help='Tarif en dollars US par million de tokens en sortie.',
    )

    _api_key_not_empty = models.Constraint(
        "CHECK(api_key IS NOT NULL AND api_key != '' OR provider = 'ollama')",
        'La clé API est obligatoire pour ce fournisseur.',
    )

    @api.depends('api_key')
    def _compute_api_key_masked(self):
        for rec in self:
            rec.api_key_masked = mask_api_key(rec.api_key or '')

    @api.onchange('provider')
    def _onchange_provider(self):
        defaults = PROVIDER_DEFAULTS.get(self.provider, {})
        if defaults:
            self.model_name = defaults['model_name']
            self.input_price_per_mtok = defaults['input_price']
            self.output_price_per_mtok = defaults['output_price']

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            provider = vals.get('provider', '')
            if vals.get('api_key'):
                vals['api_key'] = encrypt_api_key(self.env, vals['api_key'])
            elif provider and provider != 'ollama':
                env_key = ENV_KEY_MAP.get(provider)
                env_val = os.environ.get(env_key, '') if env_key else ''
                if env_val:
                    vals['api_key'] = encrypt_api_key(self.env, env_val)
            elif provider == 'ollama':
                # Ollama is local — no key needed
                vals['api_key'] = 'ollama-local'
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('api_key'):
            vals['api_key'] = encrypt_api_key(self.env, vals['api_key'])
        return super().write(vals)

    def _get_plain_api_key(self):
        self.ensure_one()
        if self.provider == 'ollama':
            return 'ollama-local'
        plain = decrypt_api_key(self.env, self.api_key)
        if not plain:
            env_key = ENV_KEY_MAP.get(self.provider)
            plain = os.environ.get(env_key, '') if env_key else ''
        if not plain:
            raise UserError(_('Aucune clé API configurée pour le fournisseur %s.', self.name))
        return plain

    def _build_system_prompt(self, context_odoo=None):
        self.ensure_one()
        base = self.system_prompt or ''
        if context_odoo:
            ctx_lines = '\n'.join(
                f'- {key}: {value}' for key, value in context_odoo.items() if value
            )
            if ctx_lines:
                base = f"{base}\n\nContexte Odoo Community 19 :\n{ctx_lines}"
        return base

    def _estimate_cost(self, prompt_tokens, completion_tokens):
        self.ensure_one()
        input_cost = (prompt_tokens / 1_000_000) * self.input_price_per_mtok
        output_cost = (completion_tokens / 1_000_000) * self.output_price_per_mtok
        return input_cost + output_cost

    def _call_anthropic(self, messages, system_prompt):
        import anthropic
        from anthropic import APIConnectionError, RateLimitError

        client = anthropic.Anthropic(
            api_key=self._get_plain_api_key(),
            timeout=self.timeout_sec,
        )
        api_messages = [
            {'role': m['role'], 'content': m['content']}
            for m in messages if m['role'] in ('user', 'assistant')
        ]
        last_error = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                response = client.messages.create(
                    model=self.model_name,
                    max_tokens=self.max_tokens,
                    temperature=self.temperature,
                    system=system_prompt,
                    messages=api_messages,
                )
                text = ''.join(
                    block.text for block in response.content if hasattr(block, 'text')
                )
                usage = response.usage
                return {
                    'text': text,
                    'prompt_tokens': usage.input_tokens,
                    'completion_tokens': usage.output_tokens,
                    'total_tokens': usage.input_tokens + usage.output_tokens,
                }
            except (RateLimitError, APIConnectionError) as err:
                last_error = err
                _logger.warning(
                    'Anthropic API retry %s/%s: %s', attempt, MAX_RETRIES, err
                )
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_DELAY_SEC * attempt)
        raise last_error

    def _call_openai_compatible(self, messages, system_prompt, base_url=None):
        from openai import APIConnectionError, OpenAI, RateLimitError

        kwargs = {
            'api_key': self._get_plain_api_key(),
            'timeout': self.timeout_sec,
        }
        if base_url:
            kwargs['base_url'] = base_url
        client = OpenAI(**kwargs)
        api_messages = [{'role': 'system', 'content': system_prompt}]
        api_messages += [
            {'role': m['role'], 'content': m['content']}
            for m in messages if m['role'] in ('user', 'assistant')
        ]
        last_error = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                response = client.chat.completions.create(
                    model=self.model_name,
                    max_tokens=self.max_tokens,
                    temperature=self.temperature,
                    messages=api_messages,
                )
                choice = response.choices[0]
                usage = response.usage
                return {
                    'text': choice.message.content or '',
                    'prompt_tokens': usage.prompt_tokens if usage else 0,
                    'completion_tokens': usage.completion_tokens if usage else 0,
                    'total_tokens': usage.total_tokens if usage else 0,
                }
            except (RateLimitError, APIConnectionError) as err:
                last_error = err
                _logger.warning(
                    'OpenAI-compatible API retry %s/%s: %s', attempt, MAX_RETRIES, err
                )
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_DELAY_SEC * attempt)
        raise last_error

    def _call_gemini(self, messages, system_prompt):
        """Call Google Gemini API via the official SDK (google-genai)."""
        try:
            from google import genai
            from google.genai import types
        except ImportError:
            raise UserError(_(
                'La bibliothèque google-genai est requise pour Gemini. '
                'Installez-la : pip install google-genai'
            ))
        last_error = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                client = genai.Client(api_key=self._get_plain_api_key())
                # Build conversation content
                contents = [system_prompt]
                for m in messages:
                    contents.append('%s: %s' % (m['role'].capitalize(), m['content']))
                prompt = '\n'.join(contents)
                response = client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        max_output_tokens=self.max_tokens,
                        temperature=self.temperature,
                    ),
                )
                text = response.text or ''
                usage = response.usage_metadata
                prompt_tokens = usage.prompt_token_count if usage else 0
                completion_tokens = usage.candidates_token_count if usage else 0
                return {
                    'text': text,
                    'prompt_tokens': prompt_tokens,
                    'completion_tokens': completion_tokens,
                    'total_tokens': prompt_tokens + completion_tokens,
                }
            except Exception as err:
                last_error = err
                _logger.warning('Gemini API retry %s/%s: %s', attempt, MAX_RETRIES, err)
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_DELAY_SEC * attempt)
        raise last_error

    def _call_ollama(self, messages, system_prompt):
        """Call a local or remote Ollama model."""
        import requests
        # Use configured ollama_host, fallback to env var, then default
        ollama_host = self.ollama_host or os.environ.get('OLLAMA_HOST', 'http://localhost:11434')
        url = '%s/api/chat' % ollama_host.rstrip('/')
        ollama_messages = [{'role': 'system', 'content': system_prompt}]
        ollama_messages += [
            {'role': m['role'], 'content': m['content']}
            for m in messages if m['role'] in ('user', 'assistant')
        ]
        last_error = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                resp = requests.post(
                    url,
                    json={
                        'model': self.model_name,
                        'messages': ollama_messages,
                        'stream': False,
                        'options': {
                            'temperature': self.temperature,
                            'num_predict': self.max_tokens,
                        },
                    },
                    timeout=self.timeout_sec,
                )
                resp.raise_for_status()
                data = resp.json()
                text = data.get('message', {}).get('content', '')
                prompt_tokens = data.get('prompt_eval_count', 0)
                completion_tokens = data.get('eval_count', 0)
                return {
                    'text': text,
                    'prompt_tokens': prompt_tokens,
                    'completion_tokens': completion_tokens,
                    'total_tokens': prompt_tokens + completion_tokens,
                }
            except Exception as err:
                last_error = err
                _logger.warning('Ollama API retry %s/%s: %s', attempt, MAX_RETRIES, err)
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_DELAY_SEC * attempt)
        raise UserError(_('Ollama injoignable. Vérifiez que le service est lancé sur %s.', ollama_host))

    # ------------------------------------------------------------------
    # Tool-aware API calls (return tool_use blocks instead of text when IA
    # decides to call a tool)
    # ------------------------------------------------------------------

    def _call_anthropic_with_tools(self, messages, system_prompt, tools):
        """Call Anthropic with tool definitions. Returns full response object."""
        import anthropic
        from anthropic import APIConnectionError, RateLimitError

        client = anthropic.Anthropic(
            api_key=self._get_plain_api_key(),
            timeout=self.timeout_sec,
        )
        api_messages = [
            {'role': m['role'], 'content': m['content']}
            for m in messages if m['role'] in ('user', 'assistant')
        ]
        last_error = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                response = client.messages.create(
                    model=self.model_name,
                    max_tokens=self.max_tokens,
                    temperature=self.temperature,
                    system=system_prompt,
                    tools=tools,
                    messages=api_messages,
                )
                # Check for tool_use blocks
                text_blocks = []
                tool_uses = []
                for block in response.content:
                    if block.type == 'text':
                        text_blocks.append(block.text)
                    elif block.type == 'tool_use':
                        tool_uses.append({
                            'id': block.id,
                            'name': block.name,
                            'input': dict(block.input) if block.input else {},
                        })
                usage = response.usage
                return {
                    'text': ''.join(text_blocks) if text_blocks else '',
                    'tool_uses': tool_uses,
                    'prompt_tokens': usage.input_tokens,
                    'completion_tokens': usage.output_tokens,
                    'total_tokens': usage.input_tokens + usage.output_tokens,
                    'stop_reason': response.stop_reason,
                }
            except (RateLimitError, APIConnectionError) as err:
                last_error = err
                _logger.warning(
                    'Anthropic API (tools) retry %s/%s: %s', attempt, MAX_RETRIES, err
                )
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_DELAY_SEC * attempt)
        raise last_error

    def _call_openai_with_tools(self, messages, system_prompt, tools, base_url=None):
        """Call OpenAI-compatible API with tool definitions."""
        from openai import APIConnectionError, OpenAI, RateLimitError

        kwargs = {
            'api_key': self._get_plain_api_key(),
            'timeout': self.timeout_sec,
        }
        if base_url:
            kwargs['base_url'] = base_url
        client = OpenAI(**kwargs)
        api_messages = [{'role': 'system', 'content': system_prompt}]
        api_messages += [
            {'role': m['role'], 'content': m['content']}
            for m in messages if m['role'] in ('user', 'assistant')
        ]
        last_error = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                response = client.chat.completions.create(
                    model=self.model_name,
                    max_tokens=self.max_tokens,
                    temperature=self.temperature,
                    messages=api_messages,
                    tools=tools,
                    tool_choice='auto',
                )
                choice = response.choices[0]
                msg = choice.message
                usage = response.usage
                tool_calls = []
                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        tool_calls.append({
                            'id': tc.id,
                            'name': tc.function.name,
                            'input': json.loads(tc.function.arguments) if tc.function.arguments else {},
                        })
                return {
                    'text': msg.content or '',
                    'tool_uses': tool_calls,
                    'prompt_tokens': usage.prompt_tokens if usage else 0,
                    'completion_tokens': usage.completion_tokens if usage else 0,
                    'total_tokens': usage.total_tokens if usage else 0,
                    'stop_reason': choice.finish_reason,
                }
            except (RateLimitError, APIConnectionError) as err:
                last_error = err
                _logger.warning(
                    'OpenAI (tools) retry %s/%s: %s', attempt, MAX_RETRIES, err
                )
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_DELAY_SEC * attempt)
        raise last_error

    def _call_gemini_with_tools(self, messages, system_prompt, tools):
        """Call Gemini with function declarations."""
        from google import genai
        from google.genai import types as genai_types

        last_error = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                client = genai.Client(api_key=self._get_plain_api_key())
                contents = [system_prompt]
                for m in messages:
                    contents.append('%s: %s' % (m['role'].capitalize(), m['content']))
                prompt = '\n'.join(contents)
                response = client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=genai_types.GenerateContentConfig(
                        max_output_tokens=self.max_tokens,
                        temperature=self.temperature,
                        tools=[tools] if tools else None,
                    ),
                )
                # Check for function calls
                text = ''
                tool_uses = []
                for part in response.candidates[0].content.parts if response.candidates else []:
                    if part.text:
                        text += part.text
                    if hasattr(part, 'function_call') and part.function_call:
                        fc = part.function_call
                        tool_uses.append({
                            'id': fc.name,
                            'name': fc.name,
                            'input': dict(fc.args) if fc.args else {},
                        })
                usage = response.usage_metadata
                return {
                    'text': text,
                    'tool_uses': tool_uses,
                    'prompt_tokens': usage.prompt_token_count if usage else 0,
                    'completion_tokens': usage.candidates_token_count if usage else 0,
                    'total_tokens': (usage.prompt_token_count + usage.candidates_token_count) if usage else 0,
                    'stop_reason': 'tool_use' if tool_uses else 'stop',
                }
            except Exception as err:
                last_error = err
                _logger.warning('Gemini (tools) retry %s/%s: %s', attempt, MAX_RETRIES, err)
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_DELAY_SEC * attempt)
        raise last_error

    # ------------------------------------------------------------------
    # Tool execution loop
    # ------------------------------------------------------------------

    def _execute_tool_loop(self, initial_messages, tools, system_prompt, result,
                            pii_sanitizer=None):
        """
        Execute the tool-use loop: call IA → check for tool_uses → execute →
        feed result back → repeat until final text.

        PII sanitizer is used to: resolve pseudonyms before tool execution,
        re-pseudonymize results before sending back to IA, and resolve final text.

        Returns (final_text, all_messages, total_tool_calls).
        """
        from ..tools.registry import execute_tool as exec_tool  # noqa

        tool_uses = result.get('tool_uses', [])
        if not tool_uses:
            final = result.get('text', '')
            if pii_sanitizer:
                final = pii_sanitizer.resolve_text(final)
            return final, initial_messages, 0

        all_messages = list(initial_messages)
        total_tool_calls = 0

        while tool_uses and total_tool_calls < MAX_TOOL_CALLS:
            # --- Resolve tool arguments (pseudonyms → real values) ---
            for tu in tool_uses:
                if pii_sanitizer:
                    tu['input'] = pii_sanitizer.resolve_arguments(tu['input'])

            # Build assistant content with tool_use blocks
            if self.provider == 'anthropic':
                assistant_content = []
                if result.get('text'):
                    assistant_content.append({'type': 'text', 'text': result['text']})
                for tu in tool_uses:
                    assistant_content.append({
                        'type': 'tool_use',
                        'id': tu['id'],
                        'name': tu['name'],
                        'input': tu['input'],
                    })
                all_messages.append({'role': 'assistant', 'content': assistant_content})

                # Execute tools and build user content with tool results
                tool_results_content = []
                for tu in tool_uses:
                    total_tool_calls += 1
                    exec_result = exec_tool(self.env, tu['name'], tu['input'])
                    if pii_sanitizer:
                        exec_result = pii_sanitizer.sanitize_tool_result(exec_result)
                    tool_results_content.append({
                        'type': 'tool_result',
                        'tool_use_id': tu['id'],
                        'content': json.dumps(exec_result, ensure_ascii=False),
                    })
                all_messages.append({'role': 'user', 'content': tool_results_content})

            elif self.provider in ('openai', 'deepseek'):
                # Assistant message with tool_calls
                asst_msg = {'role': 'assistant', 'content': result.get('text') or None}
                asst_msg['tool_calls'] = [{
                    'id': tu['id'],
                    'type': 'function',
                    'function': {
                        'name': tu['name'],
                        'arguments': json.dumps(tu['input'], ensure_ascii=False),
                    },
                } for tu in tool_uses]
                all_messages.append(asst_msg)

                # Tool result messages (one per tool call)
                for tu in tool_uses:
                    total_tool_calls += 1
                    exec_result = exec_tool(self.env, tu['name'], tu['input'])
                    if pii_sanitizer:
                        exec_result = pii_sanitizer.sanitize_tool_result(exec_result)
                    all_messages.append({
                        'role': 'tool',
                        'tool_call_id': tu['id'],
                        'content': json.dumps(exec_result, ensure_ascii=False),
                    })

            elif self.provider == 'gemini':
                # Simplified for Gemini: append as text
                for tu in tool_uses:
                    total_tool_calls += 1
                    exec_result = exec_tool(self.env, tu['name'], tu['input'])
                    if pii_sanitizer:
                        exec_result = pii_sanitizer.sanitize_tool_result(exec_result)
                    result_text = json.dumps(exec_result, ensure_ascii=False)
                    all_messages.append({
                        'role': 'user',
                        'content': _('Résultat de l\'outil %(tool)s : %(result)s') % {
                            'tool': tu['name'],
                            'result': result_text,
                        },
                    })

            elif self.provider == 'ollama':
                # Ollama: execute tools as plain text simulation
                for tu in tool_uses:
                    total_tool_calls += 1
                    exec_result = exec_tool(self.env, tu['name'], tu['input'])
                    if pii_sanitizer:
                        exec_result = pii_sanitizer.sanitize_tool_result(exec_result)
                    all_messages.append({
                        'role': 'user',
                        'content': _('Résultat de l\'outil %(tool)s : %(result)s') % {
                            'tool': tu['name'],
                            'result': json.dumps(exec_result, ensure_ascii=False),
                        },
                    })

            # Call IA again with tool results
            try:
                if self.provider == 'anthropic':
                    result = self._call_anthropic_with_tools(
                        all_messages, system_prompt, tools
                    )
                elif self.provider == 'openai':
                    result = self._call_openai_with_tools(
                        all_messages, system_prompt, tools
                    )
                elif self.provider == 'deepseek':
                    result = self._call_openai_with_tools(
                        all_messages, system_prompt, tools,
                        base_url='https://api.deepseek.com',
                    )
                elif self.provider == 'gemini':
                    result = self._call_gemini_with_tools(
                        all_messages, system_prompt, tools
                    )
                elif self.provider == 'ollama':
                    # Ollama: re-call without tools (plain text)
                    result = self._call_ollama(all_messages, system_prompt)
                    result['tool_uses'] = []
                    result['stop_reason'] = 'stop'
                else:
                    raise UserError(_('Fournisseur IA non supporté : %s', self.provider))
            except Exception as err:
                _logger.exception('IA tool loop: API call failed')
                return str(err), [], total_tool_calls

            tool_uses = result.get('tool_uses', [])

        final_text = result.get('text', '')
        if pii_sanitizer:
            final_text = pii_sanitizer.resolve_text(final_text)
        return final_text, all_messages, total_tool_calls

    def call_api_with_tools(self, messages, context_odoo=None, log_vals=None,
                            use_tools=True):
        """
        Call the IA with tool-calling capability and PII sanitization.

        Personal data (names, phones, emails) is pseudonymized before sending
        to the IA provider. Real values are only resolved at tool execution time.
        The final response is de-pseudonymized before returning to the user.

        Returns the final text response after all tool executions.
        """
        self.ensure_one()
        if not self.is_active:
            raise UserError(_('Le fournisseur IA « %s » est inactif.', self.name))

        from ..tools.registry import get_anthropic_tools, get_openai_tools, get_gemini_tools
        from ..tools.pii_sanitizer import PiiSanitizer

        # --- PII Sanitization ---
        sanitizer = PiiSanitizer()
        if context_odoo:
            context_odoo = sanitizer.sanitize_context(context_odoo)
        messages = sanitizer.sanitize_messages(messages)

        log_base = log_vals or {}
        start = time.time()
        system_prompt = self._build_system_prompt(context_odoo)
        status = 'ok'
        error_message = False
        total_tokens = 0
        tool_calls_made = 0
        final_text = ''

        # Build tool definitions per provider
        tools = None
        if use_tools:
            if self.provider == 'anthropic':
                tools = get_anthropic_tools()
            elif self.provider in ('openai', 'deepseek'):
                tools = get_openai_tools()
            elif self.provider == 'gemini':
                tools = get_gemini_tools()
            # Ollama: no native tools, simulate with system prompt

        try:
            # First call
            if self.provider == 'anthropic':
                result = self._call_anthropic_with_tools(
                    messages, system_prompt, tools
                )
            elif self.provider == 'openai':
                result = self._call_openai_with_tools(
                    messages, system_prompt, tools
                )
            elif self.provider == 'deepseek':
                result = self._call_openai_with_tools(
                    messages, system_prompt, tools,
                    base_url='https://api.deepseek.com',
                )
            elif self.provider == 'gemini':
                result = self._call_gemini_with_tools(
                    messages, system_prompt, tools
                )
            elif self.provider == 'ollama':
                # Ollama: inject tool list in system prompt for text-based simulation
                if use_tools and tools:
                    tool_list = get_anthropic_tools()
                    tool_desc = '\n'.join(
                        '- %s: %s' % (t['name'], t['description'])
                        for t in tool_list
                    )
                    system_prompt += _(
                        '\n\nOUTILS DISPONIBLES (réponds au format JSON si tu veux '
                        'utiliser un outil) :\n%s\n\nFormat de réponse outil : '
                        '{"tool": "nom_outil", "arguments": {...}}'
                    ) % tool_desc
                result = self._call_ollama(messages, system_prompt)
                # Try to parse tool calls from text for Ollama
                parsed_tools = self._parse_ollama_tool_calls(result.get('text', ''))
                result['tool_uses'] = parsed_tools
                result['stop_reason'] = 'tool_use' if parsed_tools else 'stop'
            else:
                raise UserError(_('Fournisseur IA non supporté : %s', self.provider))

            # Execute tool loop (with PII sanitizer for arg resolution)
            final_text, _, tool_calls_made = self._execute_tool_loop(
                messages, tools, system_prompt, result, pii_sanitizer=sanitizer
            )
            total_tokens = result.get('total_tokens', 0)

        except Exception as err:
            status = 'error'
            error_message = str(err)
            _logger.exception('IA tool-calling failed for provider %s', self.name)
            raise
        finally:
            elapsed_ms = int((time.time() - start) * 1000)
            self.env['ia.message.log'].sudo().create({
                'user_id': self.env.user.id,
                'provider_id': self.id,
                'res_model': log_base.get('res_model'),
                'res_id': log_base.get('res_id'),
                'prompt_tokens': 0,
                'completion_tokens': 0,
                'total_tokens': total_tokens,
                'cost_usd': 0.0,
                'response_time_ms': elapsed_ms,
                'status': status,
                'error_message': error_message,
                'language_detected': log_base.get('language_detected'),
            })

        return final_text

    def _parse_ollama_tool_calls(self, text):
        """Parse tool calls from Ollama text response (best-effort)."""
        import json as _json
        import re
        tool_uses = []
        # Look for JSON blocks: { "tool": "...", "arguments": {...} }
        pattern = r'\{[^{}]*"tool"\s*:\s*"([^"]+)"\s*,\s*"arguments"\s*:\s*(\{[^}]+\})[^{}]*\}'
        for match in re.finditer(pattern, text, re.DOTALL):
            tool_name = match.group(1)
            try:
                args = _json.loads(match.group(2))
            except _json.JSONDecodeError:
                continue
            tool_uses.append({
                'id': 'ollama_%s' % len(tool_uses),
                'name': tool_name,
                'input': args,
            })
        return tool_uses

    def call_api(self, messages, context_odoo=None, log_vals=None, use_cache=True):
        """Call the configured provider and log the exchange."""
        self.ensure_one()
        if not self.is_active:
            raise UserError(_('Le fournisseur IA « %s » est inactif.', self.name))

        log_base = log_vals or {}
        res_model = log_base.get('res_model', '')
        res_id = log_base.get('res_id', 0)

        # --- Check response cache ---
        if use_cache:
            cached = self.env['ia.response.cache'].sudo().get_cached(
                self.id, messages, context_odoo, res_model, res_id
            )
            if cached:
                return cached.get('text', '')

        start = time.time()
        system_prompt = self._build_system_prompt(context_odoo)
        status = 'ok'
        error_message = False
        result = {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0, 'text': ''}

        try:
            if self.provider == 'anthropic':
                result = self._call_anthropic(messages, system_prompt)
            elif self.provider == 'openai':
                result = self._call_openai_compatible(messages, system_prompt)
            elif self.provider == 'deepseek':
                result = self._call_openai_compatible(
                    messages, system_prompt, base_url='https://api.deepseek.com'
                )
            elif self.provider == 'gemini':
                result = self._call_gemini(messages, system_prompt)
            elif self.provider == 'ollama':
                result = self._call_ollama(messages, system_prompt)
            else:
                raise UserError(_('Fournisseur IA non supporté : %s', self.provider))
        except Exception as err:
            status = 'error'
            error_message = str(err)
            _logger.exception('IA API call failed for provider %s', self.name)
            raise
        finally:
            elapsed_ms = int((time.time() - start) * 1000)
            prompt_tokens = result.get('prompt_tokens', 0)
            completion_tokens = result.get('completion_tokens', 0)
            total_tokens = result.get('total_tokens', 0)
            self.env['ia.message.log'].sudo().create({
                'user_id': self.env.user.id,
                'provider_id': self.id,
                'res_model': log_base.get('res_model'),
                'res_id': log_base.get('res_id'),
                'prompt_tokens': prompt_tokens,
                'completion_tokens': completion_tokens,
                'total_tokens': total_tokens,
                'cost_usd': self._estimate_cost(prompt_tokens, completion_tokens),
                'response_time_ms': elapsed_ms,
                'status': status,
                'error_message': error_message,
                'language_detected': log_base.get('language_detected'),
            })

            # Store in cache if successful
            if status == 'ok' and use_cache and result.get('text'):
                result['response_time_ms'] = elapsed_ms
                self.env['ia.response.cache'].sudo().put_cache(
                    self.id, messages, context_odoo, res_model, res_id, result
                )

        return result.get('text', '')

    def test_connection(self):
        """Ping the provider API and return latency info."""
        self.ensure_one()
        start = time.time()
        try:
            self.call_api(
                [{'role': 'user', 'content': 'Réponds uniquement : OK'}],
                context_odoo={'test': True},
                log_vals={'res_model': 'res.ia.provider', 'res_id': self.id},
            )
            latency_ms = int((time.time() - start) * 1000)
            return {'success': True, 'latency_ms': latency_ms, 'model': self.model_name}
        except Exception as err:
            return {'success': False, 'latency_ms': 0, 'model': self.model_name, 'error': str(err)}

    def action_test_connection(self):
        self.ensure_one()
        result = self.test_connection()
        if result['success']:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Connexion réussie'),
                    'message': _('Latence : %s ms — Modèle : %s') % (
                        result['latency_ms'], result['model']
                    ),
                    'type': 'success',
                    'sticky': False,
                },
            }
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Échec de connexion'),
                'message': result.get('error', _('Erreur inconnue')),
                'type': 'danger',
                'sticky': True,
            },
        }

    @api.model
    def get_default_provider(self):
        param = self.env['ir.config_parameter'].sudo().get_param(
            'module_ia_assistant.default_provider_id'
        )
        provider = self.browse(int(param)) if param else self.browse()
        if provider and provider.exists() and provider.is_active:
            return provider
        return self.search([('is_active', '=', True), ('is_fallback', '=', False)], limit=1)

    @api.model
    def get_fallback_provider(self, exclude_id=None):
        """Return a fallback provider different from exclude_id."""
        domain = [('is_active', '=', True), ('is_fallback', '=', True)]
        if exclude_id:
            domain.append(('id', '!=', exclude_id))
        fallback = self.search(domain, limit=1)
        if not fallback:
            # Last resort: any active provider except the excluded one
            domain2 = [('is_active', '=', True)]
            if exclude_id:
                domain2.append(('id', '!=', exclude_id))
            fallback = self.search(domain2, limit=1)
        return fallback
