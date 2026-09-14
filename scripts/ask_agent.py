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

question = " ".join(sys.argv[1:]).strip()

if not question:
    raise RuntimeError('Missing question. Example: python scripts/ask_agent.py "What were my best runs?"')

context_path = Path("artifacts/agent_context/agent_context.md")

if not context_path.exists():
    raise RuntimeError("Missing agent context. Run: python scripts/build_agent_context.py")

context = context_path.read_text()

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
        "If the context does not contain enough information to answer, say what is missing and give the best limited answer."
    ),
    input=f"Project context:\n\n{context}\n\nQuestion:\n{question}",
)

print(response.output_text)
