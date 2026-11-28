import pytest

from hgtb.rl import ACTIONS_K, BuildingModel, HeatingEnv, QLearningAgent, baseline_policy, evaluate
from hgtb.rl.agent import STATE_SHAPE


def test_building_model_physics():
    cold = BuildingModel(room_temp_c=20.0)
    for _ in range(14 * 24):  # 14 Tage ohne Heizung
        assert cold.step(0.0, outdoor_temp_c=0.0, dt_s=3600) == 0.0
    assert cold.room_temp_c == pytest.approx(0.0, abs=0.1)  # nähert sich Außentemperatur
    warm = BuildingModel(room_temp_c=20.0)
    for _ in range(14 * 24):
        warm.step(46.0, outdoor_temp_c=0.0, dt_s=3600)
    # Gleichgewicht: K·(46 - T) = UA·(T - 0) mit K = UA -> T = 23 °C
    assert warm.room_temp_c == pytest.approx(23.0, abs=0.1)


def test_env_api_is_deterministic_and_truncates():
    env = HeatingEnv()
    first = [env.reset(seed=7)[0]] + [env.step(3)[0] for _ in range(5)]
    second = [env.reset(seed=7)[0]] + [env.step(3)[0] for _ in range(5)]
    assert first == second
    env.reset(seed=1)
    steps, truncated = 0, False
    while not truncated:
        obs, reward, terminated, truncated, info = env.step(0)
        steps += 1
        assert not terminated and reward <= 0
        assert all(0 <= x < n for x, n in zip(obs, STATE_SHAPE, strict=True))
    assert steps == env.max_steps == 72
    with pytest.raises(ValueError):
        env.step(len(ACTIONS_K))


def test_reward_trades_energy_against_comfort():
    env = HeatingEnv()
    colder = evaluate(env, lambda s: 0, range(5))   # -8 K: spart Wärme, friert
    curve = evaluate(env, baseline_policy, range(5))
    hotter = evaluate(env, lambda s: len(ACTIONS_K) - 1, range(5))  # +8 K
    assert colder.energy_kwh < curve.energy_kwh < hotter.energy_kwh
    assert colder.discomfort_kh > curve.discomfort_kh >= hotter.discomfort_kh


def test_q_learning_beats_heating_curve_and_exports(tmp_path):
    env = HeatingEnv()
    agent = QLearningAgent(seed=0)
    agent.train(env, episodes=2000)
    unseen = range(1000, 1030)
    learned = evaluate(env, agent.greedy, unseen)
    base = evaluate(env, baseline_policy, unseen)
    assert learned.reward > base.reward
    assert learned.discomfort_kh < base.discomfort_kh
    assert learned.energy_kwh <= base.energy_kwh * 1.02

    agent.to_json(tmp_path / "q.json")
    restored = QLearningAgent.from_json(tmp_path / "q.json")
    assert restored.policy_table() == agent.policy_table()
    header = agent.to_c_header()
    assert f"RL_POLICY[{STATE_SHAPE[0] * STATE_SHAPE[1] * STATE_SHAPE[2]}]" in header
