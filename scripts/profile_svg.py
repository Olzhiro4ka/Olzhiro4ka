"""Small SVG primitives shared by the profile panels."""

from html import escape

STYLE = """
  svg { --bg:#100b0e; --edge:#302026; --fg:#fff6f5; --sub:#c4afb1; --accent:#ff5953;
        --off:#29151a; --low:#791522; --mid:#bd1d29; --high:#f42e33; --peak:#ff8974 }
  @media (prefers-color-scheme:light) {
    svg { --bg:#fffaf6; --edge:#e8d7d4; --fg:#29181b; --sub:#695456; --accent:#b81525;
          --off:#f4e4e0; --low:#ffaaa1; --mid:#ff6357; --high:#d9232b; --peak:#8b0d20 }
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
