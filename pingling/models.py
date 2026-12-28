"""Pydantic v2 domain models for Pingling v0.3.0."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class AppSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    llm_base_url: str = "http://127.0.0.1:11434"
    llm_model: str = "qwen2.5:7b"
    llm_api_key: str = "local"
    llm_temperature: float = Field(default=0.7, ge=0.0, le=1.5)
    llm_timeout_sec: float = Field(default=60.0, ge=2.0, le=300.0)
    proactive_enabled: bool = True
    realistic_pace: bool = True
    muted_personas: list[str] = Field(default_factory=list)


class SettingsUpdateRequest(BaseModel):
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_temperature: float | None = Field(default=None, ge=0.0, le=1.5)
    llm_timeout_sec: float | None = Field(default=None, ge=2.0, le=300.0)
    proactive_enabled: bool | None = None
    realistic_pace: bool | None = None
    muted_personas: list[str] | None = None


class LLMProbeRequest(BaseModel):
    llm_base_url: str | None = None
    llm_api_key: str | None = None


class LLMProbeResult(BaseModel):
    reachable: bool
    base_url: str
    models: list[str] = Field(default_factory=list)
    latency_ms: float | None = None
    error: str | None = None


class SendMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class WordClickRequest(BaseModel):
    item_id: str = Field(min_length=1, max_length=128)


class MemoryExtractionResult(BaseModel):
    new_facts: list[str] = Field(default_factory=list)


class ProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    age: int | None = Field(default=None, ge=10, le=120)
    gender: str | None = None
    about: str | None = Field(default=None, max_length=140)
    role: str | None = Field(default=None, max_length=160)
    onboarded: bool | None = None


class AvatarUploadRequest(BaseModel):
    data_url: str = Field(min_length=20, max_length=7_500_000)
