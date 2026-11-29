import json
import os
import urllib.request
from datetime import datetime
from xml.sax.saxutils import escape

USERNAME = "paulohenrif"
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")

if not TOKEN:
    raise RuntimeError("Token não encontrado. Defina GITHUB_TOKEN ou GH_TOKEN.")

GRAPHQL_QUERY = """
query($username: String!) {
  user(login: $username) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            contributionCount
            date
            weekday
          }
        }
      }
    }
  }
}
"""


def fetch_contributions():
    payload = json.dumps({
        "query": GRAPHQL_QUERY,
        "variables": {"username": USERNAME},
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": f"{USERNAME}-profile-generator",
        },
        method="POST",
    )

    with urllib.request.urlopen(req) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if "errors" in data:
        raise RuntimeError(f"Erro na API GraphQL: {data['errors']}")

    return data["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def compute_stats(calendar):
    weeks = calendar["weeks"]
    days = [d for w in weeks for d in w["contributionDays"]]
    total = calendar["totalContributions"]

    active_days = sum(1 for d in days if d["contributionCount"] > 0)
    best_day = max((d["contributionCount"] for d in days), default=0)
    daily_avg = total / len(days) if days else 0.0

    # Maior streak
    longest_streak = 0
    running = 0
    for d in days:
        if d["contributionCount"] > 0:
            running += 1
            longest_streak = max(longest_streak, running)
        else:
            running = 0

    # Streak atual (tolera hoje ainda sem commit se ontem teve)
    current_streak = 0
    idx = len(days) - 1
    if idx >= 0 and days[idx]["contributionCount"] == 0:
        idx -= 1
    while idx >= 0 and days[idx]["contributionCount"] > 0:
        current_streak += 1
        idx -= 1

    # Totais mensais (últimos 12 meses)
    monthly = {}
    for d in days:
        ym = d["date"][:7]
        monthly[ym] = monthly.get(ym, 0) + d["contributionCount"]

    sorted_months = sorted(monthly.items())[-12:]
    return {
        "total": total,
        "active_days": active_days,
        "best_day": best_day,
        "daily_avg": daily_avg,
        "longest_streak": longest_streak,
        "current_streak": current_streak,
        "monthly": sorted_months,
    }


def level_color(count):
    if count == 0:
        return "#161b22", False
    if count <= 3:
        return "#0e4429", False
    if count <= 6:
        return "#006d32", False
    if count <= 10:
        return "#26a641", True
    return "#39d353", True


def build_contributions_svg(calendar):
    weeks = calendar["weeks"]
    total = calendar["totalContributions"]

    cell = 11
    gap = 3
    step = cell + gap
    start_x = 46
    start_y = 66

    rects = []
    month_labels = []
    last_month = None
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

    for w_idx, week in enumerate(weeks):
        x = start_x + w_idx * step
        first_day = week["contributionDays"][0]
        dt = datetime.strptime(first_day["date"], "%Y-%m-%d")
        if dt.month != last_month and w_idx < len(weeks) - 1:
            month_labels.append(
                f'<text x="{x}" y="{start_y - 10}" class="axis">{month_names[dt.month - 1]}</text>'
            )
            last_month = dt.month

        for day in week["contributionDays"]:
            y = start_y + day["weekday"] * step
            color, glow = level_color(day["contributionCount"])
            flt = ' filter="url(#neon)"' if glow else ""
            rects.append(
                f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="{color}"{flt}/>'
            )

    legend_colors = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]
    legend_rects = "".join(
        f'<rect x="{732 + i * 14}" y="176" width="10" height="10" rx="2" fill="{c}"/>'
        for i, c in enumerate(legend_colors)
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="850" height="205" viewBox="0 0 850 205">
  <defs>
    <filter id="neon" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="2.2" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <style>
      .cmd {{ font: 600 13px 'JetBrains Mono', 'Fira Code', Consolas, monospace; fill: #e6edf3; }}
      .prompt {{ fill: #39d353; }}
      .axis {{ font: 10px 'JetBrains Mono', Consolas, monospace; fill: #7d8590; }}
      .foot {{ font: 11px 'JetBrains Mono', Consolas, monospace; fill: #8b949e; }}
    </style>
  </defs>

  <rect width="850" height="205" rx="12" fill="#0d1117" stroke="#21262d" stroke-width="1.5"/>

  <text x="425" y="32" text-anchor="middle" class="cmd">
    <tspan class="prompt">{USERNAME}@github</tspan> ~ $ ./contributions.sh
  </text>

  {''.join(month_labels)}

  <text x="16" y="{start_y + 1 * step + 9}" class="axis">Mon</text>
  <text x="16" y="{start_y + 3 * step + 9}" class="axis">Wed</text>
  <text x="16" y="{start_y + 5 * step + 9}" class="axis">Fri</text>

  {''.join(rects)}

  <text x="46" y="185" class="foot">{total:,} contributions in the last year</text>
  <text x="702" y="185" class="axis">Less</text>
  {legend_rects}
  <text x="806" y="185" class="axis">More</text>
</svg>
"""


def build_whoami_svg(stats):
    ascii_path = "ascii.txt"
    if os.path.exists(ascii_path):
        with open(ascii_path, "r", encoding="utf-8") as f:
            raw_lines = f.read().splitlines()[:28]
    else:
        raw_lines = [f"> {USERNAME}"]

    ascii_tspans = []
    line_height = 11.2
    start_y = 78 + max(0, (26 - len(raw_lines)) * line_height / 2)
    for i, line in enumerate(raw_lines):
        safe = escape(line).replace(" ", "&#160;")
        ascii_tspans.append(
            f'<text x="36" y="{start_y + i * line_height:.1f}" class="ascii">{safe}</text>'
        )

    cards = [
        ("Current Streak", f"{stats['current_streak']}d", "#39d353"),
        ("Longest Streak", f"{stats['longest_streak']}d", "#39d353"),
        ("Total Commits", f"{stats['total']:,}", "#e6edf3"),
        ("Active Days", f"{stats['active_days']}", "#e6edf3"),
        ("Best Day", f"{stats['best_day']}", "#e6edf3"),
        ("Daily Average", f"{stats['daily_avg']:.1f}", "#e6edf3"),
    ]

    card_svgs = []
    for idx, (label, value, color) in enumerate(cards):
        col = idx % 2
        row = idx // 2
        cx = 420 + col * 204
        cy = 68 + row * 68
        card_svgs.append(f"""
  <rect x="{cx}" y="{cy}" width="192" height="58" rx="8" fill="#161b22" stroke="#21262d"/>
  <text x="{cx + 14}" y="{cy + 20}" class="label">{label}</text>
  <text x="{cx + 14}" y="{cy + 45}" class="val" fill="{color}">{value}</text>""")

    # Gráfico de barras mensal
    monthly = stats["monthly"]
    max_val = max((v for _, v in monthly), default=1) or 1
    bars = []
    bar_area_x = 434
    bar_base_y = 358
    max_bar_h = 62
    bar_w = 18
    bar_step = 31

    for i, (ym, val) in enumerate(monthly):
        h = max(4, int((val / max_val) * max_bar_h)) if val > 0 else 3
        bx = bar_area_x + i * bar_step
        by = bar_base_y - h
        fill = "#39d353" if val == max_val and val > 0 else "#26a641"
        flt = ' filter="url(#neon2)"' if val == max_val and val > 0 else ""
        month_num = ym.split("-")[1]
        bars.append(
            f'<rect x="{bx}" y="{by}" width="{bar_w}" height="{h}" rx="3" fill="{fill}"{flt}/>'
            f'<text x="{bx + bar_w / 2}" y="{bar_base_y + 14}" text-anchor="middle" class="axis">{month_num}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="850" height="405" viewBox="0 0 850 405">
  <defs>
    <filter id="neon2" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="2.5" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <style>
      .cmd {{ font: 600 13px 'JetBrains Mono', 'Fira Code', Consolas, monospace; fill: #e6edf3; }}
      .prompt {{ fill: #39d353; }}
      .ascii {{ font: 9.5px 'JetBrains Mono', 'Courier New', monospace; fill: #c9d1d9; white-space: pre; }}
      .label {{ font: 11px 'JetBrains Mono', Consolas, monospace; fill: #7d8590; }}
      .val {{ font: 700 22px 'JetBrains Mono', Consolas, monospace; }}
      .axis {{ font: 9.5px 'JetBrains Mono', Consolas, monospace; fill: #7d8590; }}
    </style>
  </defs>

  <rect width="850" height="405" rx="12" fill="#0d1117" stroke="#21262d" stroke-width="1.5"/>

  <text x="425" y="34" text-anchor="middle" class="cmd">
    <tspan class="prompt">{USERNAME}@github</tspan> ~ $ whoami
  </text>

  <!-- Painel Esquerdo: ASCII -->
  <rect x="20" y="54" width="382" height="331" rx="10" fill="#090d12" stroke="#21262d"/>
  {''.join(ascii_tspans)}

  <!-- Painel Direito: Métricas -->
  {''.join(card_svgs)}

  <!-- Painel Direito: Gráfico Mensal -->
  <rect x="420" y="274" width="396" height="111" rx="8" fill="#161b22" stroke="#21262d"/>
  <text x="434" y="291" class="label">Monthly Activity (last 12 months)</text>
  {''.join(bars)}
</svg>
"""


def main():
    os.makedirs("assets", exist_ok=True)
    calendar = fetch_contributions()
    stats = compute_stats(calendar)

    with open("assets/contributions.svg", "w", encoding="utf-8") as f:
        f.write(build_contributions_svg(calendar))

    with open("assets/whoami.svg", "w", encoding="utf-8") as f:
        f.write(build_whoami_svg(stats))

    print("SVGs gerados com sucesso em assets/!")


if __name__ == "__main__":
    main()