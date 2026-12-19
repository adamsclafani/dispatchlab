"""Run a scenario under a policy: the entry point used by the CLI and the reports."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dispatchlab.instance import Instance
from dispatchlab.matrix import MatrixProvider
from dispatchlab.models import Solution
from dispatchlab.sim.dispatch import Policy, Reoptimizer, SolverRun
from dispatchlab.sim.engine import Simulator
from dispatchlab.sim.metrics import Metrics, compute_metrics
from dispatchlab.sim.scenario import Scenario


@dataclass(frozen=True)
class SimulationResult:
    log: list[dict[str, Any]]
    executed: Solution
    """The stops actually served, per driver, as a solution of the original problem."""
    metrics: Metrics
    runs: list[SolverRun]

    def write_log(self, path: str | Path) -> None:
        """Write the event log as JSON Lines, one event per line."""
        with Path(path).open("w", encoding="utf-8") as out:
            for event in self.log:
                out.write(json.dumps(event) + "\n")


def simulate(
    scenario: Scenario,
    policy: Policy,
    *,
    seed: int = 0,
    provider: MatrixProvider | None = None,
) -> SimulationResult:
    """Replay ``scenario`` under ``policy``.

    ``seed`` drives both the delays and the solver. With an iteration budget (no
    ``policy.time_limit``) the same scenario, policy and seed always give the same log.
    """
    instance = Instance.build(scenario.problem, provider)
    dispatcher = Reoptimizer(policy, seed=seed)
    sim = Simulator(instance, dispatcher, delays=scenario.delays, seed=seed, tick=policy.period)
    sim.run()
    return SimulationResult(
        log=sim.log,
        executed=sim.executed(),
        metrics=compute_metrics(scenario.problem, sim.log, dispatcher.runs),
        runs=dispatcher.runs,
    )


def read_log(path: str | Path) -> list[dict[str, Any]]:
    """Read an event log written by :meth:`SimulationResult.write_log`."""
    with Path(path).open(encoding="utf-8") as lines:
        return [json.loads(line) for line in lines if line.strip()]
