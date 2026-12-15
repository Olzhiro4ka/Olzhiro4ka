"""Small SVG primitives shared by the profile panels."""

from html import escape

STYLE = """
  svg { --bg:#110f1b; --edge:#302743; --fg:#f6f3ff; --sub:#bbb2d0; --accent:#bd98ff;
        --off:#251d37; --low:#51348a; --mid:#7950d2; --high:#9f70fa; --peak:#e3b8ff }
  @media (prefers-color-scheme:light) {
    svg { --bg:#fbf9ff; --edge:#e5daf7; --fg:#211732; --sub:#605472; --accent:#6832bf;
          --off:#eee8f9; --low:#c4abf5; --mid:#a077ef; --high:#7841d1; --peak:#43178b }
  }
  text { font-family:"SFMono-Regular",Menlo,Consolas,"Liberation Mono",monospace }
  @media (prefers-reduced-motion:no-preference) {
    @keyframes appear { from {opacity:0} to {opacity:1} }
    .enter { animation:appear .32s ease-out backwards; animation-delay:var(--delay) }
  }
"""


def svg(title, height, content, width=840, style=""):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<title>{escape(title)}</title>
<style>{STYLE}{style}</style>
{content}
</svg>
"""


def panel(x, y, width, height):
    return (
        f'<rect x="{x + 0.5}" y="{y + 0.5}" width="{width - 1}" height="{height - 1}" '
        'rx="10" fill="var(--bg)" stroke="var(--edge)"/>'
    )


def label(x, y, value, size=14, color="fg", anchor="start", bold=False):
    weight = ' font-weight="bold"' if bold else ""
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" fill="var(--{color})" '
        f'text-anchor="{anchor}"{weight}>{escape(str(value))}</text>'
    )


def heading(x, y, title):
    return f'<rect x="{x}" y="{y - 11}" width="10" height="10" rx="2" fill="var(--high)"/>' + label(
        x + 19, y, title, 18, bold=True
    )


def reveal(content, delay):
    return f'<g class="enter" style="--delay:{delay:.2f}s">{content}</g>'
