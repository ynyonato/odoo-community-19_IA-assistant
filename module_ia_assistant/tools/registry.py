# -*- coding: utf-8 -*-
"""
IA Tool Registry — manages available tools and executes them.

Each tool is a callable registered with:
  - name: unique identifier (e.g. 'create_contact')
  - description: human-readable description for the IA
  - parameters: JSON Schema dict of accepted parameters
  - execute: callable(env, **kwargs) -> dict (result)
"""

import json
import logging

_logger = logging.getLogger(__name__)

# Global registry: { tool_name: { name, description, parameters, execute } }
_registry = {}


def register(name, description, parameters, execute):
    """Register a tool the IA can call."""
    _registry[name] = {
        'name': name,
        'description': description,
        'parameters': parameters,
        'execute': execute,
    }
    _logger.info('IA Tool registered: %s', name)


def get_all_tools():
    """Return list of tools (Odoo env not needed for definitions)."""
    return [
        {
            'name': t['name'],
            'description': t['description'],
            'parameters': t['parameters'],
        }
        for t in _registry.values()
    ]


def get_anthropic_tools():
    """Return tools formatted for Anthropic API."""
    tools = []
    for t in _registry.values():
        tools.append({
            'name': t['name'],
            'description': t['description'],
            'input_schema': t['parameters'],
        })
    return tools


def get_openai_tools():
    """Return tools formatted for OpenAI API."""
    tools = []
    for t in _registry.values():
        tools.append({
            'type': 'function',
            'function': {
                'name': t['name'],
                'description': t['description'],
                'parameters': t['parameters'],
            },
        })
    return tools


def get_gemini_tools():
    """Return tools formatted for Gemini API (function declarations)."""
    from google.genai import types as genai_types

    declarations = []
    for t in _registry.values():
        declarations.append(
            genai_types.FunctionDeclaration(
                name=t['name'],
                description=t['description'],
                parameters=json.dumps(t['parameters']),
            )
        )
    return genai_types.Tool(function_declarations=declarations)


def execute_tool(env, tool_name, arguments):
    """Execute a registered tool and return the result."""
    tool = _registry.get(tool_name)
    if not tool:
        raise ValueError('Unknown tool: %s' % tool_name)

    _logger.info('IA Tool executing: %s(%s)', tool_name, arguments)
    try:
        result = tool['execute'](env, **arguments)
        _logger.info('IA Tool result: %s → %s', tool_name, str(result)[:200])
        return result
    except Exception as err:
        _logger.exception('IA Tool failed: %s', tool_name)
        return {'error': str(err)}
