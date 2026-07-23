from pydantic import BaseModel


DEFAULT_TRANSLATION_MODEL = "qwen/qwen3-32b"

TRANSLATION_MODELS = (
    "qwen/qwen3-32b",
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
    "llama-3.1-8b-instant",
    "llama-3.3-70b-versatile",
)

TRANSLATION_FALLBACK_ORDER = (
    "qwen/qwen3-32b",
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
    "llama-3.1-8b-instant",
    "llama-3.3-70b-versatile",
)


class TranslationModelLimits(BaseModel):
    requests_per_minute: int
    tokens_per_minute: int
    requests_per_day: int
    tokens_per_day: int


TRANSLATION_MODEL_LIMITS: dict[str, TranslationModelLimits] = {
    "qwen/qwen3-32b": TranslationModelLimits(
        requests_per_minute=60,
        tokens_per_minute=6000,
        requests_per_day=1000,
        tokens_per_day=500_000,
    ),
    "openai/gpt-oss-20b": TranslationModelLimits(
        requests_per_minute=30,
        tokens_per_minute=8000,
        requests_per_day=1000,
        tokens_per_day=200_000,
    ),
    "openai/gpt-oss-120b": TranslationModelLimits(
        requests_per_minute=30,
        tokens_per_minute=8000,
        requests_per_day=1000,
        tokens_per_day=200_000,
    ),
    "llama-3.1-8b-instant": TranslationModelLimits(
        requests_per_minute=30,
        tokens_per_minute=6000,
        requests_per_day=14_400,
        tokens_per_day=500_000,
    ),
    "llama-3.3-70b-versatile": TranslationModelLimits(
        requests_per_minute=30,
        tokens_per_minute=12_000,
        requests_per_day=1000,
        tokens_per_day=100_000,
    ),
}

DEFAULT_TRANSLATION_MODEL_LIMITS = TranslationModelLimits(
    requests_per_minute=30,
    tokens_per_minute=6000,
    requests_per_day=1000,
    tokens_per_day=100_000,
)


class TranslationModelCatalog(BaseModel):
    default_model: str
    models: list[str]
    fallback_order: list[str]
    limits: dict[str, TranslationModelLimits]


def translation_model_catalog() -> TranslationModelCatalog:
    return TranslationModelCatalog(
        default_model=DEFAULT_TRANSLATION_MODEL,
        models=list(TRANSLATION_MODELS),
        fallback_order=list(TRANSLATION_FALLBACK_ORDER),
        limits={model: TRANSLATION_MODEL_LIMITS[model] for model in TRANSLATION_MODELS},
    )


def validate_translation_model(model_id: str) -> str:
    if model_id not in TRANSLATION_MODELS:
        raise ValueError(f"Unknown translation model: {model_id}")
    return model_id


def configured_translation_model(configured_model: str | None) -> str:
    if configured_model in TRANSLATION_MODELS:
        return configured_model
    return DEFAULT_TRANSLATION_MODEL


def fallback_chain_for(selected_model: str) -> list[str]:
    validate_translation_model(selected_model)
    chain = [selected_model]
    chain.extend(model for model in TRANSLATION_FALLBACK_ORDER if model != selected_model)
    return chain


def limits_for_model(model_id: str) -> TranslationModelLimits:
    return TRANSLATION_MODEL_LIMITS.get(model_id, DEFAULT_TRANSLATION_MODEL_LIMITS)
