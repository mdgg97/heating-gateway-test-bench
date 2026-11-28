"""CLI: Agent trainieren, mit der Heizkurve vergleichen, Strategie exportieren.

    hgtb-rl-train --episodes 4000 --out build/rl
    -> build/rl/q_table.json, build/rl/rl_policy.h (für die ESP32-Firmware)
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .agent import QLearningAgent, baseline_policy, evaluate
from .env import HeatingEnv


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Q-Learning für den Vorlauf-Sollwert")
    parser.add_argument("--episodes", type=int, default=4000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--eval-episodes", type=int, default=30)
    parser.add_argument("--out", type=Path, default=None, help="Ordner für q_table.json und rl_policy.h")
    args = parser.parse_args(argv)

    env = HeatingEnv()
    agent = QLearningAgent(seed=args.seed)
    agent.train(env, args.episodes, seed_offset=args.seed * 100_000)

    seeds = range(1_000_000, 1_000_000 + args.eval_episodes)  # nie im Training gesehen
    base = evaluate(env, baseline_policy, seeds)
    learned = evaluate(env, agent.greedy, seeds)
    print(f"{'Strategie':<12}{'Belohnung':>11}{'Wärme kWh':>11}{'Komfortdefizit Kh':>19}")
    for name, r in (("Heizkurve", base), ("Q-Learning", learned)):
        print(f"{name:<12}{r.reward:>11.2f}{r.energy_kwh:>11.1f}{r.discomfort_kh:>19.2f}")
    saving = 100 * (1 - learned.energy_kwh / base.energy_kwh)
    print(f"(Mittelwerte je 3-Tage-Episode über {len(seeds)} unbekannte Wetterverläufe)")
    print(
        f"Energieeinsparung: {saving:.1f} %, "
        f"Komfortdefizit {base.discomfort_kh:.2f} -> {learned.discomfort_kh:.2f} Kh"
    )

    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        agent.to_json(args.out / "q_table.json")
        (args.out / "rl_policy.h").write_text(agent.to_c_header(), encoding="utf-8")
        print(f"Exportiert: {args.out / 'q_table.json'}, {args.out / 'rl_policy.h'}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
