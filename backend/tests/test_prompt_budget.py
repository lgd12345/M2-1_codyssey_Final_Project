"""Model-facing prompts stay English and bounded, and their static prefix stays cacheable. No database, no LLM."""
import json
import logging
from pathlib import Path

import pytest
from pydantic_ai.usage import RunUsage

from app.agent_rag.llm import log_usage, prompt_cache_settings
from app.agent_rag.settings import AgentSettings
from app.mail.routes import MAIL_SYSTEM
from app.service_requests import chat
from app.service_requests.analyzer import INSTRUCTIONS, build_prompt

STATIC = {'analysis': INSTRUCTIONS, 'chat': chat.SYSTEM, 'mail': MAIL_SYSTEM}
# Measured with o200k_base on the English text: 852 / 645 / 157 tokens. The ceilings leave room for edits, not for a rewrite.
TOKEN_CEILING = {'analysis': 1000, 'chat': 750, 'mail': 200}


def settings(**change):
    return AgentSettings('http://llm', 'key', 'model', 60, 'postgres://x', Path('cache'), 150, **change)


@pytest.mark.parametrize('name', STATIC)
def test_static_instructions_are_english_with_only_the_required_korean_labels(name):
    text = STATIC[name]
    korean = {character for character in text if ord(character) > 127}
    assert korean <= set('높음중간낮'), korean  # the output level values are the stored enum, not prose


@pytest.mark.parametrize('name', STATIC)
def test_static_instructions_stay_within_the_token_ceiling(name):
    tiktoken = pytest.importorskip('tiktoken')
    assert len(tiktoken.get_encoding('o200k_base').encode(STATIC[name])) <= TOKEN_CEILING[name]


def test_user_visible_output_is_still_requested_in_korean():
    assert 'Korean' in INSTRUCTIONS and 'Korean' in chat.SYSTEM and 'Korean' in MAIL_SYSTEM
    assert '높음, 중간 or 낮음' in INSTRUCTIONS  # the stored level enum is unchanged


def test_dynamic_prompt_labels_are_english_and_values_are_untouched():
    prompt = build_prompt({'message': 'ATC 멈춤', 'reason': '공구 교환 이상', 'alarm_numbers': ['2023'], 'machine': 'F400',
                           'nc_series': '다른 NC-1'})
    assert 'Machine: F400' in prompt and 'Reason: 공구 교환 이상' in prompt and 'Alarm/error numbers: 2023' in prompt
    assert 'Customer reference info (unverified)' in prompt and '다른 NC-1' in prompt
    assert prompt.rstrip().endswith('ATC 멈춤\n</request_message>')


def test_chat_request_context_has_english_labels_and_customer_text_last_in_its_block():
    row = {'status': '처리 중', 'reason': '공구 교환 이상', 'message': 'ATC 멈춤', 'equipment_snapshot': {'machine': 'F400'},
           'result': {'summary': '요약', 'causes': [{'title': '원인'}],
                      'identifier_checks': [{'kind': 'alarm_number', 'value': '2023', 'status': 'found'}]}}
    context = chat.request_context('CLM-001', row)
    for expected in ('Request: CLM-001', 'Status: 처리 중', 'Machine: F400', 'Reason: 공구 교환 이상', 'Cause candidates: 원인',
                     'Identifier lookups: alarm_number 2023: found'):
        assert expected in context


def test_chat_agent_prefix_does_not_depend_on_the_request():
    def prefix(number):
        tools = chat.ChatTools(settings())
        tools.request_number = number
        agent = chat.build_agent(tools)
        definitions = sorted(agent._function_toolset.tools.values(), key=lambda tool: tool.name)
        schema = [(tool.name, tool.tool_def.description, tool.tool_def.parameters_json_schema) for tool in definitions]
        return agent._instructions, json.dumps(schema, sort_keys=True)

    assert prefix(1) == prefix(2)
    assert 'CLM-' not in prefix(1)[0]


def test_prompt_cache_key_is_per_feature_and_only_sent_when_configured():
    assert prompt_cache_settings(settings()) == prompt_cache_settings(settings(), 'chat') == {}
    keyed = settings(llm_prompt_cache_key='demo')
    assert prompt_cache_settings(keyed) == {'openai_prompt_cache_key': 'demo'}  # analysis keeps the configured key
    assert prompt_cache_settings(keyed, 'chat') == {'openai_prompt_cache_key': 'demo-chat'}
    assert prompt_cache_settings(keyed, 'mail') == {'openai_prompt_cache_key': 'demo-mail'}
    tools = chat.ChatTools(settings())
    assert 'openai_prompt_cache_key' not in (chat.build_agent(tools, settings()).model_settings or {})
    assert chat.build_agent(tools, keyed).model_settings == {'openai_prompt_cache_key': 'demo-chat'}


def test_chat_and_mail_usage_with_cache_hits_is_logged_as_counts_only(caplog):
    logger = logging.getLogger('app.test.usage')
    with caplog.at_level(logging.INFO, logger=logger.name):
        log_usage(logger, 'chat', RunUsage(requests=2, tool_calls=1, input_tokens=1500, output_tokens=40, cache_read_tokens=1024))
    line = caplog.records[0].getMessage()
    assert line == 'chat usage: requests=2 tool_calls=1 input_tokens=1500 output_tokens=40 cache_read_tokens=1024'


def test_tool_notes_returned_to_the_model_are_english():
    tools = chat.ChatTools(settings(), policy=chat.ContextPolicy(max_tool_calls=1))
    first = tools._gate('x', {'a': 1})
    assert first is None
    tools._served_ok('x', {'a': 1})
    assert tools._gate('x', {'a': 1})['note'] == 'You already made this exact call. Use the earlier result.'
    assert 'Tool call limit reached' in tools._gate('y', {})['note']
