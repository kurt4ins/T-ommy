"""Extraction of catalog records from page text with a language model behind an OpenAI-compatible API."""

import json

import httpx2
from openai import AsyncOpenAI, OpenAIError

from tnavigator.config import Settings
from tnavigator.modules.catalog.application.ports import ExtractionError
from tnavigator.modules.catalog.domain.values import (
    SKILL_VOCABULARY,
    AudienceTrack,
    OpportunityFormat,
    OpportunityKind,
    OutcomeCondition,
    OutcomeType,
    RequirementType,
    SourceKind,
    Subject,
)


def _options(values: type) -> str:
    return " | ".join(f'"{v}"' for v in values)  # type: ignore[attr-defined]


SYSTEM_PROMPT = f"""Ты извлекаешь из текста страницы записи для каталога образовательных и карьерных возможностей в ИТ.
Отвечай одним объектом JSON без пояснений. Ничего не придумывай: если значения нет в тексте, ставь null.

Формат ответа:
{{"opportunities": [{{
  "title": "название дословно, как на странице",
  "kind": {_options(OpportunityKind)},
  "url": "ссылка на страницу возможности, если она есть в тексте, иначе null",
  "audience_track": {_options(AudienceTrack)} | null,
  "format": {_options(OpportunityFormat)} | null,
  "grade_min": число | null, "grade_max": число | null,
  "price": число в рублях (0, если прямо сказано, что бесплатно) | null,
  "hours_total": число | null, "hours_per_week": число | null,
  "starts_on": "ГГГГ-ММ-ДД" | null, "deadline_on": "ГГГГ-ММ-ДД" | null, "ends_on": "ГГГГ-ММ-ДД" | null,
  "requirements": [{{"type": {_options(RequirementType)}, "skill_code": код | null, "min_level": 0-3 | null,
                    "value": объект | null, "quote": "дословная цитата"}}],
  "outcomes": [{{"type": {_options(OutcomeType)}, "condition": {_options(OutcomeCondition)} | null,
                "confirm_min_score": число | null, "skill_code": код | null, "level": 0-3 | null,
                "program": {{"organization": "вуз", "name": "программа"}} | null,
                "subject": {_options(Subject)} | null, "points": число | null,
                "next_title": "название следующего этапа" | null, "quote": "дословная цитата"}}],
  "evidence": {{"имя поля": "дословная цитата из текста, в которой видно значение"}}
}}]}}

Правила:
- deadline_on это последний день, когда можно подать заявку или зарегистрироваться.
- Для каждого непустого числа и каждой даты (grade_min, grade_max, price, hours_total, hours_per_week, starts_on,
  deadline_on, ends_on) в evidence должна быть цитата: фрагмент текста страницы без изменений.
- quote у требований и результатов тоже дословный фрагмент текста.
- value у требований: grade {{"min", "max"}}; region {{"regions": [..]}}; result {{"kind", "subject", "min_score",
  "description"}}; time {{"hours_per_week", "hours_total"}}; money {{"amount", "period"}}. У skill value нет.
- Коды навыков только из списка: {", ".join(SKILL_VOCABULARY)}. Уровни: 0 нет, 1 начальный, 2 средний, 3 продвинутый.
- Что не укладывается в перечисленные виды, не включай.
- Если на странице нет возможностей, верни {{"opportunities": []}}."""


BENEFITS_PROMPT = f"""Ты читаешь документ вуза о правах победителей и призёров олимпиад школьников при поступлении.
Отвечай одним объектом JSON без пояснений. Ничего не придумывай: бери только строки, которые есть в тексте.

Формат ответа:
{{"benefits": [{{
  "olympiad": "название олимпиады дословно, как в документе",
  "profile": "профиль или предмет олимпиады дословно",
  "program": "название образовательной программы дословно",
  "type": "admission_without_exams" (приём без вступительных испытаний) | "exam_100" (100 баллов по предмету),
  "condition": "winner" (только победителям) | "prize_winner" (победителям и призёрам),
  "subject": {_options(Subject)} | null (предмет, по которому засчитывается 100 баллов),
  "confirm_min_score": число | null (сколько баллов ЕГЭ нужно для подтверждения),
  "quote": "один непрерывный фрагмент текста без изменений, в котором есть название программы, название олимпиады,
            профиль и все числа этой строки"
}}]}}

Одна строка это одна пара «олимпиада с профилем, программа» и одно право. Если в документе нет таких строк,
верни {{"benefits": []}}."""


class OpenAIExtractor:
    """``Extractor`` over the chat completions API. Each call is an independent run."""

    def __init__(
        self,
        *,
        base_url: str | None,
        api_key: str,
        model: str,
        timeout_seconds: float,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        self._client = AsyncOpenAI(
            base_url=base_url, api_key=api_key, timeout=timeout_seconds, max_retries=1, http_client=http_client
        )
        self._model = model

    @classmethod
    def from_settings(cls, settings: Settings) -> "OpenAIExtractor | None":
        """``None`` when the model is not configured: the crawler then has nothing to extract with."""
        api_key = settings.crawler_llm_api_key or settings.llm_api_key
        model = settings.crawler_llm_model or settings.llm_model
        base_url = settings.crawler_llm_base_url or settings.llm_base_url
        if not api_key or not model:
            return None
        return cls(
            base_url=base_url or None,
            api_key=api_key,
            model=model,
            timeout_seconds=settings.llm_timeout_seconds,
        )

    async def aclose(self) -> None:
        await self._client.close()

    async def extract(self, page_text: str, *, source_url: str, source_kind: str, organization: str) -> object:
        user = (
            f"Организация: {organization}\nАдрес страницы: {source_url}\nЧто ожидается на странице: {source_kind}\n\n"
            f"Текст страницы:\n{page_text}"
        )
        system = BENEFITS_PROMPT if source_kind == SourceKind.BENEFITS else SYSTEM_PROMPT
        try:
            completion = await self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={"type": "json_object"},
            )
        except OpenAIError as error:
            raise ExtractionError(f"the model did not answer: {error.__class__.__name__}") from error
        content = completion.choices[0].message.content if completion.choices else None
        if not content:
            raise ExtractionError("the model returned an empty answer")
        cleaned = content.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            cleaned = "\n".join(lines[1:-1] if lines and lines[-1].strip() == "```" else lines[1:]).strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as error:
            raise ExtractionError("the model returned something that is not JSON") from error
