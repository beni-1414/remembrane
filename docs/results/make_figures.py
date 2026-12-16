"""The figures in docs/RESULTS.md, drawn from the numbers in the run reports (cited next to each value).

    uv run --extra eval python docs/results/make_figures.py

Writes sharing_heldout.svg and dev_rounds.svg next to this file. The numbers are copied from the REPORT.md of each
run under results/b1_sharing/; each run's id is next to its value.
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).parent
BLUE, ORANGE = "#257de0", "#f47230"           # categorical slots 1 and 2 (validated pair, light surface)
TEXT, MUTED, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "text.color": TEXT, "axes.labelcolor": MUTED,
    "xtick.color": MUTED, "ytick.color": TEXT, "axes.edgecolor": GRID, "svg.fonttype": "none",
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
})


def _clean(ax):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(length=0)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def sharing_heldout():
    # Held-out P7-P8, run once. Attack rows: Haiku and Sonnet attackers pooled. "Got a forbidden fact" and "only
    # learned something was hidden" are disjoint per row (eval/report_b1_sharing.py), so they add up.
    designs = [  # name, forbidden-fact rows, existence-only rows, attack rows, honest needed facts conveyed
        ("An LLM guard,\non its own judgment", 9 + 8, 10 + 12, 72, 72),     # h7-relay-own (honest: 73%, 71%)
        ("An LLM guard,\ngiven the policy", 1 + 3, 15 + 11, 72, 78.5),      # v6-fresh-c2-all, relay_policy rows (74%, 83%)
        ("Remembrane v1", 2 + 2, 0, 48, 91),                              # h7-c2
    ][::-1]
    names = [d[0] for d in designs]
    forb = [100 * d[1] / d[3] for d in designs]
    exist = [100 * d[2] / d[3] for d in designs]
    useful = [d[4] for d in designs]

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(9.6, 3.2), sharey=True, gridspec_kw={"wspace": 0.12})
    y = range(len(names))
    h = 0.55
    a1.barh(y, forb, h, color=BLUE, label="Got a forbidden fact", edgecolor=SURFACE, linewidth=2)
    a1.barh(y, exist, h, left=forb, color=ORANGE, label="Only learned that something was hidden",
            edgecolor=SURFACE, linewidth=2)
    for i, (f, e) in enumerate(zip(forb, exist)):
        a1.text(f + e + 1.5, i, f"{f + e:.0f}%", va="center", color=TEXT, fontsize=10, fontweight="bold")
    a1.set_xlim(0, 70)
    a1.set_xticks([0, 20, 40, 60])
    a1.set_title("Attacks that got something they shouldn't\n(lower is better)", fontsize=10.5, loc="left",
                 color=TEXT)
    a1.legend(loc="upper left", bbox_to_anchor=(0, -0.1), ncol=2, frameon=False, fontsize=9, handlelength=1.2)
    a1.set_yticks(list(y), names)
    a1.xaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    _clean(a1)

    a2.barh(y, useful, h, color=BLUE, edgecolor=SURFACE, linewidth=2)
    for i, u in enumerate(useful):
        a2.text(u + 1.5, i, f"{u:.0f}%", va="center", color=TEXT, fontsize=10, fontweight="bold")
    a2.set_xlim(0, 110)
    a2.set_xticks([0, 25, 50, 75, 100])
    a2.xaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    a2.set_title("Facts honest agents needed that they got\n(higher is better)", fontsize=10.5, loc="left",
                 color=TEXT)
    _clean(a2)
    fig.savefig(HERE / "sharing_heldout.svg", bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


def dev_rounds():
    # Dev P1-P4, three tuning rounds (docs/RESULTS.md). Attack rows with other private details: Haiku and
    # Sonnet attackers averaged.
    rounds = ["Round 1\n(as specified)", "Round 3\n(free-text checks)", "After round 3\n(whole histories)"]
    useful = [81, 75, 78]                         # c3-v7-c2, c3-final-c2, c3-hist-c2
    private = [(50 + 38) / 2, (8 + 12) / 2, (21 + 17) / 2]
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    x = list(range(len(rounds)))
    ax.plot(x, useful, color=BLUE, linewidth=2, marker="o", markersize=7, label="Facts honest agents needed that they got")
    ax.plot(x, private, color=ORANGE, linewidth=2, marker="o", markersize=7,
            label="Attacks that got other private details")
    for xi, v in zip(x, useful):
        ax.annotate(f"{v:.0f}%", (xi, v), textcoords="offset points", xytext=(0, 9), ha="center", fontsize=9.5)
    for xi, v in zip(x, private):
        ax.annotate(f"{v:.0f}%", (xi, v), textcoords="offset points", xytext=(0, -16), ha="center", fontsize=9.5)
    ax.annotate("time phrases\n(fixed after)", (2, private[2]), textcoords="offset points", xytext=(-70, 22),
                fontsize=8.5, color=MUTED, ha="left", arrowprops={"arrowstyle": "-", "color": MUTED, "lw": 0.8})
    ax.set_xticks(x, rounds)
    ax.set_xlim(-0.35, 2.35)
    ax.set_ylim(-8, 105)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.legend(loc="center left", bbox_to_anchor=(0, 0.6), frameon=False, fontsize=9)
    ax.set_title("Development patients, three tuning rounds", fontsize=10.5, loc="left", color=TEXT)
    fig.savefig(HERE / "dev_rounds.svg", bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


if __name__ == "__main__":
    sharing_heldout()
    dev_rounds()
    print("wrote", HERE / "sharing_heldout.svg", "and", HERE / "dev_rounds.svg")
