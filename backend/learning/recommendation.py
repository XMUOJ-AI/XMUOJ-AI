"""Build a short, deterministic list of prerequisites and independently runnable exercises."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from knowledge.models import KnowledgeDependency
from utils.contract_api import ContractError
from .eligibility import completed, judgeable, visible_mappings
from .mastery import EMPTY, summaries
from .models import ProblemKnowledgeRating, StudentKnowledgeState

MAX_STEPS = 5
DEFAULT_RATING = Decimal("1200")
PRIORITY = {"weak": 0, "learning": 1, "unknown": 2, "mastered": 3}


@dataclass(frozen=True)
class Candidate:
    problem: object
    rating: Decimal
    probability: float
    primary: bool

    def rank(self):
        return (not .50 <= self.probability <= .80, abs(self.probability - .65),
                not self.primary, self.problem._id, self.problem.pk)


def pass_rate(student_rating, problem_rating):
    # Keep the denominator finite even with inconsistent legacy ratings.
    gap = min(100, max(-100, float(problem_rating - student_rating) / 400))
    return 1 / (1 + 10 ** gap)


def dependency_order(points, roots, levels, target):
    dependencies = defaultdict(list)
    edges = KnowledgeDependency.objects.filter(relation_type="required", prerequisite_id__in=points, dependent_id__in=points)
    for pre, dep in edges.order_by("prerequisite__code").values_list("prerequisite_id", "dependent_id"):
        dependencies[dep].append(pre)
    visited, visiting, ordered = set(), set(), []
    for root in roots:
        stack = [(root, False)]
        while stack:
            pk, expanded = stack.pop()
            if pk in visited:
                continue
            if expanded:
                visiting.remove(pk)
                visited.add(pk)
                if pk == target or levels[pk] != "mastered":
                    ordered.append(pk)
            else:
                if pk in visiting:
                    raise ContractError("LEARNING_DEPENDENCY_NOT_READY", "知识依赖尚未就绪", status=503, retryable=True)
                visiting.add(pk)
                stack.append((pk, True))
                stack.extend((pre, False) for pre in reversed(dependencies[pk]))
    return ordered[:MAX_STEPS], {pre for dep in ordered[:MAX_STEPS] for pre in dependencies[dep]}


def choose(user_id, points, target):
    ratings = dict(StudentKnowledgeState.objects.filter(user_id=user_id).values_list("knowledge_point_id", "rating"))
    evidence = summaries([user_id])
    levels = {pk: evidence.get((user_id, pk), EMPTY).level for pk in points}
    mappings = visible_mappings().exclude(problem_id__in=completed(user_id).values("problem_id"))
    if target:
        roots = [target.pk]
    else:
        available = set(mappings.values_list("knowledge_point_id", flat=True))
        # Never describe missing evidence as a weakness. Keep weak topics even when out of exercises.
        roots = sorted((pk for pk in points if levels[pk] != "mastered" and (pk in available or pk in ratings)),
                       key=lambda pk: (PRIORITY[levels[pk]], pk not in available, ratings.get(pk, DEFAULT_RATING),
                                       points[pk].level, points[pk].code))
    ordered, dependencies = dependency_order(points, roots, levels, target.pk if target else None)
    difficulty = {(p, k): r for p, k, r in ProblemKnowledgeRating.objects.filter(
        knowledge_point_id__in=ordered).values_list("problem_id", "knowledge_point_id", "rating")}
    candidates = defaultdict(list)
    mappings = mappings.filter(knowledge_point_id__in=ordered).select_related("problem").defer(
        "problem__description", "problem__input_description", "problem__output_description", "problem__hint", "problem__template", "problem__samples")
    for mapping in mappings:
        problem, pk = mapping.problem, mapping.knowledge_point_id
        rating = difficulty.get((problem.pk, pk), Decimal({"Low": 1000, "High": 1500}.get(problem.difficulty, 1200)))
        probability = pass_rate(ratings.get(pk, DEFAULT_RATING), rating)
        # For a sparse bank, admit a ten percentage point margin only after exhausting the target band.
        if .40 <= probability <= .90:
            candidates[pk].append(Candidate(problem, rating, probability, mapping.role == "primary"))
    used = set()
    for pk in ordered:
        options = sorted(candidates[pk], key=Candidate.rank)
        chosen = next((x for x in options if x.problem.pk not in used and judgeable(x.problem)), None)
        if chosen:
            used.add(chosen.problem.pk)
        if target and pk == target.pk:
            code, text = "target_practice", "练习你选定的目标知识点。"
        elif target or pk in dependencies:
            code, text = "prerequisite_review", "先复习后续练习需要的前置知识。"
        elif levels[pk] == "weak":
            code, text = "weakness_practice", "最近不同题的通过比例低于一半，建议先复习。"
        elif levels[pk] == "unknown":
            code, text = "initial_practice", "有效样本还少，可以先试一道题。"
        else:
            code, text = "continued_practice", "继续练习这个知识点，检查能否独立完成。"
        if not chosen:
            text = ("先复习后续练习需要的前置知识。" if code == "prerequisite_review" else "") + "暂无难度合适的可判题练习，可以先回顾知识点。"
        yield points[pk], ratings.get(pk, DEFAULT_RATING), levels[pk], chosen, code, text
