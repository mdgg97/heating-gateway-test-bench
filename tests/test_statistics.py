"""Statistische Absicherung (Six Sigma): Modelle, Konfidenzintervalle, Signifikanz."""

import math

import pytest

from hgtb.bus import NoisyBus
from hgtb.gateway import Gateway
from hgtb.heat_meter import HeatMeterSim
from hgtb.rl import HeatingEnv, QLearningAgent, baseline_policy
from hgtb.stats import cpk, dpmo, paired_t, sigma_level, t_critical_975, wilson_interval

# -- Werkzeuge gegen Lehrbuchwerte ------------------------------------------ #


def test_cpk_reference_values():
    data = [9.0, 10.0, 11.0]  # Mittel 10, s = 1
    assert cpk(data, lsl=7, usl=13) == pytest.approx(1.0)
    assert cpk(data, lsl=7, usl=16) == pytest.approx(1.0)  # schlechtere Seite zählt
    assert cpk(data, usl=16) == pytest.approx(2.0)
    with pytest.raises(ValueError):
        cpk(data)


@pytest.mark.parametrize("dpmo_value, sigma", [(3.4, 6.0), (233.0, 5.0), (6210.0, 4.0), (66807.0, 3.0)])
def test_sigma_level_table(dpmo_value, sigma):
    assert sigma_level(dpmo_value) == pytest.approx(sigma, abs=0.01)


def test_wilson_interval_and_t_table():
    lo, hi = wilson_interval(0, 100)
    assert lo == 0.0 and 0.0 < hi < 0.07
    lo, hi = wilson_interval(50, 100, confidence=0.95)
    assert lo == pytest.approx(0.404, abs=0.002) and hi == pytest.approx(0.596, abs=0.002)
    assert t_critical_975(29) == pytest.approx(2.045)
    assert t_critical_975(35) == pytest.approx(2.042)  # konservativ: df 30
    assert t_critical_975(500) == pytest.approx(1.96)
    assert paired_t([2, 3, 4], [1, 2, 3]) == math.inf


# -- Verfügbarkeit der Zählerauslesung bei Bitfehlern ----------------------- #


@pytest.mark.parametrize("error_rate, loss_rate", [(0.1, 0.0), (0.3, 0.0), (0.2, 0.1), (0.5, 0.2)])
def test_poll_availability_matches_binomial_model(error_rate, loss_rate):
    """Modell: Abfrage scheitert, wenn alle 1 + r Versuche gestört sind: p = q^(r+1)."""
    n = 2000
    meter = HeatMeterSim(address=1, serial=1)
    bus = NoisyBus([meter], frame_error_rate=error_rate, loss_rate=loss_rate, seed=42)
    gw = Gateway(bus)
    failures = sum(gw.poll(1).reading is None for _ in range(n))
    q = 1 - (1 - loss_rate) * (1 - error_rate)
    model = q ** (gw.retries + 1)
    lo, hi = wilson_interval(failures, n, confidence=0.99)
    assert lo <= model <= hi, f"beobachtet {failures / n:.4f}, Modell {model:.4f}"


def test_poll_process_sigma_level_at_field_error_rate():
    """Feldannahme 1 % gestörte Rahmen: Ausfall-DPMO <= 10 (≈ 5,8 σ) mit 2 Wiederholungen."""
    n = 20000
    gw = Gateway(NoisyBus([HeatMeterSim(address=1, serial=1)], frame_error_rate=0.01, seed=7))
    failures = sum(gw.poll(1).reading is None for _ in range(n))
    _, hi = wilson_interval(failures, n, confidence=0.95)
    assert hi * 1e6 <= 200  # obere 95-%-Grenze (Stichprobe begrenzt die Auflösung)
    if failures:
        assert sigma_level(dpmo(failures, n)) >= 5.0


# -- RL: ist die Verbesserung signifikant? ----------------------------------- #


@pytest.fixture(scope="module")
def trained():
    env = HeatingEnv()
    agent = QLearningAgent(seed=0)
    agent.train(env, episodes=2000)
    return env, agent


def _episode(env, policy, seed):
    state, _ = env.reset(seed=seed)
    reward = discomfort = energy = 0.0
    done = False
    while not done:
        state, r, terminated, truncated, info = env.step(policy(state))
        done = terminated or truncated
        reward += r
        discomfort += info["discomfort_kh"]
        energy += info["energy_kwh"]
    return reward, discomfort, energy


def test_rl_improvement_is_statistically_significant(trained):
    env, agent = trained
    seeds = range(5000, 5030)  # 30 unabhängige, ungesehene Episoden
    rl = [_episode(env, agent.greedy, s) for s in seeds]
    base = [_episode(env, baseline_policy, s) for s in seeds]
    t_reward = paired_t([r[0] for r in rl], [b[0] for b in base])
    t_comfort = paired_t([b[1] for b in base], [r[1] for r in rl])
    crit = t_critical_975(len(seeds) - 1)
    assert t_reward > crit, f"t = {t_reward:.2f}"
    assert t_comfort > crit, f"t = {t_comfort:.2f}"


def test_rl_energy_not_significantly_worse(trained):
    env, agent = trained
    seeds = range(6000, 6030)
    rl = [_episode(env, agent.greedy, s)[2] for s in seeds]
    base = [_episode(env, baseline_policy, s)[2] for s in seeds]
    # H0: RL verbraucht mehr Energie -> darf nicht signifikant bestätigt werden
    assert paired_t(rl, base) < t_critical_975(len(seeds) - 1)


@pytest.mark.parametrize("seed", range(5))
def test_rl_training_is_reproducible(seed):
    env = HeatingEnv()
    a, b = QLearningAgent(seed=seed), QLearningAgent(seed=seed)
    assert a.train(env, 30, seed_offset=seed) == b.train(env, 30, seed_offset=seed)
    assert a.policy_table() == b.policy_table()
