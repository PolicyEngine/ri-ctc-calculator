import hashlib
import json
from pathlib import Path


def test_saved_household_chart():
    charts = Path(__file__).parents[1] / "dynamic_charts"
    chart = charts / "household_impact_chart.html"
    call = chart.read_text(encoding="utf-8").rsplit("Plotly.newPlot(", 1)[1]
    args = call.split(",", 1)[1].lstrip()
    decoder = json.JSONDecoder()
    traces, end = decoder.raw_decode(args)
    layout, _ = decoder.raw_decode(args[end:].lstrip(", "))

    # Pin the original trace independently of the layout and HTML wrapper.
    data = json.dumps(traces, sort_keys=True).encode()
    assert hashlib.sha256(data).hexdigest() == (
        "962b317f865a720c86120986530f4adc4b6e5bddef86ea728d2516193b9fb162"
    )
    axis = layout["yaxis"]
    assert axis["dtick"] == 250
    low, high = axis["range"]
    assert low <= min(traces[0]["y"])
    assert high >= max(traces[0]["y"])
