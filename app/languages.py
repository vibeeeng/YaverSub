from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    code: str
    label_tr: str
    prompt_name: str


LANGUAGES: tuple[Language, ...] = (
    Language(code="tr", label_tr="Turkish", prompt_name="Turkish"),
    Language(code="en", label_tr="English", prompt_name="English"),
    Language(code="de", label_tr="German", prompt_name="German"),
    Language(code="fr", label_tr="French", prompt_name="French"),
    Language(code="es", label_tr="Spanish", prompt_name="Spanish"),
    Language(code="it", label_tr="Italian", prompt_name="Italian"),
    Language(code="pt", label_tr="Portuguese", prompt_name="Portuguese"),
    Language(code="nl", label_tr="Dutch", prompt_name="Dutch"),
    Language(code="ar", label_tr="Arabic", prompt_name="Arabic"),
    Language(code="ru", label_tr="Russian", prompt_name="Russian"),
    Language(code="uk", label_tr="Ukrainian", prompt_name="Ukrainian"),
    Language(code="fa", label_tr="Persian", prompt_name="Persian"),
    Language(code="ja", label_tr="Japanese", prompt_name="Japanese"),
    Language(code="ko", label_tr="Korean", prompt_name="Korean"),
    Language(code="zh", label_tr="Chinese", prompt_name="Chinese"),
)

_PROMPT_NAMES_BY_CODE = {language.code: language.prompt_name for language in LANGUAGES}


def language_prompt_name(code: str) -> str:
    normalized = code.strip().lower()
    return _PROMPT_NAMES_BY_CODE.get(normalized, code)
