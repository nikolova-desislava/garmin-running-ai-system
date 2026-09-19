from __future__ import annotations

from pathlib import Path

import streamlit as st

from garmin_training.reports import FIGURE_DIR, OUTPUT as REPORT_PATH, generate_performance_report


st.set_page_config(
    page_title="Garmin Training Dashboard",
    layout="wide",
)


def read_text(path: Path) -> str:
    return path.read_text() if path.exists() else ""


def report_figures() -> list[Path]:
    if not FIGURE_DIR.exists():
        return []
    return sorted(FIGURE_DIR.glob("*.png"))


st.title("Garmin Training Dashboard")

st.header("Performance Report")
st.caption("Generate and review the latest markdown performance report.")

if st.button("Generate report", type="primary"):
    with st.spinner("Generating report..."):
        output = generate_performance_report()
    st.session_state["latest_report_path"] = str(output)
    st.success(f"Wrote report: {output}")

report_path = Path(st.session_state.get("latest_report_path", REPORT_PATH))
report_text = read_text(report_path)

if report_text:
    st.subheader("Latest report")

    st.download_button(
        "Download markdown",
        data=report_text,
        file_name=report_path.name,
        mime="text/markdown",
    )

    with st.expander("Report markdown", expanded=True):
        st.markdown(report_text)

    figures = report_figures()
    if figures:
        st.subheader("Report figures")
        for figure in figures:
            st.image(str(figure), caption=figure.name, use_container_width=True)
else:
    st.info("No report found yet. Click Generate report to create one.")
