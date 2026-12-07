"""JSON shapes sent by the REST API and over /ws/live. Simulated rows carry label "SIMULATED"."""

from .models import Event, Report, SeismicPick, SeismoscopeRecord, Station
from .util import load_data


def _label(simulated: bool) -> str | None:
    return "SIMULATED" if simulated else None


def _dump(row) -> dict:
    """Read every column through getattr: rows expired by a commit reload themselves
    (model_dump() would return an empty dict for an expired row)."""
    return {name: getattr(row, name) for name in type(row).model_fields}


def station_json(s: Station) -> dict:
    return {**_dump(s), "label": _label(s.simulated)}


def pick_json(p: SeismicPick) -> dict:
    return {**_dump(p), "label": _label(p.simulated)}


def scope_json(r: SeismoscopeRecord) -> dict:
    names = {s["scope_id"]: s["name"] for s in load_data("seismoscopes.json")["seismoscopes"]}
    return {**_dump(r), "name": names.get(r.scope_id, r.scope_id), "label": _label(r.simulated)}


def report_json(r: Report) -> dict:
    out = _dump(r)
    out["label"] = _label(r.simulated)
    return out


def event_json(e: Event) -> dict:
    return {**_dump(e), "label": _label(e.simulated), "magnitude_label": "approximate"}
