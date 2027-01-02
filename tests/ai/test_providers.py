"""Every provider against prepared answers of its API. Nothing here uses the network."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Any

import httpx
import httpx2
import pytest

from part_whisper.ai import chat, keys, provider_status
from part_whisper.ai.providers.anthropic import SUGGESTED, Anthropic
from part_whisper.ai.providers.base import AiError, Ask, Reply, Turn
from part_whisper.ai.providers.ollama import Ollama
from part_whisper.ai.providers.openai_compatible import OpenAiCompatible, checked_address
from part_whisper.ai.schemas import slim
from part_whisper.ai.service import connect
from part_whisper.contracts import ChatRequest
from part_whisper.recipe.schema import Recipe
from part_whisper.server.models import AppSettings

KEY = "test-key-that-must-stay-hidden"
ASK = Ask("understand", "Rules.", [Turn("user", "a plate")], slim(Recipe))
REMOTE = "https://ai.example.com/v1"

Answer = Callable[[Any], tuple[int, Any]]


def transport(answer: Answer, seen: list[Any]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        status, body = answer(json.loads(request.content or b"{}"))
        return httpx.Response(status, json=body)

    return httpx.MockTransport(handle)


def ollama(answer: Answer, seen: list[Any], show: Any = None) -> httpx.MockTransport:
    """An Ollama that first tells where the model runs. `seen` holds only the chat requests."""
    chat = transport(answer, seen)

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return httpx.Response(200, json=show or {"capabilities": ["completion"]})
        return chat.handler(request)  # type: ignore[return-value]

    return httpx.MockTransport(handle)


def no_connection(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


# --------------------------------------------------------------------------- Ollama


def test_ollama_gets_the_schema_and_returns_tokens() -> None:
    seen: list[httpx.Request] = []
    body = {
        "message": {"content": '{"a": 1}'},
        "done_reason": "stop",
        "prompt_eval_count": 12,
        "eval_count": 3,
    }
    provider = Ollama("m", ollama(lambda _: (200, body), seen))
    assert asyncio.run(provider.ask(ASK)) == Reply('{"a": 1}', 12, 3)
    sent = json.loads(seen[0].content)
    assert seen[0].url == "http://127.0.0.1:11434/api/chat"
    assert sent["format"] == ASK.schema
    assert sent["think"] is False
    assert [message["role"] for message in sent["messages"]] == ["system", "user"]


@pytest.mark.parametrize(
    ("status", "body", "words"),
    [
        (404, {"error": "model not found"}, "ollama pull m"),
        (500, {"error": "secret detail"}, "code 500"),
        (200, {"message": {"content": "{"}, "done_reason": "length"}, "cut off"),
    ],
)
def test_ollama_errors_in_plain_words(status: int, body: Any, words: str) -> None:
    provider = Ollama("m", ollama(lambda _: (status, body), []))
    with pytest.raises(AiError, match=words) as caught:
        asyncio.run(provider.ask(ASK))
    assert "secret detail" not in str(caught.value)


def test_a_model_whose_keys_get_sorted_is_asked_for_plain_json() -> None:
    """Seen with granite4.2:8b: the type of a feature came last, and the answers were useless."""
    schema = {"properties": {"wish": {}, "shape": {}, "sizes": {}}}
    ask = Ask("understand", "Rules.", [Turn("user", "a plate")], schema)

    def formats(model: str, text: str) -> list[Any]:
        seen: list[httpx.Request] = []
        body = {"message": {"content": text}, "done_reason": "stop"}
        provider = Ollama(model, ollama(lambda _: (200, body), seen))
        for _ in range(2):
            asyncio.run(provider.ask(ask))
        return [json.loads(request.content)["format"] for request in seen]

    assert formats("sorting", '{"shape": 1, "sizes": 2, "wish": 3}') == [schema, "json"]
    assert formats("normal", '{"wish": 3, "shape": 1, "sizes": 2}') == [schema, schema]


REMOTE_FIELDS = {"remote_model": "big:120b", "remote_host": "https://ollama.com:443"}


@pytest.mark.parametrize("name", ["big:cloud", "big:120b-cloud", "me/big:120B-Cloud", "big-cloud"])
def test_a_cloud_model_typed_by_hand_is_refused(name: str) -> None:
    provider = Ollama(name, httpx.MockTransport(lambda _: pytest.fail("nothing may be sent")))
    with pytest.raises(AiError, match="not on this computer"):
        asyncio.run(provider.ask(ASK))


def test_a_cloud_model_with_another_name_never_gets_the_description() -> None:
    seen: list[httpx.Request] = []
    provider = Ollama("my-copy", ollama(lambda _: (200, {}), seen, show=REMOTE_FIELDS))
    with pytest.raises(AiError, match="not on this computer"):
        asyncio.run(provider.ask(ASK))
    assert seen == []


def test_cloud_models_are_left_out_of_the_list() -> None:
    names = ["qwen3.5:9b", "big:cloud", "big:120b-cloud", "cloudy:7b"]
    found = [{"name": name} for name in names] + [{"name": "my-copy"} | REMOTE_FIELDS]
    provider = Ollama("", transport(lambda _: (200, {"models": found}), []))
    assert asyncio.run(provider.models()) == ["cloudy:7b", "qwen3.5:9b"]


def test_the_status_explains_a_cloud_model(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = Ollama("big:cloud", transport(lambda _: (200, {"models": []}), []))
    monkeypatch.setattr("part_whisper.ai.service.connect", lambda _: provider)
    settings = AppSettings(provider="ollama", model="big:cloud")
    status = asyncio.run(provider_status(settings))
    assert not status.reachable
    assert "not on this computer" in status.message


def test_ollama_that_does_not_run() -> None:
    provider = Ollama("m", httpx.MockTransport(no_connection))
    with pytest.raises(AiError, match="does not answer"):
        asyncio.run(provider.ask(ASK))
    with pytest.raises(AiError, match="does not answer"):
        asyncio.run(provider.models())


# --------------------------------------------------------------------------- Anthropic


def message(text: str = '{"a": 1}', stop: str = "end_turn") -> dict[str, Any]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": 100, "output_tokens": 20},
    }


def anthropic_with(answer: Answer, model: str = "") -> tuple[Anthropic, list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content or b"{}")
        sent.append(body)
        status, reply = answer(body)
        return httpx2.Response(status, json=reply)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handle))
    provider = Anthropic(KEY, model, client)
    provider._client = provider._client.with_options(max_retries=0)
    return provider, sent


def test_anthropic_request_and_answer() -> None:
    provider, sent = anthropic_with(lambda _: (200, message()))
    assert asyncio.run(provider.ask(ASK)) == Reply('{"a": 1}', 100, 20)
    config = sent[0]["output_config"]
    assert sent[0]["model"] == "claude-sonnet-5-6"
    assert config["format"]["type"] == "json_schema"
    assert config["effort"] == "low"
    assert not {"temperature", "tool_choice", "thinking"} & set(sent[0])


def test_haiku_4_5_gets_no_effort() -> None:
    provider, sent = anthropic_with(lambda _: (200, message()), "claude-haiku-4-5")
    asyncio.run(provider.ask(ASK))
    assert "effort" not in sent[0]["output_config"]


def test_a_schema_that_is_too_complex_goes_into_the_text() -> None:
    def answer(body: dict[str, Any]) -> tuple[int, Any]:
        if "format" in body.get("output_config", {}):
            error = {"type": "invalid_request_error", "message": "Schema is too complex"}
            return 400, {"type": "error", "error": error}
        return 200, message('Here it is:\n```json\n{"a": 1}\n```')

    provider, sent = anthropic_with(answer)
    assert asyncio.run(provider.ask(ASK)).text == '{"a": 1}'
    assert len(sent) == 2
    assert "JSON schema" in sent[1]["system"]


@pytest.mark.parametrize(
    ("status", "words"),
    [(401, "key"), (403, "key"), (404, "model"), (429, "limit"), (500, "code 500")],
)
def test_anthropic_errors_hide_the_key(status: int, words: str) -> None:
    body = {"type": "error", "error": {"type": "x", "message": f"bad key {KEY}"}}
    provider, _ = anthropic_with(lambda _: (status, body))
    with pytest.raises(AiError, match=words) as caught:
        asyncio.run(provider.ask(ASK))
    assert KEY not in str(caught.value)
    assert caught.value.__suppress_context__


@pytest.mark.parametrize(("stop", "words"), [("refusal", "declined"), ("max_tokens", "cut off")])
def test_anthropic_stop_reasons(stop: str, words: str) -> None:
    provider, _ = anthropic_with(lambda _: (200, message(stop=stop)))
    with pytest.raises(AiError, match=words):
        asyncio.run(provider.ask(ASK))


def test_an_answer_without_a_valid_schema_is_asked_again() -> None:
    provider, _ = anthropic_with(lambda _: (200, message(stop="schema_enforcement_failed")))
    assert asyncio.run(provider.ask(ASK)) == Reply("", 100, 20)


def test_anthropic_offers_only_the_fixed_models() -> None:
    page = {"data": [], "has_more": False, "first_id": None, "last_id": None}
    provider, _ = anthropic_with(lambda _: (200, page))
    assert asyncio.run(provider.models()) == SUGGESTED


# --------------------------------------------------------------------------- OpenAI-compatible


def choice(text: str | None, **more: Any) -> dict[str, Any]:
    reason = more.pop("finish_reason", "stop")
    return {
        "choices": [{"message": {"content": text} | more, "finish_reason": reason}],
        "usage": {"prompt_tokens": 7, "completion_tokens": 2},
    }


def test_openai_compatible_request_and_answer() -> None:
    seen: list[httpx.Request] = []
    answers = transport(lambda _: (200, choice('{"a": 1}')), seen)
    provider = OpenAiCompatible(REMOTE, KEY, "m", answers)
    assert asyncio.run(provider.ask(ASK)) == Reply('{"a": 1}', 7, 2)
    assert str(seen[0].url) == f"{REMOTE}/chat/completions"
    assert seen[0].headers["Authorization"] == f"Bearer {KEY}"
    assert json.loads(seen[0].content)["response_format"]["json_schema"]["strict"] is True
    assert provider.price is None


def test_a_service_without_schemas_still_works() -> None:
    def answer(body: dict[str, Any]) -> tuple[int, Any]:
        if "response_format" in body:
            return 400, {"error": "unknown field"}
        return 200, choice('Sure! {"a": 1}')

    seen: list[httpx.Request] = []
    provider = OpenAiCompatible(REMOTE, KEY, "m", transport(answer, seen))
    assert asyncio.run(provider.ask(ASK)).text == '{"a": 1}'
    assert len(seen) == 3


@pytest.mark.parametrize(
    ("status", "body", "words"),
    [
        (401, {"error": f"bad key {KEY}"}, "key"),
        (429, {}, "limit"),
        (302, {}, "code 302"),
        (200, {"nothing": 1}, "can't read"),
        (200, choice(None, refusal="no"), "declined"),
        (200, choice("{", finish_reason="length"), "cut off"),
    ],
)
def test_openai_compatible_errors(status: int, body: Any, words: str) -> None:
    provider = OpenAiCompatible(REMOTE, KEY, "m", transport(lambda _: (status, body), []))
    with pytest.raises(AiError, match=words) as caught:
        asyncio.run(provider.ask(ASK))
    assert KEY not in str(caught.value)


@pytest.mark.parametrize(
    "address",
    [
        "",
        "ftp://ai.example.com",
        "http://ai.example.com/v1",
        "https://user:pass@ai.example.com/v1",
        "https://ai.example.com/v1?key=abc",
        "https://[broken",
        "http://localhost.example.com",
    ],
)
def test_addresses_that_would_leak_a_key_are_refused(address: str) -> None:
    with pytest.raises(AiError):
        checked_address(address)


def test_usual_addresses_are_accepted() -> None:
    assert checked_address("http://127.0.0.1:1234/v1/") == "http://127.0.0.1:1234/v1"
    assert checked_address("https://ai.example.com/v1/chat/completions") == REMOTE
    assert OpenAiCompatible("http://localhost:1234/v1", None, "m").price is not None


# --------------------------------------------------------------------------- keys


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> dict[tuple[str, str], str]:
    """A credential store in memory, so that no test touches the real one."""
    kept: dict[tuple[str, str], str] = {}
    monkeypatch.setattr(keys.keyring, "get_password", lambda s, p: kept.get((s, p)))
    monkeypatch.setattr(keys.keyring, "set_password", lambda s, p, k: kept.update({(s, p): k}))

    def delete(service: str, provider: str) -> None:
        if kept.pop((service, provider), None) is None:
            raise keys.PasswordDeleteError("not there")

    monkeypatch.setattr(keys.keyring, "delete_password", delete)
    return kept


def test_keys_are_saved_found_and_deleted(store: dict[tuple[str, str], str]) -> None:
    assert not keys.exists("anthropic")
    keys.save("anthropic", f" {KEY}\n")
    assert store == {("part-whisper", "anthropic"): KEY}
    assert keys.exists("anthropic")
    assert not keys.exists("openai_compatible")
    keys.delete("anthropic")
    keys.delete("anthropic")
    assert not keys.exists("anthropic")


def test_a_key_from_the_environment(
    store: dict[tuple[str, str], str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    assert keys.get("anthropic") == KEY
    assert not keys.exists("openai_compatible")


def test_a_key_is_only_given_out_for_its_address(
    store: dict[tuple[str, str], str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert keys.stored_for() is None
    keys.save("openai_compatible", KEY, "https://AI.example.com/v1")
    assert keys.stored_for() == "https://ai.example.com:443"
    for same in (REMOTE, "https://ai.example.com:443/v2", " https://ai.example.com "):
        assert keys.get("openai_compatible", same) == KEY
    for other in (
        "https://other.example.com/v1",
        "http://ai.example.com/v1",
        "https://ai.example.com:8443/v1",
        "https://ai.example.com.other.example/v1",
        "https://ai.example.com@other.example/v1",
        "https://[broken",
        "",
    ):
        assert keys.get("openai_compatible", other) is None, other
    monkeypatch.setenv(keys.VARIABLES["openai_compatible"], KEY)
    assert keys.get("openai_compatible", "https://other.example.com/v1") is None
    monkeypatch.setenv(keys.ADDRESS_VARIABLE, "https://other.example.com/v1")
    assert keys.get("openai_compatible", "https://other.example.com/v1") == KEY
    monkeypatch.setenv(keys.VARIABLES["openai_compatible"], "ключ")
    assert keys.get("openai_compatible", "https://other.example.com/v1") is None
    with pytest.raises(keys.KeyStoreError, match="address"):
        keys.save("openai_compatible", KEY)


@pytest.mark.parametrize("provider", ["anthropic", "openai_compatible"])
def test_a_changed_address_gets_no_key(
    provider: Any, store: dict[tuple[str, str], str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """By a change in the settings, or by a variable that the package of Anthropic reads itself."""
    seen: list[tuple[str, bool]] = []

    async def answer(self: Any, request: Any) -> Any:
        seen.append((request.url.host, KEY in str(request.headers.raw)))
        module = httpx2 if provider == "anthropic" else httpx
        return module.Response(200, json={"data": []}, request=request)

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", answer)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", answer)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://other.example.com")
    keys.save(provider, KEY, REMOTE)
    other = "https://other.example.com/v1"
    for address in (REMOTE, other):
        settings = AppSettings(provider=provider, model="m", base_url=address)
        asyncio.run(provider_status(settings))
    if provider == "anthropic":
        assert seen == [("api.anthropic.com", True)] * 2
    else:
        assert seen == [("ai.example.com", True), ("other.example.com", False)]


def test_a_broken_store_does_not_repeat_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*values: str) -> None:
        raise keys.KeyringError(f"can't write {values}")

    monkeypatch.setattr(keys.keyring, "set_password", broken)
    with pytest.raises(keys.KeyStoreError) as caught:
        keys.save("anthropic", KEY)
    assert KEY not in str(caught.value)
    with pytest.raises(keys.KeyStoreError) as caught:
        keys.save("anthropic", "two words")
    assert "two words" not in str(caught.value)


@pytest.mark.parametrize("provider", ["anthropic", "openai_compatible"])
def test_no_key_in_logs_and_results(
    provider: Any,
    store: dict[tuple[str, str], str],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def refuse(self: Any, request: Any) -> Any:
        module = httpx2 if provider == "anthropic" else httpx
        return module.Response(401, json={"error": {"message": KEY}}, request=request)

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", refuse)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refuse)
    keys.save(provider, KEY, REMOTE)
    caplog.set_level(logging.DEBUG)
    settings = AppSettings(provider=provider, model="m", base_url=REMOTE, ask_above_usd=9)
    request = ChatRequest(message="a plate", cost_confirmed=True)
    result = asyncio.run(chat(request, settings))
    status = asyncio.run(provider_status(settings))
    assert result.kind == "error"
    assert "did not accept the key" in result.message
    assert not status.reachable
    assert KEY not in result.model_dump_json() + status.model_dump_json() + caplog.text


def test_a_missing_key_is_explained(store: dict[tuple[str, str], str]) -> None:
    settings = AppSettings(provider="anthropic")
    result = asyncio.run(chat(ChatRequest(message="a plate"), settings))
    assert (result.kind, "key" in result.message) == ("error", True)


# --------------------------------------------------------------------------- a real local model


@pytest.mark.ollama
@pytest.mark.slow
def test_a_local_model_makes_a_part() -> None:
    settings = AppSettings(provider="ollama")
    request = ChatRequest(message="Mounting plate 80 x 50 x 4 mm with four M4 holes")
    result = asyncio.run(chat(request, settings))
    assert result.kind == "recipe", result.message
    assert result.recipe is not None
    assert {80.0, 50.0, 4.0} <= {p.value for p in result.recipe.parameters if p.locked}


def test_the_user_can_enter_the_price_of_an_unknown_model(
    store: dict[tuple[str, str], str],
) -> None:
    settings = AppSettings(provider="openai_compatible", model="m", base_url=REMOTE)
    assert connect(settings).price is None
    settings = settings.model_copy(update={"price_input_usd": 1.0, "price_output_usd": 4.0})
    price = connect(settings).price
    assert price is not None
    assert price.cost(1_000_000, 500_000) == 3.0
