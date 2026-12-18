export function HowItWorks() {
  return (
    <details className="how">
      <summary>How it works (presenter notes)</summary>
      <ol className="how-steps">
        <li><b>Investigator asks.</b> Mid-case questions (“warn or suspend?”, “is this abusive?”, “which SOP?”) arrive live — instead of a SIM ticket and a 4-hour wait.</li>
        <li><b>Agents collaborate.</b> Intake → Classifier → Retriever (RAG over SOPs) → Drafter write a cited answer in seconds.</li>
        <li><b>Guardrails + evals.</b> Guardrail agent blocks PII leaks, prompt injection and low-confidence suspend/ban advice; Evaluator scores groundedness on every answer.</li>
        <li><b>Gaps become knowledge.</b> Low-confidence questions cluster; at 3 similar the Curator drafts an SOP for an SME. Their answer is learned into the KB and the backlog is re-answered automatically.</li>
      </ol>
    </details>
  );
}
