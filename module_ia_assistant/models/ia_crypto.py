# -*- coding: utf-8 -*-

import base64
import hashlib
import logging

from odoo.exceptions import UserError
from odoo.tools.translate import _

_logger = logging.getLogger(__name__)

ENCRYPTION_PREFIX = 'ia_enc:'
_CONFIG_KEY = 'module_ia_assistant.encryption_key'

try:
    from cryptography.fernet import Fernet, InvalidToken
except ImportError:
    Fernet = None
    InvalidToken = Exception


def _get_or_create_fernet(env):
    """Return a Fernet instance keyed per database."""
    if Fernet is None:
        raise UserError(_(
            'La bibliothèque Python « cryptography » est requise pour chiffrer les clés API. '
            'Installez-la via pip : pip install cryptography'
        ))
    icp = env['ir.config_parameter'].sudo()
    key = icp.get_param(_CONFIG_KEY)
    if not key:
        key = Fernet.generate_key().decode('ascii')
        icp.set_param(_CONFIG_KEY, key)
        _logger.info('Generated new IA Assistant encryption key for this database.')
    return Fernet(key.encode('ascii'))


def encrypt_api_key(env, plaintext):
    """Encrypt an API key for storage. Idempotent if already encrypted."""
    if not plaintext:
        return plaintext
    if plaintext.startswith(ENCRYPTION_PREFIX):
        return plaintext
    token = _get_or_create_fernet(env).encrypt(plaintext.encode('utf-8')).decode('ascii')
    return ENCRYPTION_PREFIX + token


def decrypt_api_key(env, ciphertext):
    """Decrypt a stored API key. Returns empty string on failure."""
    if not ciphertext:
        return ''
    if not ciphertext.startswith(ENCRYPTION_PREFIX):
        return ciphertext
    try:
        token = ciphertext[len(ENCRYPTION_PREFIX):].encode('ascii')
        return _get_or_create_fernet(env).decrypt(token).decode('utf-8')
    except InvalidToken:
        _logger.error('Failed to decrypt IA provider API key — check encryption key integrity.')
        return ''
    except Exception:
        _logger.exception('Unexpected error decrypting IA provider API key.')
        return ''


def mask_api_key(value):
    """Return a masked representation for display."""
    if not value:
        return ''
    plain = value
    if value.startswith(ENCRYPTION_PREFIX):
        plain = '••••••••'
    if len(plain) <= 8:
        return '••••••••'
    return plain[:4] + '••••' + plain[-4:]
