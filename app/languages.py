from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    code: str
    label_tr: str
    prompt_name: str


LANGUAGES: tuple[Language, ...] = (
    Language(code="tr", label_tr="Turkce", prompt_name="Turkish"),
    Language(code="en", label_tr="Ingilizce", prompt_name="English"),
    Language(code="de", label_tr="Almanca", prompt_name="German"),
    Language(code="fr", label_tr="Fransizca", prompt_name="French"),
    Language(code="es", label_tr="Ispanyolca", prompt_name="Spanish"),
    Language(code="it", label_tr="Italyanca", prompt_name="Italian"),
    Language(code="pt", label_tr="Portekizce", prompt_name="Portuguese"),
    Language(code="nl", label_tr="Hollandaca", prompt_name="Dutch"),
    Language(code="ar", label_tr="Arapca", prompt_name="Arabic"),
    Language(code="ru", label_tr="Rusca", prompt_name="Russian"),
    Language(code="uk", label_tr="Ukraynaca", prompt_name="Ukrainian"),
    Language(code="fa", label_tr="Farsca", prompt_name="Persian"),
    Language(code="ja", label_tr="Japonca", prompt_name="Japanese"),
    Language(code="ko", label_tr="Korece", prompt_name="Korean"),
    Language(code="zh", label_tr="Cince", prompt_name="Chinese"),
)

_PROMPT_NAMES_BY_CODE = {language.code: language.prompt_name for language in LANGUAGES}


def language_prompt_name(code: str) -> str:
    normalized = code.strip().lower()
    return _PROMPT_NAMES_BY_CODE.get(normalized, code)
