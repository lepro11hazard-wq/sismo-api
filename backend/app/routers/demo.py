"""Demo controls: Story mode (play / step), simulator scenarios, reset. All data is SIMULATED."""

from fastapi import APIRouter, HTTPException

from ..demo_runner import runner
from simulator.scenarios import SCENARIOS

router = APIRouter(prefix="/api/demo", tags=["demo"])


@router.get("/state")
async def state() -> dict:
    return {**runner.state(), "scenarios": sorted(SCENARIOS)}


@router.post("/reset")
async def reset() -> dict:
    """Stop any demo, clear every table and reseed the reference stations."""
    await runner.reset()
    return {"reset": True}


@router.post("/play")
async def play() -> dict:
    """Story mode: reset, then play buea_tremor as 6 steps with ~8 s pauses."""
    await runner.play()
    return runner.state()


@router.post("/step")
async def step() -> dict:
    """Advance Story mode now (starts it in manual mode if it is not running)."""
    await runner.step_forward()
    return runner.state()


@router.post("/{scenario}")
async def run_scenario(scenario: str) -> dict:
    """Reset, then play a simulator scenario at speed 1 inside the API."""
    if scenario not in SCENARIOS:
        raise HTTPException(404, f"Unknown scenario. Try: {', '.join(sorted(SCENARIOS))}")
    duration = await runner.scenario(scenario)
    return {"started": scenario, "duration_s": round(duration), **runner.state()}
