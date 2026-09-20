from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from garmin_training.db import create_db_engine, create_session_factory
from garmin_training.planning_lifecycle import accepted_version, get_active_plan


EVIDENCE_PATH = Path("knowledge/evidence_sources/sources.md")
PERSONAL_CONTEXT_PATHS = [
    Path("knowledge/personal_profile/goals.md"),
    Path("knowledge/personal_profile/preferences.md"),
    Path("knowledge/personal_profile/constraints.md"),
    Path("knowledge/planning_rules/model_usage.md"),
    Path("knowledge/planning_rules/training_plan_rules.md"),
]

TAG_KEYWORDS = {
    "hyrox-official": ["hyrox", "race", "station", "stations", "sled", "wall ball", "rulebook"],
    "running-progression": ["progression", "increase", "volume", "distance", "injury", "10%"],
    "running-intensity": ["easy", "intensity", "polarized", "threshold", "zone"],
    "intervals": ["interval", "intervals", "hiit", "vo2", "speed"],
    "strength-running": ["strength", "plyo", "plyometric", "squat", "deadlift", "running economy"],
    "concurrent-training": ["concurrent", "hybrid", "strength and endurance", "same day", "sequence"],
    "taper-deload": ["taper", "deload", "race week", "peak"],
    "recovery-sleep": ["recovery", "sleep", "nap", "rest", "soreness"],
    "dance-load": ["dance", "dancing", "heels", "ankle", "knee"],
}

MODE_INSTRUCTIONS = {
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
    "general": "This is a general question. Use the most relevant parts of the project context.",
}


def retrieve_evidence(question: str, max_sections: int = 8) -> str:
    evidence_text = EVIDENCE_PATH.read_text()
    raw_sections = evidence_text.split("\n### ")
    intro = raw_sections[0]
    sections = ["### " + section for section in raw_sections[1:]]

    question_lower = question.lower()
    selected_tags = [
        tag
        for tag, keywords in TAG_KEYWORDS.items()
        if any(keyword in question_lower for keyword in keywords)
    ]

    scored_sections = []
    for section in sections:
        section_lower = section.lower()
        score = sum(5 for tag in selected_tags if f"`{tag}`" in section_lower)
        score += sum(1 for word in question_lower.split() if len(word) > 4 and word in section_lower)
        if score > 0:
            scored_sections.append((score, section))

    scored_sections.sort(key=lambda item: item[0], reverse=True)
    retrieved = [section for _, section in scored_sections[:max_sections]]

    if not retrieved:
        return intro + "\n\nNo specific evidence sections matched the question."

    return intro + "\n\n## Retrieved Evidence\n\n" + "\n\n".join(retrieved)


def build_agent_context(question: str, mode: str) -> str:
    if mode == "evidence":
        personal_context = "\n\n".join(path.read_text() for path in PERSONAL_CONTEXT_PATHS)
        return personal_context + "\n\n" + retrieve_evidence(question)

    context_path = Path("artifacts/agent_context/agent_context.md")
    if not context_path.exists():
        raise RuntimeError("Missing agent context. Run: python scripts/build_agent_context.py")

    context = context_path.read_text()

    report_path = Path("artifacts/reports/performance_report.md")
    if mode == "performance" and report_path.exists():
        context = context + "\n\n# Generated Performance Report\n\n" + report_path.read_text()

    if mode == "planning":
        session_factory = create_session_factory(create_db_engine())
        with session_factory() as session:
            plan = get_active_plan(session)
            current = accepted_version(plan) if plan else None
            if current is not None:
                context = (
                    context
                    + f"\n\n# Current Accepted Training Plan: version {current.version_number}\n\n"
                    + current.rendered_markdown
                )

    return context


def ask_agent(question: str, mode: str = "general") -> str:
    load_dotenv()

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is missing. Add it to .env or export it in your shell.")

    client = OpenAI(api_key=api_key)
    context = build_agent_context(question, mode)

    response = client.responses.create(
        model=os.getenv("OPENAI_MODEL", "gpt-6-astra"),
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
            f"{MODE_INSTRUCTIONS.get(mode, MODE_INSTRUCTIONS['general'])}"
        ),
        input=f"Mode: {mode}\n\nProject context:\n\n{context}\n\nQuestion:\n{question}",
    )

    return response.output_text
