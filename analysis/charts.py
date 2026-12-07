import base64
import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def figure_html(figure) -> str:
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", dpi=110, bbox_inches="tight")
    plt.close(figure)
    return f'<img alt="chart" src="data:image/png;base64,{base64.b64encode(buffer.getvalue()).decode()}">'


def line_chart(series: dict[str, tuple[list, list]], title: str, y_label: str) -> str:
    figure, axis = plt.subplots(figsize=(8, 3.2))
    for name, (x_values, y_values) in series.items():
        axis.plot(x_values, y_values, label=name, linewidth=1.8)
    axis.set_title(title, fontsize=11)
    axis.set_xlabel("two-week period")
    axis.set_ylabel(y_label)
    axis.grid(alpha=0.3)
    if len(series) > 1:
        axis.legend(fontsize=8, frameon=False)
    return figure_html(figure)


PAGE_STYLE = """
:root { --text: #1d1d1f; --muted: #6e6e73; --line: #d2d2d7; --background: #ffffff; --panel: #f5f5f7; }
@media (prefers-color-scheme: dark) {
  :root { --text: #f5f5f7; --muted: #a1a1a6; --line: #3a3a3c; --background: #1c1c1e; --panel: #2c2c2e; }
  img { filter: invert(0.9) hue-rotate(180deg); }
}
body { font: 15px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color: var(--text);
       background: var(--background); max-width: 1100px; margin: 0 auto; padding: 24px 16px 64px; }
h1 { font-size: 26px; } h2 { font-size: 20px; margin-top: 40px; border-bottom: 1px solid var(--line); padding-bottom: 6px; }
h3 { font-size: 16px; margin-top: 24px; }
table { border-collapse: collapse; margin: 8px 0 16px; font-size: 13px; display: block; overflow-x: auto; }
th, td { border-bottom: 1px solid var(--line); padding: 4px 10px; text-align: left; vertical-align: top; }
th { color: var(--muted); font-weight: 600; }
.note { color: var(--muted); font-style: italic; }
.views { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
.views div { background: var(--panel); border-radius: 8px; padding: 10px 12px; }
img { max-width: 100%; }
"""


def page(title: str, body: str) -> str:
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>'
            f"<style>{PAGE_STYLE}</style></head><body>{body}</body></html>")
