"""The nine pipeline agents (in execution order) plus the VerifierAgent."""
from .base import BaseAgent, Blackboard
from .classifier import ClassifierAgent
from .curator import CuratorAgent
from .drafter import DrafterAgent
from .evaluator import EvaluatorAgent
from .gap_detector import GapDetectorAgent
from .guardrail import GuardrailAgent
from .intake import IntakeAgent
from .retriever import RetrieverAgent
from .verifier import VerifierAgent  # runs on SME resolution, not per question
from .action_planner import ActionPlannerAgent

PIPELINE = [
    IntakeAgent,
    ClassifierAgent,
    RetrieverAgent,
    DrafterAgent,
    GuardrailAgent,
    EvaluatorAgent,
    GapDetectorAgent,
    CuratorAgent,
    ActionPlannerAgent,
]

__all__ = [
    "BaseAgent", "Blackboard", "PIPELINE",
    "IntakeAgent", "ClassifierAgent", "RetrieverAgent", "DrafterAgent",
    "GuardrailAgent", "EvaluatorAgent", "GapDetectorAgent", "CuratorAgent", "ActionPlannerAgent", "VerifierAgent",
]
