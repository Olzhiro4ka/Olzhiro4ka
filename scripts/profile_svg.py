"""Text-only SVG components for the GitHub profile."""

from html import escape

STYLE = """
  svg { --bg:#100b0e; --fg:#fff5ee; --sub:#c7afb1; --line:#92464a;
        --accent:#ff5953; --low:#bc3941; --mid:#ff3839; --high:#ff735d; --peak:#ffc6a5 }
  @media (prefers-color-scheme:light) {
    svg { --bg:#fffaf6; --fg:#29181b; --sub:#695456; --line:#bf7871;
          --accent:#c11621; --low:#c85e53; --mid:#e02c2b; --high:#a61822; --peak:#5f0c1a }
  }
  svg { background:var(--bg) }
  text { font-family:"SFMono-Regular",Menlo,Consolas,"Liberation Mono",monospace; white-space:pre }
  .noise { opacity:0 }
  @media (prefers-reduced-motion:no-preference) {
    @keyframes print {
      from { clip-path:inset(-5% 100% -5% -5%) }
      to { clip-path:inset(-5% 0 -5% -5%) }
    }
    @keyframes scan {
      from { clip-path:inset(-5% 86% -5% 0); opacity:1 }
      to { clip-path:inset(-5% -14% -5% 100%); opacity:1 }
    }
    .print, .noise { transform-box:fill-box; animation:print var(--time) steps(var(--steps)) var(--start) backwards }
    .noise { animation-name:scan; animation-fill-mode:none }
    @keyframes blink { 50% {opacity:0} }
    .cursor { animation:blink .8s step-end 4 }
  }
"""


def svg(title, height, content, width=840, style=""):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<title>{escape(title)}</title>
<style>{STYLE}{style}</style>
{content}
</svg>
"""


def label(x, y, value, size=15, color="fg", anchor="start", bold=False):
    weight = ' font-weight="bold"' if bold else ""
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" fill="var(--{color})" '
        f'text-anchor="{anchor}"{weight}>{escape(str(value))}</text>'
    )


def reveal(content, delay=0, duration=0.55, steps=36, noise=""):
    """Print a row in discrete character steps, optionally preceded by a band of glyphs."""
    timing = f"--start:{delay:.2f}s;--time:{duration:.2f}s;--steps:{steps}"
    overlay = f'<g class="noise" aria-hidden="true">{noise}</g>' if noise else ""
    return f'<g style="{timing}">{overlay}<g class="print">{content}</g></g>\n'


def heading(number, name, command, y=29):
    left = label(20, y, f"[{number:02}]", 15, "accent", bold=True)
    left += label(69, y, name, 18, bold=True)
    x = 89 + 11 * len(name)
    end = 800 - len(command) * 8.5
    rule = label(x, y, "-" * int((end - x) / 8.5), 14, "line")
    right = label(820, y, command, 14, "sub", "end")
    return left + reveal(rule + right, 0, 0.6, 70)


def shortcut(caption):
    text = label(100, 30, f"[ {caption} ]", 14.5, "accent", "middle", True)
    return svg(caption, 48, reveal(text, 0, 0.4, len(caption) + 4), width=201)
