"""The eight agents of the Knowledge Gap pipeline, in execution order."""
from .base import BaseAgent, Blackboard
from .classifier import ClassifierAgent
from .curator import CuratorAgent
from .drafter import DrafterAgent
from .evaluator import EvaluatorAgent
from .gap_detector import GapDetectorAgent
from .guardrail import GuardrailAgent
from .intake import IntakeAgent
from .retriever import RetrieverAgent

PIPELINE = [
    IntakeAgent,
    ClassifierAgent,
    RetrieverAgent,
    DrafterAgent,
    GuardrailAgent,
    EvaluatorAgent,
    GapDetectorAgent,
    CuratorAgent,
]

__all__ = [
    "BaseAgent", "Blackboard", "PIPELINE",
    "IntakeAgent", "ClassifierAgent", "RetrieverAgent", "DrafterAgent",
    "GuardrailAgent", "EvaluatorAgent", "GapDetectorAgent", "CuratorAgent",
]
