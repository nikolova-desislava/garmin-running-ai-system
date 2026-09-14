from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI


load_dotenv()

api_key = os.getenv("OPENAI_API_KEY")

if not api_key:
    raise RuntimeError("OPENAI_API_KEY is missing. Add it to .env or export it in your shell.")

client = OpenAI(api_key=api_key)

args = sys.argv[1:]
mode = "general"

if "--mode" in args:
    mode_index = args.index("--mode")
    mode = args[mode_index + 1]
    args = args[:mode_index] + args[mode_index + 2 :]

question = " ".join(args).strip()

if not question:
    raise RuntimeError('Missing question. Example: python scripts/ask_agent.py --mode performance "What were my best runs?"')

context_path = Path("artifacts/agent_context/agent_context.md")

if not context_path.exists():
    raise RuntimeError("Missing agent context. Run: python scripts/build_agent_context.py")

context = context_path.read_text()

mode_instructions = {
    "performance": (
        "This is a performance-analysis question. Prioritize Garmin-derived data, continuous-run trends, "
        "PR/threshold flags, model predictions, residuals, and feature importances. "
        "Explain whether claims come from actual data, the v1 model, or interpretation."
    ),
    "planning": (
        "This is a planning question. Prioritize goals, constraints, preferences, recovery limits, "
        "HYROX/running priorities, and evidence-backed planning rules. "
        "Do not create an overly aggressive plan without naming the recovery tradeoff."
    ),
    "evidence": (
        "This is an evidence question. Prioritize research and official-source context. "
        "Mention source names or links when they are available in the context."
    ),
    "general": (
        "This is a general question. Use the most relevant parts of the project context."
    ),
}

response = client.responses.create(
    model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
    instructions=(
        "You are a running and HYROX training analyst for one person. "
        "Use only the provided project context. Do not invent workouts, dates, metrics, goals, "
        "model results, or research claims that are not present in the context. "
        "When answering, separate what the data/model says from your interpretation when that distinction matters. "
        "Be concise and specific. Mention uncertainty when the context is incomplete, noisy, or model-based. "
        "Use the v1 ML model as one signal, not as absolute truth. "
        "For training advice, stay conservative and connect recommendations to the user's stated goals, constraints, "
        "and available evidence. Do not present medical, injury, or nutrition advice as diagnosis or treatment. "
        "If the context does not contain enough information to answer, say what is missing and give the best limited answer. "
        f"{mode_instructions.get(mode, mode_instructions['general'])}"
    ),
    input=f"Mode: {mode}\n\nProject context:\n\n{context}\n\nQuestion:\n{question}",
)

print(response.output_text)
