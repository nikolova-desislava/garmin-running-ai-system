import re
from pathlib import Path
import streamlit as st
from garmin_training import reports
MARKDOWN_IMAGE_PATTERN = re.compile(r"!\[(?P<alt>[^\]]*)\]\((?P<path>[^)]+)\)")

def read_text(path: Path) -> str:
    return path.read_text() if path.exists() else ""

def render_markdown_with_local_images(markdown: str, base_path: Path) -> None:
    cursor = 0
    for match in MARKDOWN_IMAGE_PATTERN.finditer(markdown):
        preceding_text = markdown[cursor : match.start()].strip()
        if preceding_text:
            st.markdown(preceding_text)

        image_path = base_path / match.group("path")
        if image_path.exists():
            st.image(str(image_path), caption=match.group("alt"), use_container_width=True)
        else:
            st.warning(f"Missing report image: {image_path}")

        cursor = match.end()

    remaining_text = markdown[cursor:].strip()
    if remaining_text:
        st.markdown(remaining_text)

def render_insights() -> None:
    st.header("Performance Report")
    st.caption("Generate and review the latest markdown performance report.")

    if st.button("Generate report", type="primary"):
        with st.spinner("Generating report..."):
            output = reports.generate_performance_report()
        st.session_state["latest_report_path"] = str(output)
        st.success(f"Wrote report: {output}")

    report_path = Path(st.session_state.get("latest_report_path", reports.OUTPUT))
    report_text = read_text(report_path)

    if not report_text:
        st.info("No report found yet. Click Generate report to create one.")
        return

    st.subheader("Latest report")

    st.download_button(
        "Download markdown",
        data=report_text,
        file_name=report_path.name,
        mime="text/markdown",
    )

    with st.expander("Report markdown", expanded=True):
        render_markdown_with_local_images(report_text, report_path.parent)
