"""Tests for provider and agent layer contracts (models + protocol conformance)."""

from collections.abc import AsyncIterator

import pytest
from pydantic import ValidationError

from atlas.agents import Agent, AgentResult, AgentSpec, AgentTask, AgentTaskStatus
from atlas.providers import Provider, ProviderInfo, ProviderKind
from atlas.providers.ai import (
    AIProvider,
    CompletionChunk,
    CompletionRequest,
    Message,
    MessageRole,
    ToolCall,
    ToolSpec,
)
from atlas.providers.ocr import OcrRegion, OcrResult
from atlas.providers.storage import QueryMatch, VectorRecord
from atlas.providers.stt import STTProvider, TranscriptSegment
from atlas.providers.tts import AudioChunk, SpeechRequest, TTSProvider


class TestProviderModels:
    def test_provider_info_validation(self) -> None:
        info = ProviderInfo(provider_id="cartesia", kind=ProviderKind.TTS, display_name="Cartesia")
        assert info.requires_network is True
        with pytest.raises(ValidationError):
            ProviderInfo(provider_id="Bad Id!", kind=ProviderKind.AI, display_name="x")

    def test_completion_request_and_chunks(self) -> None:
        request = CompletionRequest(
            messages=(Message(role=MessageRole.USER, content="hi"),),
            tools=(ToolSpec(name="open_application", description="Open an app."),),
        )
        assert request.model is None
        chunk = CompletionChunk(
            tool_call=ToolCall(call_id="c1", name="open_application", arguments={"name": "code"})
        )
        assert chunk.tool_call is not None and chunk.tool_call.name == "open_application"
        assert CompletionChunk(finished=True, usage={"input_tokens": 12}).finished

    def test_speech_models(self) -> None:
        segment = TranscriptSegment(text="hello atlas", is_final=True, confidence=0.93)
        assert segment.is_final
        with pytest.raises(ValidationError):
            TranscriptSegment(text="x", confidence=1.5)
        chunk = AudioChunk(data=b"\x00\x01", final=True)
        assert chunk.sample_rate == 24000
        with pytest.raises(ValidationError):
            SpeechRequest(text="hi", speed=0.0)

    def test_ocr_and_storage_models(self) -> None:
        result = OcrResult(regions=(OcrRegion(text="OK", bbox=(0, 0, 10, 10)),), full_text="OK")
        assert result.regions[0].bbox == (0, 0, 10, 10)
        record = VectorRecord(record_id="m1", document="user prefers brief answers")
        assert QueryMatch(record=record, score=0.87).score == pytest.approx(0.87)


class _FakeCartesia:
    """One fake satisfying Provider + STT + TTS — Cartesia's future shape."""

    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(provider_id="cartesia", kind=ProviderKind.STT, display_name="Cartesia")

    async def open(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def transcribe(self, audio: AsyncIterator[bytes]) -> AsyncIterator[TranscriptSegment]:
        async for _chunk in audio:
            yield TranscriptSegment(text="...", is_final=False)

    async def synthesize(self, requests: AsyncIterator[SpeechRequest]) -> AsyncIterator[AudioChunk]:
        async for _request in requests:
            yield AudioChunk(data=b"", final=True)


class _FakeOpenAI:
    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(provider_id="openai", kind=ProviderKind.AI, display_name="OpenAI")

    async def open(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def complete(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        yield CompletionChunk(text="hello", finished=True)


class TestProtocolConformance:
    def test_cartesia_shape_satisfies_stt_and_tts(self) -> None:
        fake = _FakeCartesia()
        assert isinstance(fake, Provider)
        assert isinstance(fake, STTProvider)
        assert isinstance(fake, TTSProvider)

    def test_openai_shape_satisfies_ai_provider(self) -> None:
        fake = _FakeOpenAI()
        assert isinstance(fake, Provider)
        assert isinstance(fake, AIProvider)

    async def test_fake_streams_flow(self) -> None:
        async def one_message() -> AsyncIterator[CompletionRequest]:
            yield CompletionRequest(messages=(Message(role=MessageRole.USER, content="hi"),))

        chunks = [c async for c in _FakeOpenAI().complete(await anext(one_message()))]
        assert chunks[-1].finished


class TestAgentContracts:
    def test_agent_spec_least_privilege_default(self) -> None:
        spec = AgentSpec(
            name="research",
            role_description="Web research with citations.",
            prompt_pack="reasoning",
        )
        assert spec.capabilities == ()
        assert spec.memory_scope == "none"
        with pytest.raises(ValidationError):
            AgentSpec(name="Bad Name", role_description="x", prompt_pack="p")

    def test_task_and_result_roundtrip(self) -> None:
        task = AgentTask(agent="planner", objective="organize downloads folder")
        result = AgentResult(
            task_id=task.task_id,
            status=AgentTaskStatus.NEEDS_ESCALATION,
            reason="requires delete_file outside my scope",
        )
        assert result.status is AgentTaskStatus.NEEDS_ESCALATION

    def test_fake_agent_satisfies_protocol(self) -> None:
        class FakeAgent:
            @property
            def spec(self) -> AgentSpec:
                return AgentSpec(name="echo", role_description="Echo.", prompt_pack="system")

            async def handle(self, task: AgentTask) -> AgentResult:
                return AgentResult(task_id=task.task_id, status=AgentTaskStatus.SUCCEEDED)

        assert isinstance(FakeAgent(), Agent)
