"""The eight pipeline agents (in execution order) plus the VerifierAgent."""
from .base import BaseAgent, Blackboard
from .classifier import ClassifierAgent
from .curator import CuratorAgent
from .drafter import DrafterAgent
from .evaluator import EvaluatorAgent
from .gap_detector import GapDetectorAgent
from .guardrail import GuardrailAgent
from .intake import IntakeAgent
from .retriever import RetrieverAgent
from .verifier import VerifierAgent  # 9th agent: runs on SME resolution, not per question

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
    "GuardrailAgent", "EvaluatorAgent", "GapDetectorAgent", "CuratorAgent", "VerifierAgent",
]
