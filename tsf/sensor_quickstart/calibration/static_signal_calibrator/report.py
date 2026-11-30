"""Write report.html: the template next to this file with the session's data
embedded, so the report is one file that opens anywhere, offline included."""

from pathlib import Path

from analysis import to_json

TEMPLATE = Path(__file__).with_name("report_template.html")
PLACEHOLDER = "/*__REPORT_DATA__*/null"


def write_report(path, data: dict):
    html = TEMPLATE.read_text(encoding="utf-8")
    # "</" would end the <script> early if a name held one
    payload = to_json(data).replace("</", "<\\/")
    Path(path).write_text(html.replace(PLACEHOLDER, payload, 1), encoding="utf-8")
