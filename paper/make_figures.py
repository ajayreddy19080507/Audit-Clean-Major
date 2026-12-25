"""Generates the three figures used in the paper from results/*.json."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Liberation Serif", "DejaVu Serif"],
                     "font.size": 8, "axes.linewidth": 0.6})
OUT = Path(__file__).parent / "figures"
R = json.load(open(Path(__file__).parent.parent / "results" / "synthetic_results.json", encoding="utf-8"))
SENS = json.load(open(Path(__file__).parent.parent / "results" / "sensitivity_results.json", encoding="utf-8"))["p_bad_0.5"]


def fig1():
    items = ["Messy CSV / Excel file", "Profiler: column summary +\nk sample rows (table never sent)",
             "LLM planner: JSON plan of\nsmall transform() functions",
             "Validation: schema, AST allowlist,\ncontract tests", "Sandboxed dry run\n(cell-level patch)",
             "Guardrails G1-G8:\nSafe / Check / Risky", "User preview: approve or skip",
             "Snapshot chain + hash-chained\nledger (exact rollback)", "Cleaned file, report, recipe"]
    fig, ax = plt.subplots(figsize=(3.4, 4.3))
    ax.set_xlim(0, 10); ax.set_ylim(0, 14.4); ax.axis("off")
    h, gap, y = 1.2, 0.45, 14.2
    for i, t in enumerate(items):
        y0 = y - h
        shade = "#e8e8e8" if i in (0, 8) else ("#d0d0d0" if i in (3, 4, 5) else "#f7f7f7")
        ax.add_patch(FancyBboxPatch((1.2, y0), 7.6, h, boxstyle="round,pad=0.02,rounding_size=0.18",
                                    fc=shade, ec="black", lw=0.7))
        ax.text(5, y0 + h / 2, t, ha="center", va="center", fontsize=7.4, linespacing=1.05)
        if i < len(items) - 1:
            ax.annotate("", xy=(5, y0 - gap + 0.03), xytext=(5, y0), arrowprops=dict(arrowstyle="-|>", lw=0.7, color="black"))
        y = y0 - gap
    fig.savefig(OUT / "fig1_architecture.png", dpi=300, bbox_inches="tight", pad_inches=0.03)


def fig2():
    names = {"find_replace": ("Find & Replace", "X"), "auto": ("Auto-apply", "s"), "guard": ("Guard-reject", "v"),
             "guard+review": ("Guard + review", "o"), "oracle": ("Oracle", "^")}
    fig, ax = plt.subplots(figsize=(3.4, 2.75))
    for key, (lab, mk) in names.items():
        for pb, fill in (("p_bad_0.2", False), ("p_bad_0.5", True)):
            m = R[pb]["policies"][key]
            x, y = 100 * m["damage_rate"]["mean"], m["f1"]["mean"]
            xe = [[x - 100 * m["damage_rate"]["ci"][0]], [100 * m["damage_rate"]["ci"][1] - x]]
            ye = [[y - m["f1"]["ci"][0]], [m["f1"]["ci"][1] - y]]
            ax.errorbar(x, y, xerr=xe, yerr=ye, fmt=mk, ms=5.5, mfc="black" if fill else "white", mec="black",
                        ecolor="gray", elinewidth=0.6, capsize=1.5, label=lab if not fill else None)
    ax.errorbar([], [], fmt="o", mfc="white", mec="black", label="20% harmful (hollow)")
    ax.errorbar([], [], fmt="o", mfc="black", mec="black", label="50% harmful (filled)")
    ax.set_xlabel("Damage rate (%)  [lower is better]"); ax.set_ylabel("Repair F1  [higher is better]")
    ax.set_ylim(-0.03, 1.38); ax.set_xlim(-0.8, 18.5); ax.set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1.0]); ax.grid(alpha=0.3, lw=0.4)
    ax.legend(fontsize=6.1, loc="upper right", ncol=2, frameon=True, borderpad=0.4, labelspacing=0.3, columnspacing=0.8, handletextpad=0.3)
    fig.savefig(OUT / "fig2_damage_vs_f1.png", dpi=300, bbox_inches="tight", pad_inches=0.03)


def fig3():
    cats = [("mass", "Mass\nchange"), ("invent", "Invented\nvalues"), ("overreach", "Over-\nreach"), ("semantic", "Subtle\nsemantic")]
    fig, ax = plt.subplots(figsize=(3.4, 2.1))
    w = 0.36
    for k, (pb, hatch, lab) in enumerate((("p_bad_0.2", "///", "20% harmful steps"), ("p_bad_0.5", "", "50% harmful steps"))):
        vals, ns = [], []
        for c, _ in cats:
            v = R[pb]["by_category"][c]
            vals.append(100 * v["harmful_flagged"] / v["harmful"]); ns.append(v["harmful"])
        xs = [i + (k - 0.5) * w for i in range(len(cats))]
        bars = ax.bar(xs, vals, w, fc="#bdbdbd" if k == 0 else "#555555", ec="black", lw=0.6, hatch=hatch, label=lab)
        for x, v, n in zip(xs, vals, ns):
            ax.text(x, v + 1.5, f"{v:.0f}%", ha="center", fontsize=6.3)
    ax.set_xticks(range(len(cats))); ax.set_xticklabels([c[1] for c in cats], fontsize=7)
    ax.set_ylabel("Harmful steps flagged (%)"); ax.set_ylim(0, 118); ax.legend(fontsize=6.5, loc="lower left", frameon=True)
    fig.savefig(OUT / "fig3_recall_by_category.png", dpi=300, bbox_inches="tight", pad_inches=0.03)


def fig4():
    ths = sorted(SENS["threshold"], key=float)
    x = [float(t) for t in ths]
    rec = [100 * SENS["threshold"][t]["recall"]["value"] for t in ths]
    ff = [100 * SENS["threshold"][t]["false_flag_rate"]["value"] for t in ths]
    dm = [100 * SENS["threshold"][t]["damage_rate"]["mean"] for t in ths]
    fig, ax = plt.subplots(figsize=(3.4, 2.35))
    ax.plot(x, rec, "o-", color="black", ms=4, lw=1, label="Harmful steps flagged (recall)")
    ax.plot(x, ff, "s--", color="dimgray", ms=4, lw=1, label="Correct steps flagged")
    ax.set_xlabel("G2 blast-radius limit (share of a column)"); ax.set_ylabel("Percent"); ax.set_ylim(0, 150); ax.set_yticks([0, 25, 50, 75, 100])
    ax.axvline(0.3, color="gray", lw=0.6, ls=":")
    ax.text(0.31, 3, "default", fontsize=6.5, color="gray")
    ax2 = ax.twinx()
    ax2.plot(x, dm, "^:", color="black", ms=4, lw=1, mfc="white", label="Damage rate (right axis)")
    ax2.set_ylabel("Damage rate (%)"); ax2.set_ylim(0, 8)
    h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=6.2, loc="upper center", frameon=True, labelspacing=0.25, borderpad=0.3)
    ax.grid(alpha=0.3, lw=0.4)
    fig.savefig(OUT / "fig4_threshold.png", dpi=300, bbox_inches="tight", pad_inches=0.03)


def fig5():
    accs = sorted(SENS["noise"], key=float)
    x = [float(a) for a in accs]
    fig, axs = plt.subplots(2, 1, figsize=(3.4, 3.0), sharex=True)
    for ax, key, scale, lab, auto in ((axs[0], "damage_rate", 100, "Damage rate (%)", 100 * SENS["auto"]["damage_rate"]["mean"]),
                                      (axs[1], "f1", 1, "Repair F1", SENS["auto"]["f1"]["mean"])):
        m = [scale * SENS["noise"][a][key]["mean"] for a in accs]
        lo = [scale * SENS["noise"][a][key]["ci"][0] for a in accs]
        hi = [scale * SENS["noise"][a][key]["ci"][1] for a in accs]
        ax.fill_between(x, lo, hi, color="lightgray")
        ax.plot(x, m, "o-", color="black", ms=3.5, lw=1, label="Guard + review")
        ax.axhline(auto, color="black", ls="--", lw=0.8, label="Auto-apply")
        ax.set_ylabel(lab); ax.grid(alpha=0.3, lw=0.4)
    axs[0].set_ylim(0, 17); axs[1].set_ylim(0.3, 0.7)
    axs[0].legend(fontsize=6.5, loc="center right", frameon=True)
    axs[1].set_xlabel("Reviewer accuracy on flagged steps")
    fig.tight_layout(pad=0.4)
    fig.savefig(OUT / "fig5_reviewer_accuracy.png", dpi=300, bbox_inches="tight", pad_inches=0.03)


fig1(); fig2(); fig3(); fig4(); fig5()
print("figures written")
