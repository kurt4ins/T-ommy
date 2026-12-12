"""Builds the plan graph for one strategy out of goal variants, a profile snapshot and candidate opportunities.

Deterministic and without a model: the same input always gives the same plan.

How steps are chosen:

- ``exams``: for every exam subject the variants need, one opportunity that prepares for it.
  A subject shared by several programs gets one step that serves all of them.
- ``olympiads``: opportunities whose outcomes give an admission benefit, covering as many variants as possible each.
- ``combined``: both.
- An internship variant is its own target step; an exploration goal gets up to three light steps of different kinds.

Then requirements are closed: a missing skill brings in a step that gives it, a stage brings in the
stage before it. An opportunity whose requirements cannot be closed is not chosen at all.

Dates, hours and benefits come only from the facts passed in. Nothing is invented: a need without
a suitable opportunity is reported in ``PlanDraft.uncovered`` instead of being filled with a made-up step.
"""

import uuid
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from tnavigator.modules.planning.domain.admission import benefit_applies, calculate_admission, effective_scores
from tnavigator.modules.planning.domain.benefit_gaps import BenefitGap, benefit_gaps
from tnavigator.modules.planning.domain.facts import (
    BENEFIT_OUTCOMES,
    EXAM_EGE,
    OUTCOME_ADMISSION_WITHOUT_EXAMS,
    OUTCOME_EXAM_100,
    OUTCOME_NEXT_STAGE,
    OUTCOME_SKILL,
    REQUIREMENT_SKILL,
    STATUS_PUBLISHED,
    AchievementFact,
    ExamRule,
    OpportunityFacts,
    OutcomeFacts,
    Person,
    ProgramFacts,
    earned_outcomes,
    score_key,
    week_of,
    with_finished_steps,
)
from tnavigator.modules.planning.domain.graph import GraphEdge, GraphLink, GraphStep, PlanGraph
from tnavigator.modules.planning.domain.ownprep import OWN_PREP_KIND
from tnavigator.modules.planning.domain.requirements import result_prerequisites, unmet_personal
from tnavigator.modules.planning.domain.schedule import Slot, WorkItem, schedule
from tnavigator.modules.planning.domain.values import (
    DEAD_STEP_STATUSES,
    FINISHED_STEP_STATUSES,
    EdgeReason,
    GoalType,
    StepStatus,
    Strategy,
)

PRIORITY_PER_VARIANT = 10
"""A step's priority is proportional to the number of goal variants it serves."""

NEXT_SEASON_NOTE = (
    "Срок ориентировочный, по прошлому сезону: регистрация этого сезона закрыта, а даты следующего ещё не объявлены"
)
ALTERNATIVES_SHOWN = 3
EXPLORATION_STEPS = 3
_UNKNOWN_HOURS = 10**6
_BENEFIT_STRENGTH = {OUTCOME_ADMISSION_WITHOUT_EXAMS: 3, OUTCOME_EXAM_100: 2}

_BENEFIT = "benefit"
_TARGET = "target"

type _Link = tuple[uuid.UUID, uuid.UUID | None]


@dataclass(frozen=True, slots=True)
class VariantTarget:
    """A goal variant: a university program or a specific opportunity (an internship)."""

    id: uuid.UUID
    priority: int
    program: ProgramFacts | None = None
    opportunity_id: uuid.UUID | None = None
    funding: str | None = None


@dataclass(frozen=True, slots=True)
class ExistingStep:
    """A step the plan already has, with its schedule in the version the new one is based on."""

    id: uuid.UUID
    opportunity_id: uuid.UUID | None
    status: StepStatus
    result: str | None = None
    slot: Slot | None = None
    hours_planned: int | None = None


@dataclass(frozen=True, slots=True)
class BuildRequest:
    goal_type: GoalType
    strategy: Strategy
    variants: tuple[VariantTarget, ...]
    person: Person
    candidates: tuple[OpportunityFacts, ...]
    today: date
    hours_per_week: int | None = None
    """Overrides the profile, for "what if I add hours"."""
    target_date: date | None = None
    admission_year: int | None = None
    existing: tuple[ExistingStep, ...] = ()
    keep_schedule: frozenset[uuid.UUID] = frozenset()
    """Ids of existing steps whose weeks must stay as they are."""
    excluded: frozenset[uuid.UUID] = frozenset()
    """Opportunities that must not be used."""
    preferred: frozenset[uuid.UUID] = frozenset()
    skill_names: Mapping[str, str] = field(default_factory=dict)
    """Skill code to the name shown to people. A code without a name is shown as it is."""
    """Opportunities to take first when several fit equally, so that a rebuild stays close to the plan."""


class NeedKind(StrEnum):
    EXAM_SUBJECT = "exam_subject"
    BENEFIT = "benefit"
    TARGET = "target"
    EXPLORATION = "exploration"
    SKILL = "skill"
    """A skill the goal's own opportunity asks for that nothing in the catalog gives."""


@dataclass(frozen=True, slots=True)
class UncoveredNeed:
    """Something the goal needs that no suitable opportunity covers."""

    kind: NeedKind
    variant_id: uuid.UUID | None = None
    subject: str | None = None
    """The exam subject, or the skill code for a skill."""
    level: int | None = None


class FactKind(StrEnum):
    ADMISSION_RULES = "admission_rules"
    DEADLINE = "deadline"
    BENEFIT = "benefit"
    REQUIREMENT = "requirement"
    TARGET = "target"
    """The goal's own opportunity did not work out and nothing in the catalog replaces it yet."""


@dataclass(frozen=True, slots=True)
class UnconfirmedFact:
    """A fact from the sources the plan relies on that is not confirmed for the current year."""

    kind: FactKind
    ref_id: uuid.UUID
    title: str
    detail: str


@dataclass(frozen=True, slots=True)
class PlanDraft:
    strategy: Strategy
    graph: PlanGraph
    hours_per_week: int
    new_keys: frozenset[uuid.UUID] = frozenset()
    """Steps the plan does not have yet. Their key is the opportunity id until they are stored."""
    uncovered: tuple[UncoveredNeed, ...] = ()
    unconfirmed: tuple[UnconfirmedFact, ...] = ()
    not_needed: tuple[uuid.UUID, ...] = ()
    """Steps in progress that lead to no variant anymore. The person decides what to do with them."""
    hours_unknown: tuple[uuid.UUID, ...] = ()
    """Steps whose effort the catalog does not know; they are planned with zero hours."""
    benefit_gaps: tuple[BenefitGap, ...] = ()
    """For the programs no olympiad covered: the olympiads that would, and why each is out of reach."""


@dataclass(frozen=True, slots=True)
class _Prerequisite:
    provider_id: uuid.UUID
    reason: EdgeReason
    outcome_id: uuid.UUID | None


@dataclass(slots=True)
class _Selection:
    links: dict[uuid.UUID, set[_Link]] = field(default_factory=dict)
    edges: dict[tuple[uuid.UUID, uuid.UUID], EdgeReason] = field(default_factory=dict)
    covered: set[tuple[uuid.UUID, str]] = field(default_factory=set)
    uncovered: list[UncoveredNeed] = field(default_factory=list)


def _strength(outcome: OutcomeFacts) -> int:
    return _BENEFIT_STRENGTH.get(outcome.type, 1)


def _exam_need(subject: str) -> str:
    return f"exam:{subject}"


class _Builder:
    def __init__(self, request: BuildRequest) -> None:
        self.request = request
        self.capacity = request.person.hours_per_week if request.hours_per_week is None else request.hours_per_week
        self.catalog = {o.id: o for o in request.candidates}
        self.existing = {s.opportunity_id: s for s in request.existing if s.opportunity_id is not None}
        self.person = self._person_with_finished_steps(request.person)
        self.scores = effective_scores(self.person.scores)
        self.earned = earned_outcomes(self.person, self.catalog)
        self.usable = {o.id: o for o in request.candidates if self._is_usable(o)}
        self.programs = [v for v in request.variants if v.program is not None]
        self.selection = _Selection()
        self._selected: set[uuid.UUID] = set()
        self._prerequisites_memo: dict[uuid.UUID, list[_Prerequisite] | None] = {}
        self._open_gaps: dict[uuid.UUID, list[tuple[str, int]]] = {}
        self._failed_targets: list[uuid.UUID] = []
        self._subject_needs = self._find_subject_needs()

    # --- what the person already has -------------------------------------------------

    def _person_with_finished_steps(self, person: Person) -> Person:
        done = tuple(
            AchievementFact(opportunity_id, step.result or "participant")
            for opportunity_id, step in self.existing.items()
            if step.status is StepStatus.DONE
        )
        return with_finished_steps(person, done, self.catalog)

    def _status(self, opportunity_id: uuid.UUID) -> StepStatus | None:
        step = self.existing.get(opportunity_id)
        return step.status if step else None

    def _is_usable(self, opportunity: OpportunityFacts) -> bool:
        status = self._status(opportunity.id)
        if status is StepStatus.DONE:
            return True
        if status in DEAD_STEP_STATUSES or opportunity.id in self.request.excluded:
            return False
        if opportunity.status != STATUS_PUBLISHED:
            return False
        closes_on = opportunity.work_end if status is StepStatus.IN_PROGRESS else opportunity.due_on
        if closes_on is not None and closes_on < self.request.today:
            return False
        return not unmet_personal(opportunity, self.person, capacity=self.capacity)

    def _rank(self, opportunity: OpportunityFacts) -> tuple[bool, bool, int, int, str, str]:
        """Order among equally suitable opportunities: started ones, then the plan's own, cheap, short."""
        started = self._status(opportunity.id) in (StepStatus.IN_PROGRESS, StepStatus.DONE)
        hours = opportunity.planned_hours()
        return (
            not started,
            opportunity.id not in self.request.preferred,
            opportunity.price or 0,
            _UNKNOWN_HOURS if hours is None else hours,
            opportunity.title,
            str(opportunity.id),
        )

    # --- closing requirements ---------------------------------------------------------

    def _prerequisites(
        self, opportunity_id: uuid.UUID, visiting: frozenset[uuid.UUID] = frozenset()
    ) -> list[_Prerequisite] | None:
        """Steps that must come right before this one, or ``None`` when its requirements cannot be closed."""
        if opportunity_id in self._prerequisites_memo:
            return self._prerequisites_memo[opportunity_id]
        opportunity = self.usable.get(opportunity_id)
        if opportunity is None or opportunity_id in visiting:
            return None
        if self._status(opportunity_id) is StepStatus.DONE:
            found: list[_Prerequisite] | None = []
        else:
            found = self._collect_prerequisites(opportunity, visiting | {opportunity_id})
        self._prerequisites_memo[opportunity_id] = found
        return found

    def _collect_prerequisites(
        self,
        opportunity: OpportunityFacts,
        visiting: frozenset[uuid.UUID],
        *,
        gaps: list[tuple[str, int]] | None = None,
    ) -> list[_Prerequisite] | None:
        """``gaps``, when given, collects the skills nothing gives instead of giving up on the opportunity."""
        needed: list[_Prerequisite] = []
        for requirement in opportunity.requirements:
            if requirement.type != REQUIREMENT_SKILL or requirement.skill_code is None:
                continue
            code, level = requirement.skill_code, requirement.min_level or 0
            finished = self._finished_step_giving(code, level)
            if finished is not None:
                needed.append(finished)
            elif self.person.skill(code) < level:
                provider = self._skill_provider(opportunity, code, level, visiting)
                if provider is None and gaps is not None:
                    gaps.append((code, level))
                    provider = self._closest_skill_provider(opportunity, code, level, visiting)
                    if provider is None:
                        continue
                if provider is None:
                    return None
                needed.append(provider)
        for prerequisite in result_prerequisites(opportunity, self.person):
            if self._prerequisites(prerequisite.opportunity_id, visiting) is None:
                return None
            needed.append(_Prerequisite(prerequisite.opportunity_id, EdgeReason.REQUIREMENT, None))
        stage = self._previous_stage(opportunity, visiting)
        if stage is None:
            return None
        return needed + stage

    def _finished_step_giving(self, code: str, level: int) -> _Prerequisite | None:
        """A finished step of the plan that already gave the skill: it stays in the graph as the reason."""
        for opportunity_id, step in sorted(self.existing.items(), key=lambda pair: str(pair[0])):
            opportunity = self.catalog.get(opportunity_id)
            if step.status is not StepStatus.DONE or opportunity is None:
                continue
            for outcome in opportunity.outcomes:
                gives = outcome.type == OUTCOME_SKILL and outcome.skill_code == code and (outcome.level or 0) >= level
                if gives and outcome.earned_by(step.result):
                    return _Prerequisite(opportunity_id, EdgeReason.REQUIREMENT, outcome.id)
        return None

    def _skill_provider(
        self, opportunity: OpportunityFacts, code: str, level: int, visiting: frozenset[uuid.UUID]
    ) -> _Prerequisite | None:
        needed_by = opportunity.starts_on if opportunity.has_timetable else opportunity.due_on
        options: list[tuple[OpportunityFacts, OutcomeFacts]] = []
        for candidate in self.usable.values():
            if candidate.id == opportunity.id:
                continue
            in_time = needed_by is None or candidate.work_end is None or candidate.work_end <= needed_by
            for outcome in candidate.outcomes:
                gives = outcome.type == OUTCOME_SKILL and outcome.skill_code == code and (outcome.level or 0) >= level
                if gives and outcome.given_on_completion() and in_time:
                    options.append((candidate, outcome))
                    break
        for candidate, outcome in sorted(options, key=lambda pair: self._rank(pair[0])):
            if self._prerequisites(candidate.id, visiting) is not None:
                return _Prerequisite(candidate.id, EdgeReason.REQUIREMENT, outcome.id)
        return None

    def _closest_skill_provider(
        self, opportunity: OpportunityFacts, code: str, level: int, visiting: frozenset[uuid.UUID]
    ) -> _Prerequisite | None:
        """When nothing gives the level asked for: the step that brings the person closest to it."""
        for lower in range(level - 1, self.person.skill(code), -1):
            provider = self._skill_provider(opportunity, code, lower, visiting)
            if provider is not None:
                return provider
        return None

    def _previous_stage(
        self, opportunity: OpportunityFacts, visiting: frozenset[uuid.UUID]
    ) -> list[_Prerequisite] | None:
        """A stage is reachable only through the stage that invites to it."""
        stages = [
            (candidate, outcome)
            for candidate in self.catalog.values()
            for outcome in candidate.outcomes
            if outcome.type == OUTCOME_NEXT_STAGE and outcome.next_opportunity_id == opportunity.id
        ]
        if not stages:
            return []
        stages.sort(key=lambda pair: self._rank(pair[0]))
        for candidate, outcome in stages:
            result = self.person.best_result(candidate.id)
            if result is not None and outcome.earned_by(result):
                passed_as_step = self._status(candidate.id) is StepStatus.DONE
                return [_Prerequisite(candidate.id, EdgeReason.NEXT_STAGE, outcome.id)] if passed_as_step else []
        for candidate, outcome in stages:
            if self._status(candidate.id) is StepStatus.DONE:
                continue  # taken already, and the result did not open the next stage
            if self._prerequisites(candidate.id, visiting) is not None:
                return [_Prerequisite(candidate.id, EdgeReason.NEXT_STAGE, outcome.id)]
        return None

    def _closable(self, opportunity_id: uuid.UUID) -> bool:
        return self._prerequisites(opportunity_id) is not None

    def _select(self, opportunity_id: uuid.UUID, links: set[_Link], trail: frozenset[uuid.UUID] = frozenset()) -> None:
        """Takes the opportunity into the plan together with everything it needs first."""
        first_time = opportunity_id not in self._selected
        self._selected.add(opportunity_id)
        known = self.selection.links.setdefault(opportunity_id, set())
        added = links - known
        known |= links
        if not first_time and not added:
            return
        for prerequisite in self._prerequisites(opportunity_id) or []:
            if prerequisite.provider_id in trail:
                continue
            self.selection.edges[prerequisite.provider_id, opportunity_id] = prerequisite.reason
            inherited = {(variant_id, prerequisite.outcome_id) for variant_id, _ in links}
            self._select(prerequisite.provider_id, inherited, trail | {opportunity_id})

    # --- what serves a variant directly --------------------------------------------------

    def _find_subject_needs(self) -> dict[uuid.UUID, dict[str, ExamRule]]:
        """For every program variant, the exam subjects the person still has to prepare for."""
        popularity = Counter(rule.subject for v in self.programs if v.program for rule in v.program.current_rules()[1])
        needs: dict[uuid.UUID, dict[str, ExamRule]] = {}
        for variant in self.programs:
            if variant.program is None:
                continue
            admission = calculate_admission(variant.program, self.scores, self.earned, fundings=())
            if admission.without_exams:
                continue
            counted = {(line.exam_kind, line.subject): line for line in admission.subjects}
            groups: dict[int, list[ExamRule]] = {}
            chosen: list[ExamRule] = []
            for rule in variant.program.current_rules()[1]:
                if rule.choice_group is None:
                    chosen.append(rule)
                else:
                    groups.setdefault(rule.choice_group, []).append(rule)
            for rules in groups.values():
                taken = [r for r in rules if (r.exam_kind, r.subject) in counted]
                # With no score in the group yet, prepare for the subject most programs of the goal accept.
                chosen.append(taken[0] if taken else min(rules, key=lambda r: (-popularity[r.subject], r.subject)))
            needs[variant.id] = {}
            for rule in chosen:
                line = counted.get((rule.exam_kind, rule.subject))
                known = self.scores.get(score_key(rule.exam_kind, rule.subject))
                replaced_by_benefit = line is not None and line.basis == _BENEFIT
                if not replaced_by_benefit and not (known is not None and known.basis == "final"):
                    needs[variant.id][rule.subject] = rule
        return needs

    def _exam_links(self, opportunity: OpportunityFacts) -> dict[tuple[uuid.UUID, str], OutcomeFacts]:
        """(variant, subject) pairs the opportunity prepares for."""
        found: dict[tuple[uuid.UUID, str], OutcomeFacts] = {}
        for outcome in opportunity.outcomes:
            if outcome.type in BENEFIT_OUTCOMES or outcome.type == OUTCOME_NEXT_STAGE:
                continue
            subject = outcome.subject or (outcome.skill_code if outcome.type == OUTCOME_SKILL else None)
            for variant_id, subjects in self._subject_needs.items():
                if subject in subjects:
                    found.setdefault((variant_id, subject), outcome)
        return found

    def _benefit_links(
        self, opportunity: OpportunityFacts, *, strong_only: bool = False
    ) -> dict[uuid.UUID, OutcomeFacts]:
        """Variants the opportunity gives an admission benefit for, with the strongest outcome for each.

        Strong benefits are admission without exams and 100 points; extra points are a weak one.
        """
        step = self.existing.get(opportunity.id)
        found: dict[uuid.UUID, OutcomeFacts] = {}
        for variant in self.programs:
            if variant.program is None:
                continue
            ege = {r.subject for r in variant.program.current_rules()[1] if r.exam_kind == EXAM_EGE}
            for outcome in opportunity.outcomes:
                if outcome.type not in BENEFIT_OUTCOMES or not benefit_applies(outcome, variant.program.id):
                    continue
                if strong_only and outcome.type not in _BENEFIT_STRENGTH:
                    continue
                if outcome.type == OUTCOME_EXAM_100 and outcome.subject not in ege:
                    continue
                if step is not None and step.status is StepStatus.DONE and not outcome.earned_by(step.result):
                    continue  # the olympiad is over and did not bring this benefit
                if variant.id not in found or _strength(outcome) > _strength(found[variant.id]):
                    found[variant.id] = outcome
        return found

    def _take_started_steps(self) -> None:
        """A finished or started step that leads to a variant stays in the plan whatever the strategy."""
        for opportunity_id, step in sorted(self.existing.items(), key=lambda pair: str(pair[0])):
            opportunity = self.usable.get(opportunity_id)
            if step.status not in (StepStatus.DONE, StepStatus.IN_PROGRESS) or opportunity is None:
                continue
            if not self._closable(opportunity_id):
                continue
            links: set[_Link] = set()
            for (variant_id, subject), outcome in self._exam_links(opportunity).items():
                links.add((variant_id, outcome.id))
                self.selection.covered.add((variant_id, _exam_need(subject)))
            for variant_id, outcome in self._benefit_links(opportunity).items():
                links.add((variant_id, outcome.id))
                self.selection.covered.add((variant_id, _BENEFIT))
            for variant in self.request.variants:
                if variant.opportunity_id == opportunity_id:
                    links.add((variant.id, None))
                    self.selection.covered.add((variant.id, _TARGET))
            if links or self.request.goal_type is GoalType.EXPLORATION:
                self._select(opportunity_id, links)

    # --- strategies ------------------------------------------------------------------------

    def _select_exams(self) -> None:
        covered = self.selection.covered
        needs: dict[str, set[uuid.UUID]] = {}
        for variant_id, subjects in self._subject_needs.items():
            for subject in subjects:
                needs.setdefault(subject, set()).add(variant_id)
        options = {
            o.id: links
            for o in self.usable.values()
            if not any(outcome.type in BENEFIT_OUTCOMES for outcome in o.outcomes)
            and self._status(o.id) is not StepStatus.DONE
            and (links := self._exam_links(o))
            and self._closable(o.id)
        }

        def order(opportunity_id: uuid.UUID) -> tuple[int, bool, tuple[bool, bool, int, int, str, str]]:
            # An opportunity that closes more of the open needs goes first: this is what makes shared nodes.
            # Preparing on one's own is what is left when the catalog has no course for the subject.
            gain = sum(1 for variant_id, s in options[opportunity_id] if (variant_id, _exam_need(s)) not in covered)
            opportunity = self.usable[opportunity_id]
            return (-gain, opportunity.kind == OWN_PREP_KIND, self._rank(opportunity))

        for subject in sorted(needs, key=lambda s: (-len(needs[s]), s)):
            waiting = {v for v in needs[subject] if (v, _exam_need(subject)) not in covered}
            fitting = [i for i, links in options.items() if any((v, subject) in links for v in waiting)]
            if waiting and not fitting:
                self.selection.uncovered.extend(
                    UncoveredNeed(NeedKind.EXAM_SUBJECT, v, subject) for v in sorted(waiting, key=str)
                )
            if not waiting or not fitting:
                continue
            best = min(fitting, key=order)
            self._select(best, {(variant_id, outcome.id) for (variant_id, _), outcome in options[best].items()})
            covered.update((variant_id, _exam_need(s)) for variant_id, s in options[best])

    def _select_olympiads(self) -> None:
        waiting = {
            v.id
            for v in self.programs
            if v.id in self._subject_needs and (v.id, _BENEFIT) not in self.selection.covered
        }
        # Olympiads that give 100 points or admission without exams first; extra points only where nothing else is.
        for strong_only in (True, False):
            self._cover_with_benefits(waiting, strong_only=strong_only)
        self.selection.uncovered.extend(UncoveredNeed(NeedKind.BENEFIT, v) for v in sorted(waiting, key=str))

    def _cover_with_benefits(self, waiting: set[uuid.UUID], *, strong_only: bool) -> None:
        options = {
            o.id: links
            for o in self.usable.values()
            if self._status(o.id) is not StepStatus.DONE
            and (links := self._benefit_links(o, strong_only=strong_only))
            and self._closable(o.id)
        }

        def order(opportunity_id: uuid.UUID) -> tuple[int, int, tuple[bool, bool, int, int, str, str]]:
            # The olympiad that gives a benefit in more of the remaining variants goes first.
            gained = [outcome for variant_id, outcome in options[opportunity_id].items() if variant_id in waiting]
            strongest = max((_strength(o) for o in gained), default=0)
            return (-len(gained), -strongest, self._rank(self.usable[opportunity_id]))

        while waiting:
            fitting = [i for i, links in options.items() if waiting & links.keys()]
            if not fitting:
                break
            best = min(fitting, key=order)
            links = self._benefit_links(self.usable[best])
            del options[best]
            self._select(best, {(variant_id, outcome.id) for variant_id, outcome in links.items()})
            self.selection.covered.update((variant_id, _BENEFIT) for variant_id in links)
            waiting.difference_update(links)

    def _select_targets(self) -> None:
        for variant in sorted(self.request.variants, key=lambda v: v.priority):
            if variant.opportunity_id is None or (variant.id, _TARGET) in self.selection.covered:
                continue
            if variant.opportunity_id in self.usable and self._closable(variant.opportunity_id):
                self._select(variant.opportunity_id, {(variant.id, None)})
            elif variant.opportunity_id in self.usable and self._closable_except_skills(variant.opportunity_id):
                # The goal is the person's own choice: the way to it is shown as far as the catalog
                # goes, and the skills nothing gives are named instead of hiding the whole route.
                self._select(variant.opportunity_id, {(variant.id, None)})
                self.selection.uncovered.extend(
                    UncoveredNeed(NeedKind.SKILL, variant.id, code, level)
                    for code, level in self._open_gaps[variant.opportunity_id]
                )
            else:
                self.selection.uncovered.append(UncoveredNeed(NeedKind.TARGET, variant.id))
                if self._status(variant.opportunity_id) is StepStatus.FAILED:
                    self._keep_preparation(variant)

    def _keep_preparation(self, variant: VariantTarget) -> None:
        """The person was turned down, but the goal stays: so does the preparation that leads to it.

        The skills the opportunity asked for are what the next attempt will ask for too, so the
        steps that give them stay in the plan. The plan says that there is nothing to apply to now.
        """
        assert variant.opportunity_id is not None  # noqa: S101 - the caller checked
        target = self.catalog.get(variant.opportunity_id)
        self._failed_targets.append(variant.opportunity_id)
        if target is None:
            return
        gaps: list[tuple[str, int]] = []
        for prerequisite in self._collect_prerequisites(target, frozenset({target.id}), gaps=gaps) or []:
            provider = self.usable.get(prerequisite.provider_id)
            if provider is not None and self._status(provider.id) is not StepStatus.FAILED:
                self._select(provider.id, {(variant.id, prerequisite.outcome_id)})

    def _after_failure(self, failed: OpportunityFacts) -> str:
        """What to say when the goal's own opportunity did not work out: where else the person could apply."""
        taken = {v.opportunity_id for v in self.request.variants}
        others = sorted(
            (
                o
                for o in self.usable.values()
                if o.kind == failed.kind and o.id not in taken and self._status(o.id) is None
            ),
            key=self._rank,
        )
        if others:
            names = ", ".join(f"«{o.title}»" for o in others[:ALTERNATIVES_SHOWN])
            return (
                f"Здесь не получилось. В каталоге есть другие варианты: {names}. Добавь их в цель, и маршрут их учтёт"
            )
        return (
            "Здесь не получилось. Других подходящих вариантов в каталоге сейчас нет: "
            "они появятся при обновлении каталога, а подготовка остаётся в плане"
        )

    def _closable_except_skills(self, opportunity_id: uuid.UUID) -> bool:
        gaps: list[tuple[str, int]] = []
        found = self._collect_prerequisites(self.usable[opportunity_id], frozenset({opportunity_id}), gaps=gaps)
        if found is None:
            return False
        self._prerequisites_memo[opportunity_id] = found
        self._open_gaps[opportunity_id] = sorted(gaps)  # the order must not depend on the catalog's
        return True

    def _select_exploration(self) -> None:
        """Up to three light steps in different directions, none of which needs preparation."""
        light = sorted(
            (
                o
                for o in self.usable.values()
                if o.id not in self._selected
                and self._prerequisites(o.id) == []
                and self._status(o.id) in (None, StepStatus.PLANNED)
            ),
            key=lambda o: self._rank(o)[1:],
        )
        chosen = [self.usable[i] for i in self._selected if i in self.usable]
        # Steps the plan already has stay: an event that changes nothing must not reshuffle the route.
        for opportunity in light:
            kept = self._status(opportunity.id) is StepStatus.PLANNED and opportunity.id in self.request.preferred
            if kept and len(chosen) < EXPLORATION_STEPS:
                chosen.append(opportunity)
                self._select(opportunity.id, set())
        directions: tuple[Callable[[OpportunityFacts], object], ...] = (
            lambda o: o.kind,
            lambda o: o.organization_id,
            lambda o: o.id,
        )
        for direction in directions:
            for opportunity in light:
                if len(chosen) >= EXPLORATION_STEPS:
                    break
                if opportunity not in chosen and direction(opportunity) not in {direction(c) for c in chosen}:
                    chosen.append(opportunity)
                    self._select(opportunity.id, set())
        if not chosen:
            self.selection.uncovered.append(UncoveredNeed(NeedKind.EXPLORATION))

    # --- putting the draft together ----------------------------------------------------------

    def build(self) -> PlanDraft:
        strategy = self.request.strategy
        self._take_started_steps()
        if self.request.goal_type is GoalType.EXPLORATION:
            self._select_exploration()
        else:
            self._select_targets()
            if strategy in (Strategy.EXAMS, Strategy.COMBINED):
                self._select_exams()
            if strategy in (Strategy.OLYMPIADS, Strategy.COMBINED):
                self._select_olympiads()
        return self._draft()

    def _key(self, opportunity_id: uuid.UUID) -> uuid.UUID:
        step = self.existing.get(opportunity_id)
        return step.id if step else opportunity_id

    def _work_item(self, opportunity: OpportunityFacts, priority: int, hours: int) -> WorkItem:
        step = self.existing.get(opportunity.id)
        finished = step is not None and step.status in FINISHED_STEP_STATUSES
        fixed: Slot | None = None
        if step is not None and step.slot is not None and (finished or step.id in self.request.keep_schedule):
            fixed = step.slot
        elif opportunity.has_timetable and opportunity.starts_on and opportunity.ends_on and not finished:
            fixed = (week_of(opportunity.starts_on), week_of(opportunity.ends_on))
        last_day = opportunity.work_end or self.request.target_date
        return WorkItem(
            key=self._key(opportunity.id),
            title=opportunity.title,
            hours=hours,
            priority=priority,
            due_on=opportunity.due_on,
            max_per_week=opportunity.hours_per_week,
            not_after=week_of(last_day) if last_day else None,
            fixed=fixed,
            finished=finished,
        )

    def _hours(self, opportunity: OpportunityFacts, targets: frozenset[uuid.UUID]) -> int | None:
        if opportunity.id in targets:
            return 0  # the goal itself is a milestone: applying, not the internship's own hours
        step = self.existing.get(opportunity.id)
        if step is not None and step.hours_planned is not None and step.id in self.request.keep_schedule:
            return step.hours_planned
        return opportunity.planned_hours()

    def _draft(self) -> PlanDraft:
        selected = sorted(self._selected, key=lambda i: (self.usable[i].title, str(i)))
        targets = frozenset(v.opportunity_id for v in self.request.variants if v.opportunity_id is not None)
        variants_of = {i: {variant_id for variant_id, _ in self.selection.links.get(i, ())} for i in selected}
        items: list[WorkItem] = []
        hours_unknown: list[uuid.UUID] = []
        for opportunity_id in selected:
            opportunity = self.usable[opportunity_id]
            hours = self._hours(opportunity, targets)
            # The goal itself takes no hours of the plan, but hours the catalog does not know stay unknown.
            if hours is None or (opportunity_id in targets and opportunity.planned_hours() is None):
                hours_unknown.append(self._key(opportunity_id))
            priority = PRIORITY_PER_VARIANT * len(variants_of[opportunity_id])
            items.append(self._work_item(opportunity, priority, hours or 0))
        edges = [(self._key(a), self._key(b)) for a, b in self.selection.edges]
        slots = schedule(items, edges, capacity=self.capacity, today=self.request.today)

        steps = tuple(
            GraphStep(
                key=item.key,
                opportunity_id=opportunity_id,
                kind=self.usable[opportunity_id].kind,
                title=item.title,
                status=self._status(opportunity_id) or StepStatus.PLANNED,
                week_start=slots[item.key][0],
                week_end=slots[item.key][1],
                deadline_on=item.due_on,
                hours_planned=item.hours,
                priority=item.priority,
                serves_variants_count=len(variants_of[opportunity_id]),
            )
            for opportunity_id, item in zip(selected, items, strict=True)
        )
        graph = PlanGraph(
            steps=steps,
            edges=tuple(
                GraphEdge(self._key(a), self._key(b), reason)
                for (a, b), reason in sorted(self.selection.edges.items(), key=lambda e: (str(e[0][0]), str(e[0][1])))
            ),
            links=tuple(
                GraphLink(self._key(opportunity_id), variant_id, outcome_id)
                for opportunity_id in selected
                for variant_id, outcome_id in sorted(self.selection.links.get(opportunity_id, ()), key=str)
            ),
        )
        return PlanDraft(
            strategy=self.request.strategy,
            graph=graph,
            hours_per_week=self.capacity,
            new_keys=frozenset(i for i in selected if i not in self.existing),
            uncovered=tuple(self.selection.uncovered),
            unconfirmed=self._unconfirmed(selected),
            not_needed=tuple(
                sorted(
                    (
                        s.id
                        for s in self.request.existing
                        if s.status is StepStatus.IN_PROGRESS and s.opportunity_id not in self._selected
                    ),
                    key=str,
                )
            ),
            hours_unknown=tuple(hours_unknown),
            benefit_gaps=self._benefit_gaps(),
        )

    def _benefit_gaps(self) -> tuple[BenefitGap, ...]:
        waiting = {need.variant_id for need in self.selection.uncovered if need.kind is NeedKind.BENEFIT}
        programs = [v.program for v in self.programs if v.id in waiting and v.program is not None]
        if not programs:
            return ()
        return benefit_gaps(
            programs,
            self.catalog.values(),
            self.person,
            self.request.today,
            capacity=self.capacity,
            excluded=self.request.excluded,
        )

    @staticmethod
    def _date_in_doubt(opportunity: OpportunityFacts) -> UnconfirmedFact | None:
        if opportunity.is_stale:
            gives_benefit = any(o.type in BENEFIT_OUTCOMES for o in opportunity.outcomes)
            kind = FactKind.BENEFIT if gives_benefit else FactKind.DEADLINE
            return UnconfirmedFact(kind, opportunity.id, opportunity.title, "Данные источника уточняются")
        if opportunity.next_season:
            return UnconfirmedFact(FactKind.DEADLINE, opportunity.id, opportunity.title, NEXT_SEASON_NOTE)
        if opportunity.due_on is None and opportunity.kind != OWN_PREP_KIND:
            return UnconfirmedFact(FactKind.DEADLINE, opportunity.id, opportunity.title, "Срок неизвестен")
        return None

    def _unconfirmed(self, selected: list[uuid.UUID]) -> tuple[UnconfirmedFact, ...]:
        facts: list[UnconfirmedFact] = []
        year = self.request.admission_year
        for variant in self.programs:
            program = variant.program
            if program is None:
                continue
            rules_year = program.current_rules()[0]
            if rules_year is None:
                detail = "Правила приёма пока неизвестны"
            elif year is not None and rules_year < year:
                detail = f"Условия {year} года пока не подтверждены, расчёт по правилам {rules_year} года"
            else:
                continue
            facts.append(UnconfirmedFact(FactKind.ADMISSION_RULES, program.id, program.name, detail))
        for opportunity_id in selected:
            opportunity = self.usable[opportunity_id]
            if self._status(opportunity_id) in FINISHED_STEP_STATUSES:
                continue
            doubt = self._date_in_doubt(opportunity)
            if doubt is not None:
                facts.append(doubt)
            for code, level in self._open_gaps.get(opportunity_id, ()):
                name = self.request.skill_names.get(code, code)
                detail = f"В каталоге сейчас нет открытого шага, который даёт навык «{name}» ({_level_name(level)})"
                facts.append(UnconfirmedFact(FactKind.REQUIREMENT, opportunity.id, opportunity.title, detail))
        for opportunity_id in self._failed_targets:
            failed = self.catalog.get(opportunity_id)
            if failed is not None:
                facts.append(UnconfirmedFact(FactKind.TARGET, failed.id, failed.title, self._after_failure(failed)))
        return tuple(dict.fromkeys(facts))


_LEVEL_NAMES = {1: "начальный уровень", 2: "уверенный уровень", 3: "продвинутый уровень"}


def _level_name(level: int) -> str:
    return _LEVEL_NAMES.get(level, f"уровень {level}")


def build_plan(request: BuildRequest) -> PlanDraft:
    """The plan for one strategy. See the module description for the rules."""
    return _Builder(request).build()
