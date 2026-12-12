"""The agent as a LangGraph graph of fixed stages. Inside a stage the model picks the tools.

Stages of a build: understand the goal and the profile, find opportunities, check conditions,
assemble routes, compare strategies, explain. The other triggers walk a part of the same stages.
What the graph decides without the model: the order of stages, whether a route may be proposed
(only one that passed the check by code), the single repair, and which words reach the person.
"""

import json
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from tnavigator.modules.agent.application.loop import (
    as_object,
    ask_object,
    ensure,
    execute,
    grounded,
    open_stage,
    tool_loop,
)
from tnavigator.modules.agent.application.runtime import PendingEvent, Runtime
from tnavigator.modules.agent.application.tools import ToolInputError, goal_arguments
from tnavigator.modules.agent.domain.limits import RunFailedError
from tnavigator.modules.agent.domain.texts import OFF_TOPIC_REPLY, STRATEGY_NAMES, UNREACHABLE_ADVICE
from tnavigator.modules.agent.domain.values import FailureCode, Intent, RunTrigger, Stage
from tnavigator.modules.planning import interface as planning

MAX_SUGGESTIONS = 3
_OVERLOAD = "week_overload"
_OVERLOAD_CHOICE = (
    "Он не помещается в твои часы. Можно убрать один из вариантов цели, заменить шаг на более лёгкий "
    "или добавить часы в неделю: выбери, и я соберу маршрут заново"
)


class GraphState(TypedDict, total=False):
    """What the edges of the graph look at. The working data of a run lives in ``Runtime``."""

    repairs: int
    intent: str


type Node = Callable[[GraphState], Awaitable[GraphState]]

_READ_PERSON = ("get_profile", "get_goal", "get_plan")
_READ_CATALOG = ("search_opportunities", "get_opportunities", "search_programs", "get_program_details")
_ASSEMBLE = ("build_draft", "propose_strategies", "propose_version", "search_opportunities", "get_opportunities")


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


async def _person_and_goal(rt: Runtime, *, goal_required: bool) -> None:
    """Without a profile or a goal there is nothing to build from: the person gets a pointed question, not a guess."""
    if not (await ensure(rt, "get_profile")).get("has_profile"):
        raise RunFailedError(FailureCode.PROFILE_REQUIRED)
    if goal_required and not (await ensure(rt, "get_goal")).get("goal"):
        raise RunFailedError(FailureCode.GOAL_REQUIRED)
    if goal_required:
        async with rt.scope() as session:
            reasons = await planning.unreachable_goal(session, rt.user_id)
        if reasons:
            # The profile changed after the run was started: no route can pass, and the person hears why.
            raise RunFailedError(
                FailureCode.GOAL_UNREACHABLE, "; ".join(reasons), advice=". ".join((*reasons, UNREACHABLE_ADVICE))
            )


def _plan_invalid(rt: Runtime) -> RunFailedError:
    codes = {error.get("code") for skipped in rt.invalid for error in skipped.get("errors", [])}
    return RunFailedError(
        FailureCode.PLAN_INVALID,
        json.dumps(rt.invalid, ensure_ascii=False),
        advice=_OVERLOAD_CHOICE if _OVERLOAD in codes else "",
    )


# --- stages shared by the triggers --------------------------------------------------------------------


def _assemble(rt: Runtime, instruction: str) -> Node:
    async def assemble(_: GraphState) -> GraphState:
        async with open_stage(rt, Stage.ASSEMBLE) as stage:
            stage["note"] = await tool_loop(rt, instruction, _ASSEMBLE)
        return {}

    return assemble


def _repair(rt: Runtime) -> Node:
    async def repair(state: GraphState) -> GraphState:
        problem = (
            "Маршрут не прошёл проверку кодом:\n" + json.dumps(rt.invalid, ensure_ascii=False)
            if rt.invalid
            else "Ни один маршрут не предложен: нужен вызов propose_strategies или propose_version."
        )
        async with open_stage(rt, Stage.ASSEMBLE) as stage:
            stage["note"] = await tool_loop(
                rt,
                f"{problem}\nУ тебя одна попытка исправить. Прочитай ошибки, исключи неподходящие возможности "
                "(exclude_opportunity_ids) или выбери другие и предложи маршрут снова. "
                "Состав цели и часы человека не меняй.",
                _ASSEMBLE,
            )
        return {"repairs": state.get("repairs", 0) + 1}

    return repair


def _after_assemble(rt: Runtime, then: str) -> Callable[[GraphState], str]:
    def route(state: GraphState) -> str:
        if rt.pending:
            return then
        if state.get("repairs", 0) < rt.limits.repair_attempts:
            return "repair"
        # One repair, then an honest refusal: the accepted version stays as it is.
        raise _plan_invalid(rt)

    return route


def _with_repair(graph: Any, rt: Runtime, *, then: str) -> None:
    graph.add_node("repair", _repair(rt))
    graph.add_conditional_edges("assemble", _after_assemble(rt, then), [then, "repair"])
    graph.add_conditional_edges("repair", _after_assemble(rt, then), [then, "repair"])


# --- build: strategies for a goal ---------------------------------------------------------------------


def _route_summary(route: dict[str, Any]) -> str:
    if route["steps_count"] and route.get("steps_with_unknown_hours") == route["steps_count"]:
        return f"«{route['name']}»: шагов {route['steps_count']}, часы на них пока не оценены"
    return f"«{route['name']}»: шагов {route['steps_count']}, до {route['hours_per_week']:g} ч в неделю"


def build_graph(rt: Runtime) -> Any:
    async def understand(_: GraphState) -> GraphState:
        async with open_stage(rt, Stage.UNDERSTAND) as stage:
            stage["note"] = await tool_loop(
                rt,
                "Этап «понять цель и профиль». Вызови get_profile и get_goal, при необходимости get_plan. "
                "Затем одним-двумя предложениями скажи, что известно о человеке и его цели.",
                _READ_PERSON,
            )
            await _person_and_goal(rt, goal_required=True)
        return {}

    async def search(_: GraphState) -> GraphState:
        async with open_stage(rt, Stage.SEARCH) as stage:
            stage["note"] = await tool_loop(
                rt,
                "Этап «найти возможности». Посмотри в каталоге, что может стать шагами к цели: программы цели "
                "и их экзамены, олимпиады с льготами, курсы, отборы. Затем коротко перечисли найденное.",
                (*_READ_CATALOG, "find_organizations"),
            )
        return {}

    async def check(_: GraphState) -> GraphState:
        async with open_stage(rt, Stage.CHECK) as stage:
            stage["note"] = await tool_loop(
                rt,
                "Этап «проверить условия». Проверь требования, сроки и деньги: get_admission покажет баллы и "
                "разрыв с проходным, build_draft покажет ошибки проверки маршрута без сохранения. "
                "Затем коротко скажи, что подходит человеку, а что нет и почему.",
                ("get_admission", "build_draft", "get_opportunities", "get_program_details"),
            )
        return {}

    async def compare(_: GraphState) -> GraphState:
        async with open_stage(rt, Stage.COMPARE) as stage:
            stage["note"] = await tool_loop(
                rt,
                "Этап «сравнить стратегии». Вызови compare_strategies и сравни маршруты по часам в неделю, "
                "деньгам, ближайшим срокам и доле общих шагов. Для каждого назови риск словами, без новых чисел. "
                "hours_per_week_capacity — это сколько часов в неделю есть у человека.",
                ("compare_strategies", "get_admission"),
            )
            await ensure(rt, "compare_strategies")
        return {}

    async def explain(_: GraphState) -> GraphState:
        routes = rt.seen["compare_strategies"]["routes"]
        async with open_stage(rt, Stage.EXPLAIN) as stage:
            asked = await ask_object(
                rt,
                "Этап «объяснить». Ответь одним объектом JSON:\n"
                '{"message": "короткое объяснение человеку: какие маршруты получились и чем они отличаются", '
                '"routes": [{"strategy": "код стратегии", "summary": "одна строка о маршруте", '
                '"risk": "риск словами"}]}\n'
                f"Стратегии: {', '.join(r['strategy'] for r in routes)}. Числа и даты только из ответов "
                "инструментов. Если чего-то в каталоге нет, скажи об этом прямо. Пиши для школьника, а не "
                "пересказывай ответ инструмента: без названий полей и служебных слов, долю общих шагов в "
                "процентах или словами («все шаги общие»), ноль рублей словом «бесплатно». Если часы шагов "
                "неизвестны (steps_with_unknown_hours), скажи, что нагрузку пока не оценить, а не «0 часов».",
            )
            data = await grounded(rt, asked, _build_texts)
            if data is None:
                # The model's words did not pass: the person reads numbers put together by code.
                rt.outcome.message = "Собрал маршруты для сравнения. " + ". ".join(_route_summary(r) for r in routes)
            else:
                rt.outcome.message = _text(data.get("message"))
                for route in data.get("routes") or []:
                    if isinstance(route, dict) and route.get("strategy") in STRATEGY_NAMES:
                        rt.outcome.route_texts[route["strategy"]] = {
                            "summary": _text(route.get("summary")),
                            "risk": _text(route.get("risk")),
                        }
            stage["note"] = rt.outcome.message
        return {}

    graph: Any = StateGraph(GraphState)  # LangGraph's node overloads do not take closures typed by us
    graph.add_node("understand", understand)
    graph.add_node("search", search)
    graph.add_node("check", check)
    graph.add_node(
        "assemble",
        _assemble(
            rt,
            "Этап «собрать варианты маршрутов». Вызови propose_strategies: он соберёт и проверит маршрут "
            "для каждой стратегии. Если маршрут не прошёл проверку, прочитай errors и исправь: исключи "
            "возможность (exclude_opportunity_ids) или выбери другие (candidate_opportunity_ids). "
            "Часы человека и состав цели не меняй. Затем коротко скажи, какие маршруты получились.",
        ),
    )
    graph.add_node("compare", compare)
    graph.add_node("explain", explain)
    graph.add_edge(START, "understand")
    graph.add_edge("understand", "search")
    graph.add_edge("search", "check")
    graph.add_edge("check", "assemble")
    _with_repair(graph, rt, then="compare")
    graph.add_edge("compare", "explain")
    graph.add_edge("explain", END)
    return graph.compile()


def _build_texts(data: dict[str, Any]) -> list[str]:
    routes = [r for r in data.get("routes") or [] if isinstance(r, dict)]
    return [
        str(data.get("message") or ""),
        *(str(r.get("summary") or "") for r in routes),
        *(str(r.get("risk") or "") for r in routes),
    ]


def _message_texts(data: dict[str, Any]) -> list[str]:
    return [str(data.get(key) or "") for key in ("message", "summary", "risk", "question")]


# --- replan: words for a rebuilt plan -----------------------------------------------------------------


def replan_graph(rt: Runtime) -> Any:
    async def understand(_: GraphState) -> GraphState:
        async with open_stage(rt, Stage.UNDERSTAND) as stage:
            stage["note"] = await tool_loop(
                rt,
                "План перестроен после события. Этап «понять»: вызови get_replan_result, он вернёт новую версию: "
                "diff.changed (что изменилось), diff.kept (что сохранено), diff.reason (причина). "
                "При необходимости вызови get_goal и get_profile. Затем коротко скажи, что произошло.",
                ("get_replan_result", *_READ_PERSON),
            )
            if not (await ensure(rt, "get_replan_result")).get("version"):
                raise RunFailedError(FailureCode.NOTHING_TO_EXPLAIN)
        return {}

    async def check(_: GraphState) -> GraphState:
        version_id = str(rt.replan_version_id)
        async with open_stage(rt, Stage.CHECK) as stage:
            stage["note"] = await tool_loop(
                rt,
                f"Этап «проверить условия». Вызови validate_version для версии {version_id}. "
                "Если нужно, посмотри изменившиеся возможности через get_opportunities. Затем коротко скажи итог.",
                ("validate_version", "get_opportunities"),
            )
            verdict = rt.seen.get("validate_version")
            if verdict is None or verdict.get("version_id") != version_id:
                verdict = await execute(rt, "validate_version", {"version_id": version_id}, by_code=True)
            if not verdict.get("valid"):
                rt.invalid = [{"strategy": None, "reason": "invalid", "errors": verdict.get("errors", [])}]
                raise _plan_invalid(rt)
        return {}

    async def explain(_: GraphState) -> GraphState:
        found = rt.seen["get_replan_result"]
        decision = (
            "Изменились только даты, новая версия уже действует: сообщи об этом."
            if found["applied_automatically"]
            else "Новая версия ждёт решения человека: предложи посмотреть и принять или отклонить."
        )
        async with open_stage(rt, Stage.EXPLAIN) as stage:
            asked = await ask_object(
                rt,
                "Этап «объяснить». Ответь одним объектом JSON:\n"
                '{"summary": "одна строка: что изменилось в плане", '
                '"message": "объяснение человеку: что случилось, что изменилось и что сохраняется"}\n'
                f"{decision} Сделанное человеком не теряется: скажи об этом, если есть сохранённые шаги. "
                "Числа и даты только из ответов инструментов.",
            )
            data = await grounded(rt, asked, _message_texts)
            if data is None:
                # Planning has written its own summary with numbers counted by code: it is what the person reads.
                rt.outcome.message = found["version"].get("summary")
            else:
                rt.outcome.replan_summary = _text(data.get("summary"))
                rt.outcome.message = _text(data.get("message")) or found["version"].get("summary")
            stage["note"] = rt.outcome.message
        return {}

    graph: Any = StateGraph(GraphState)  # LangGraph's node overloads do not take closures typed by us
    graph.add_node("understand", understand)
    graph.add_node("check", check)
    graph.add_node("explain", explain)
    graph.add_edge(START, "understand")
    graph.add_edge("understand", "check")
    graph.add_edge("check", "explain")
    graph.add_edge("explain", END)
    return graph.compile()


# --- chat: the dialog panel ---------------------------------------------------------------------------

_INTENT_NODES = {
    Intent.WHY: "answer_why",
    Intent.NEWS: "take_news",
    Intent.CHANGE: "assemble",
    Intent.CLARIFY: END,
    Intent.OFF_TOPIC: END,
}


def chat_graph(rt: Runtime) -> Any:  # noqa: PLR0915 - the nodes of one graph read best side by side
    message = str(rt.inputs.get("message") or "")
    history = rt.inputs.get("history") or []

    async def understand(_: GraphState) -> GraphState:
        earlier = "\n".join(f"{m['role']}: {m['content']}" for m in history)
        async with open_stage(rt, Stage.UNDERSTAND) as stage:
            note = await tool_loop(
                rt,
                (f"Предыдущие сообщения диалога:\n{earlier}\n\n" if earlier else "")
                + f"Новое сообщение человека:\n«{message}»\n\n"
                "Этап «понять». Определи, о чём сообщение:\n"
                "- why: вопрос о плане, шагах, сроках, баллах, поступлении, «что если»;\n"
                "- news: человек сообщил новое о себе (результат, время, интерес);\n"
                "- change: просит изменить план;\n"
                "- clarify: непонятно, о каком вузе, шаге или предмете речь, или не хватает данных: "
                "задай один точный вопрос. Сюда же просьба изменить состав цели (вузы, программы): "
                "скажи, что это делается на экране цели;\n"
                "- off_topic: не про маршрут к цели.\n"
                "Можно вызвать get_goal, get_plan, get_profile, а для названия вуза find_organizations: "
                "если совпадений несколько или нет, переспроси.\n"
                'Ответь одним объектом JSON: {"intent": "...", "question": "вопрос человеку, только для clarify"}',
                (*_READ_PERSON, "find_organizations"),
            )
            data = await as_object(rt, note)
            try:
                rt.intent = Intent(str(data.get("intent")))
            except ValueError:
                raise RunFailedError(FailureCode.BAD_REPLY, f"unknown intent {data.get('intent')!r}") from None
            if rt.intent is Intent.OFF_TOPIC:
                # A fixed refusal: the model is not asked to write anything on a foreign subject.
                rt.outcome.message = OFF_TOPIC_REPLY
            elif rt.intent is Intent.CLARIFY:
                checked = await grounded(rt, data, _message_texts)
                rt.outcome.message = _text((checked or {}).get("question"))
                if rt.outcome.message is None:
                    raise RunFailedError(FailureCode.UNGROUNDED_ANSWER)
            elif rt.intent is Intent.CHANGE:
                await _person_and_goal(rt, goal_required=True)
            stage["note"] = rt.intent.value
        return {"intent": rt.intent.value}

    async def answer_why(_: GraphState) -> GraphState:
        async with open_stage(rt, Stage.CHECK) as stage:
            stage["note"] = await tool_loop(
                rt,
                "Этап «проверить условия». Собери инструментами факты для ответа на вопрос человека: план и его "
                "шаги, расчёт поступления, условия возможностей, сценарий «что если». Затем коротко перечисли их.",
                (*_READ_PERSON, *_READ_CATALOG, "find_organizations", "get_admission", "what_if", "validate_version"),
            )
        async with open_stage(rt, Stage.EXPLAIN) as stage:
            asked = await ask_object(
                rt,
                "Этап «объяснить». Ответь человеку на его вопрос одним объектом JSON: "
                '{"message": "ответ"}. Коротко, по-человечески. Числа и даты только из ответов инструментов; '
                "если данных нет, так и скажи.",
            )
            data = await grounded(rt, asked, _message_texts)
            rt.outcome.message = _text((data or {}).get("message"))
            if rt.outcome.message is None:
                raise RunFailedError(FailureCode.UNGROUNDED_ANSWER)
            stage["note"] = rt.outcome.message
        return {}

    async def take_news(_: GraphState) -> GraphState:
        async with open_stage(rt, Stage.CHECK) as stage:
            stage["note"] = await tool_loop(
                rt,
                "Человек сообщил новое о себе. Запиши это через record_news: time_changed (изменились часы в "
                "неделю, нужно hours_per_week), exam_score_changed (балл: subject и score), achievement_added "
                "(результат или достижение), profile_changed (остальное, например новый интерес). "
                "Бери только то, что человек написал сам. Затем скажи, что записано.",
                ("record_news", "get_plan", "get_profile"),
            )
            if not rt.events:
                # The message is news by the model's own reading: it is kept as the person wrote it.
                rt.events.append(
                    PendingEvent("profile_changed", {"summary": message[:200], "text": message, "via": "chat"})
                )
        async with open_stage(rt, Stage.EXPLAIN) as stage:
            asked = await ask_object(
                rt,
                'Этап «объяснить». Ответь одним объектом JSON: {"message": "подтверди человеку, что записано, '
                'и скажи, что план будет пересчитан, если новость на него влияет"}. Без новых чисел и обещаний.',
            )
            data = await grounded(rt, asked, _message_texts)
            rt.outcome.message = _text((data or {}).get("message")) or (
                "Записал. Если это меняет план, пришлю предложение с новой версией"
            )
            stage["note"] = rt.outcome.message
        return {}

    async def explain_change(_: GraphState) -> GraphState:
        async with open_stage(rt, Stage.EXPLAIN) as stage:
            asked = await ask_object(
                rt,
                "Этап «объяснить». Маршрут прошёл проверку и будет предложен человеку на подтверждение. "
                'Ответь одним объектом JSON: {"message": "что изменится в плане и что нужно подтвердить", '
                '"summary": "одна строка о новой версии", "risk": "риск словами"}. '
                "Числа и даты только из ответов инструментов.",
            )
            data = await grounded(rt, asked, _message_texts)
            rt.outcome.message = _text((data or {}).get("message")) or (
                "Собрал новую версию плана по твоей просьбе. Посмотри изменения и подтверди, если всё так"
            )
            if data is not None:
                rt.outcome.route_texts[rt.pending[-1].strategy.value] = {
                    "summary": _text(data.get("summary")),
                    "risk": _text(data.get("risk")),
                }
            stage["note"] = rt.outcome.message
        return {}

    def by_intent(state: GraphState) -> str:
        return _INTENT_NODES[Intent(state["intent"])]

    graph: Any = StateGraph(GraphState)  # LangGraph's node overloads do not take closures typed by us
    graph.add_node("understand", understand)
    graph.add_node("answer_why", answer_why)
    graph.add_node("take_news", take_news)
    graph.add_node(
        "assemble",
        _assemble(
            rt,
            "Этап «собрать маршрут». Человек просит изменить план. Посмотри принятый план (get_plan), собери "
            "изменённый маршрут и предложи его через propose_version с той же стратегией, что у принятого плана. "
            "Убрать шаг: exclude_opportunity_ids. Другие часы в неделю: hours_per_week, только если человек сам "
            "назвал число. Изменение применится только после подтверждения человеком.",
        ),
    )
    graph.add_node("explain_change", explain_change)
    graph.add_edge(START, "understand")
    graph.add_conditional_edges("understand", by_intent, list(dict.fromkeys(_INTENT_NODES.values())))
    graph.add_edge("answer_why", END)
    graph.add_edge("take_news", END)
    _with_repair(graph, rt, then="explain_change")
    graph.add_edge("explain_change", END)
    return graph.compile()


# --- suggest_goals: goals from the reactions in the feed ----------------------------------------------


def _duration(price: dict[str, Any]) -> str:
    """The length of the way in words, from what the planner counted."""
    if price.get("admission_year"):
        return f"До поступления летом {price['admission_year']} года"
    if price.get("finishes_on"):
        return f"До {date.fromisoformat(price['finishes_on']):%d.%m.%Y}"
    return "Срок зависит от твоего темпа: дат в каталоге для этих шагов нет"


def suggest_graph(rt: Runtime, price: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]) -> Any:
    """``price`` counts the cost of the way to a goal with the real planner and stores nothing."""

    async def understand(_: GraphState) -> GraphState:
        async with open_stage(rt, Stage.UNDERSTAND) as stage:
            stage["note"] = await tool_loop(
                rt,
                "Человек ещё не выбрал цель и отмечал возможности в ленте. Этап «понять»: вызови get_profile "
                "(в feed_reactions отмеченное «интересно» и «не моё») и посмотри отмеченное через "
                "get_opportunities. Затем коротко скажи, что человеку интересно.",
                ("get_profile", "get_goal", "get_opportunities"),
            )
            await _person_and_goal(rt, goal_required=False)
            if rt.seen["get_profile"]["feed_reactions"]["count"] < int(rt.inputs.get("min_reactions") or 0):
                # Too few reactions to tell directions apart: no goals are made up.
                raise RunFailedError(FailureCode.NO_SUGGESTIONS)
        return {}

    async def search(_: GraphState) -> GraphState:
        async with open_stage(rt, Stage.SEARCH) as stage:
            stage["note"] = await tool_loop(
                rt,
                "Этап «найти возможности». Найди в каталоге цели, к которым ведёт интересное человеку: "
                "программы вузов для школьника, стажировки для студента колледжа. Затем перечисли кандидатов.",
                (*_READ_CATALOG, "get_feed", "find_organizations"),
            )
        return {}

    async def check(_: GraphState) -> GraphState:
        async with open_stage(rt, Stage.CHECK) as stage:
            stage["note"] = await tool_loop(
                rt,
                "Этап «проверить условия». Для каждой возможной цели вызови estimate_goal: он посчитает цену "
                "пути (шаги, часы в неделю, срок) и скажет, выполним ли маршрут. Затем скажи, что подходит.",
                ("estimate_goal", "get_program_details", "get_opportunities"),
            )
        return {}

    async def explain(_: GraphState) -> GraphState:
        async with open_stage(rt, Stage.EXPLAIN) as stage:
            data = await ask_object(
                rt,
                "Этап «объяснить». Предложи две-три конкретные цели одним объектом JSON:\n"
                '{"goals": [{"type": "university или internship", "title": "название цели", '
                '"program_ids": ["для university: программы из каталога"], '
                '"opportunity_id": "для internship: стажировка из каталога", '
                '"why": "почему это подходит, со ссылкой на отмеченное человеком"}]}\n'
                "Идентификаторы только из ответов инструментов. Цену пути посчитает код.",
            )
            goals = [g for g in data.get("goals") or [] if isinstance(g, dict)]
            checked = await grounded(
                rt, {"goals": goals}, lambda d: [f"{g.get('title') or ''}. {g.get('why') or ''}" for g in d["goals"]]
            )
            # Without words that passed the check a goal still has its name from the catalog and its price.
            words_ok = checked is not None
            for goal in (checked or {"goals": goals})["goals"][: MAX_SUGGESTIONS * 2]:
                suggestion = await _suggestion(goal, price, with_words=words_ok)
                if suggestion is not None and len(rt.outcome.suggestions) < MAX_SUGGESTIONS:
                    rt.outcome.suggestions.append(suggestion)
            if not rt.outcome.suggestions:
                raise RunFailedError(FailureCode.NO_SUGGESTIONS)
            stage["note"] = "; ".join(s["title"] for s in rt.outcome.suggestions)
        return {}

    graph: Any = StateGraph(GraphState)  # LangGraph's node overloads do not take closures typed by us
    for name, node in (("understand", understand), ("search", search), ("check", check), ("explain", explain)):
        graph.add_node(name, node)
    graph.add_edge(START, "understand")
    graph.add_edge("understand", "search")
    graph.add_edge("search", "check")
    graph.add_edge("check", "explain")
    graph.add_edge("explain", END)
    return graph.compile()


async def _suggestion(
    goal: dict[str, Any], price: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]], *, with_words: bool
) -> dict[str, Any] | None:
    """A goal the model named, with the price counted by the planner. ``None`` when it cannot be offered."""
    try:
        goal_type, programs, opportunity_id = goal_arguments(goal)
    except ToolInputError:
        return None
    counted = await price(goal)
    if not counted.get("feasible"):
        # A goal whose route does not pass the check is not offered.
        return None
    return {
        "type": goal_type.value,
        "title": (_text(goal.get("title")) if with_words else None) or counted["title"],
        "why": _text(goal.get("why")) if with_words else None,
        "program_ids": [str(p) for p in programs],
        "opportunity_id": str(opportunity_id) if opportunity_id else None,
        "duration": _duration(counted),
        "hours_per_week": counted["hours_per_week"],
        "total_hours": counted["total_hours"],
        "steps_with_unknown_hours": counted["steps_with_unknown_hours"],
        "key_steps": counted["key_steps"],
    }


def graph_for(rt: Runtime, price: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]) -> Any:
    if rt.trigger is RunTrigger.BUILD:
        return build_graph(rt)
    if rt.trigger is RunTrigger.REPLAN:
        return replan_graph(rt)
    if rt.trigger is RunTrigger.CHAT:
        return chat_graph(rt)
    return suggest_graph(rt, price)
