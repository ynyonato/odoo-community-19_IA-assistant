# -*- coding: utf-8 -*-
{
    'name': 'IA Assistant — Claude, GPT-4o, Gemini & DeepSeek',
    'summary': 'Assistant IA conversationnel intégré au chatter Odoo',
    'description': """
Assistant IA pour TPME — intégration chatter Odoo
=================================================
Expose un assistant IA conversationnel dans le chatter, connecté à
Anthropic Claude, OpenAI GPT-4o, Google Gemini et/ou DeepSeek.
Mode hors-ligne via Ollama inclus.

Langues : Français, Éwé, Kabiyè.
    """,
    'author': 'Yawo T. A. NYONATO / GIZ Togo et CCITogo',
    'website': 'https://www.giz.de',
    'support': 'ynyonato@gmail.com',
    'category': 'Productivity',
    'version': '19.0.2.0.0',
    'license': 'LGPL-3',
    'price': 0,
    'currency': 'EUR',
    'installable': True,
    'application': True,
    'auto_install': False,
    'depends': [
        'base_setup',
        'mail',
        'web',
        'hr',
        'crm',
        'sale',
        'stock',
    ],
    'external_dependencies': {
        'python': ['anthropic', 'openai', 'cryptography', 'google-genai'],
    },
    'data': [
        'security/ia_security.xml',
        'security/ir.model.access.csv',
        'data/ia_template_data.xml',
        'data/ia_cron_data.xml',
        'views/ia_provider_views.xml',
        'views/ia_quota_views.xml',
        'views/ia_message_log_views.xml',
        'views/ia_template_views.xml',
        'views/ia_suggestion_views.xml',
        'views/ia_compose_wizard_views.xml',
        'views/ia_tool_execution_views.xml',
        'views/res_config_settings_views.xml',
        'views/res_users_views.xml',
        'views/mail_chatter_patch.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'module_ia_assistant/static/src/scss/ia_assistant.scss',
            'module_ia_assistant/static/src/components/IaQuotaBadge.js',
            'module_ia_assistant/static/src/components/IaSuggestionCard.js',
            'module_ia_assistant/static/src/components/IaButton.js',
            'module_ia_assistant/static/src/components/IaPanel.js',
            'module_ia_assistant/static/src/xml/IaQuotaBadge.xml',
            'module_ia_assistant/static/src/xml/IaSuggestionCard.xml',
            'module_ia_assistant/static/src/xml/IaButton.xml',
            'module_ia_assistant/static/src/xml/IaPanel.xml',
            'module_ia_assistant/static/src/xml/IaOverlay.xml',
            'module_ia_assistant/static/src/chatter/ia_chatter_patch.js',
            'module_ia_assistant/static/src/chatter/ia_chatter_patch.xml',
        ],
    },
    'images': ['static/description/banner.svg', 'static/description/icon.png'],
}
