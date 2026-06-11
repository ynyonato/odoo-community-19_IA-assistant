# -*- coding: utf-8 -*-
"""
PII Sanitizer — pseudonymise les données personnelles avant envoi à l'IA
et restaure les vraies valeurs au moment de l'exécution des outils.

Fonctionnement :
1. scanne le contexte Odoo et les messages pour détecter des PII
2. remplace Jean Dupont → [NOM_1], 90000001 → [TEL_1], etc.
3. stocke un mapping {placeholder → valeur_réelle}
4. au moment du tool call, résout les pseudonymes → valeurs réelles
5. les résultats des outils sont re-pseudonymisés avant retour à l'IA
6. la réponse finale est dé-pseudonymisée avant affichage à l'utilisateur
"""

import re
import logging

_logger = logging.getLogger(__name__)

# Patterns for PII detection
PHONE_PATTERN = re.compile(
    r'(\+?\d{2,3}[\s.-]?\d{2,3}[\s.-]?\d{2,3}[\s.-]?\d{2,3}[\s.-]?\d{0,4})'
)
EMAIL_PATTERN = re.compile(
    r'([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})'
)


class PiiSanitizer:
    """Pseudonymizes PII in messages/context and resolves them back."""

    def __init__(self):
        self.mapping = {}          # placeholder → real value
        self.reverse_map = {}      # real value → placeholder
        self.counters = {
            'nom': 0,
            'tel': 0,
            'email': 0,
            'entreprise': 0,
            'adresse': 0,
        }

    def _add_placeholder(self, category, real_value):
        """Create a placeholder for a real value and store the mapping."""
        if not real_value or not real_value.strip():
            return real_value

        real_value = real_value.strip()

        # Already mapped?
        if real_value in self.reverse_map:
            return self.reverse_map[real_value]

        self.counters[category] += 1
        placeholder_map = {
            'nom': '[NOM_%d]' % self.counters['nom'],
            'tel': '[TEL_%d]' % self.counters['tel'],
            'email': '[EMAIL_%d]' % self.counters['email'],
            'entreprise': '[ENTREPRISE_%d]' % self.counters['entreprise'],
            'adresse': '[ADRESSE_%d]' % self.counters['adresse'],
        }

        placeholder = placeholder_map[category]
        self.mapping[placeholder] = real_value
        self.reverse_map[real_value] = placeholder
        return placeholder

    def sanitize_text(self, text):
        """Replace PII in a text string with placeholders."""
        if not text:
            return text

        # Emails first (more specific pattern)
        for match in EMAIL_PATTERN.finditer(text):
            email = match.group(0)
            placeholder = self._add_placeholder('email', email)
            text = text.replace(email, placeholder, 1)

        # Phones
        for match in PHONE_PATTERN.finditer(text):
            phone = match.group(0)
            # Skip if it's already inside a placeholder
            if '[TEL_' in text[max(0, match.start()-10):match.start()]:
                continue
            placeholder = self._add_placeholder('tel', phone)
            text = text.replace(phone, placeholder, 1)

        return text

    def sanitize_context(self, context_odoo):
        """Sanitize Odoo context dict — replace known PII fields."""
        if not context_odoo:
            return context_odoo

        sanitized = {}
        pii_fields = {
            'partner_name': 'nom',
            'partner_phone': 'tel',
            'partner_email': 'email',
            'partner_company': 'entreprise',
            'partner_street': 'adresse',
            'partner_city': 'adresse',
            'contact_name': 'nom',
            'lead_name': 'nom',
            'client_name': 'nom',
            'customer_name': 'nom',
            'email_from': 'email',
            'phone': 'tel',
        }

        for key, value in context_odoo.items():
            if key in pii_fields and value:
                sanitized[key] = self._add_placeholder(pii_fields[key], str(value))
            elif isinstance(value, str):
                sanitized[key] = self.sanitize_text(value)
            else:
                sanitized[key] = value

        return sanitized

    def sanitize_messages(self, messages):
        """Sanitize all user messages in a conversation."""
        sanitized = []
        for msg in messages:
            content = msg.get('content', '')
            if isinstance(content, str):
                content = self.sanitize_text(content)
            # For Anthropic tool_result blocks
            elif isinstance(content, list):
                sanitized_blocks = []
                for block in content:
                    if isinstance(block, dict):
                        if block.get('type') == 'tool_result':
                            block_content = block.get('content', '')
                            if isinstance(block_content, str):
                                block['content'] = self.sanitize_text(block_content)
                        elif block.get('type') == 'text':
                            block_text = block.get('text', '')
                            if isinstance(block_text, str):
                                block['text'] = self.sanitize_text(block_text)
                    sanitized_blocks.append(block)
                content = sanitized_blocks
            sanitized.append({**msg, 'content': content})
        return sanitized

    def resolve_arguments(self, arguments):
        """Resolve placeholders in tool call arguments back to real values."""
        if not arguments:
            return arguments

        resolved = {}
        for key, value in arguments.items():
            if isinstance(value, str) and value in self.mapping:
                resolved[key] = self.mapping[value]
            elif isinstance(value, str):
                resolved[key] = self.resolve_text(value)
            elif isinstance(value, (int, float, bool)) or value is None:
                resolved[key] = value
            else:
                resolved[key] = value
        return resolved

    def resolve_text(self, text):
        """Replace all placeholders in text with real values."""
        if not text:
            return text

        # Sort by placeholder key length (longest first) to avoid partial matches
        sorted_placeholders = sorted(self.mapping.keys(), key=len, reverse=True)
        for placeholder in sorted_placeholders:
            text = text.replace(placeholder, self.mapping[placeholder])
        return text

    def sanitize_tool_result(self, result):
        """Re-pseudonymize tool execution results before sending back to IA."""
        if not result or not isinstance(result, dict):
            return result

        sanitized = {}
        for key, value in result.items():
            if isinstance(value, str):
                # Replace real values with their placeholders
                for real_val, placeholder in self.reverse_map.items():
                    value = value.replace(real_val, placeholder)
                sanitized[key] = value
            elif isinstance(value, list):
                sanitized[key] = [
                    self.sanitize_tool_result(item) if isinstance(item, dict)
                    else (self.sanitize_text(str(item)) if isinstance(item, str) else item)
                    for item in value
                ]
            elif isinstance(value, dict):
                sanitized[key] = self.sanitize_tool_result(value)
            else:
                sanitized[key] = value
        return sanitized
