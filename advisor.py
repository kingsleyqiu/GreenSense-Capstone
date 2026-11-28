"""Local language-model synthesis, constrained to evidence-supported grower advice."""
from contextlib import contextmanager
import json
from math import isfinite
import socket
import subprocess
import time
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler, Request

from setup_advisor import ROOT, MODEL
from models import forecast_pick, harvest_signal, market_signal, storage_signal


@contextmanager
def local_server():
    binary = next((ROOT / "runtime").rglob("llama-server.exe"), None)
    if binary is None or not (ROOT / MODEL).is_file():
        raise RuntimeError("Install the local adviser first: python setup_advisor.py")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    client = build_opener(ProxyHandler({}))
    with (ROOT / "server.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen([str(binary), "-m", str(ROOT / MODEL), "--host", "127.0.0.1",
                                    "--port", str(port), "-c", "2048", "-t", "4", "-np", "1"],
                                   stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"Local adviser exited. See {ROOT / 'server.log'}")
                try:
                    with client.open(base + "/health", timeout=1) as response:
                        if json.load(response).get("status") == "ok":
                            break
                except URLError:
                    time.sleep(.25)
            else:
                raise RuntimeError("The local adviser did not become ready within 90 seconds.")
            yield client, base
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def run_advisory(*, storage_days, treatment, area_m2=None, picks_kg=None, committed_kg=None):
    """Call all three predictors, then ask Qwen for the grower brief."""
    if (area_m2 is None) != (picks_kg is None):
        raise ValueError("Provide the area and all three pick weights together.")
    if committed_kg is not None:
        if picks_kg is None or not isfinite(committed_kg) or committed_kg < 0:
            raise ValueError("Next-pick commitments require grower inputs and a nonnegative finite weight.")
    storage = storage_signal(storage_days, treatment)
    harvest = harvest_signal() if area_m2 is None else forecast_pick(area_m2, picks_kg)
    market = market_signal()
    brief = advise(harvest, storage, market, committed_kg=committed_kg)
    return {"market": market, "harvest": harvest, "storage": storage, "brief": brief}


def advise(harvest, storage, market, *, committed_kg=None):
    targets = market["targets"]
    market_text = (f"Ontario's {market['year']} estimated fresh consumption forecast is "
                   f"{targets['estimated_consumption_kg']['tonnes']:,} tonnes and the international "
                   f"export forecast is {targets['exports_kg']['tonnes']:,} tonnes.")
    source = "public compartment replay" if "event" in harvest else "compartment you entered"
    harvest_text = f"The next pick for the {source} is estimated at {harvest['predicted_kg']:.2f} kg."
    quality = (f"The {storage['treatment']} experimental batch at day {storage['storage_age_days']} "
               f"has predicted firmness {storage['predicted_firmness']:.2f} kgf/cm2.")
    summaries = [f"{market_text} {harvest_text} {quality}", f"{harvest_text} {quality} {market_text}"]
    actions = [
        "For planting, compare the regional outlook with your selling channels and expected marketable yield before choosing an area.",
        "Before allocating fruit, check batch condition, quantities and delivery dates, then identify a use for unallocated stock.",
    ]
    if committed_kg is not None:
        delta = round(harvest["predicted_kg"] - committed_kg, 2)
        if delta > 0:
            actions = [f"About {delta:.2f} kg of this pick is above confirmed orders. Check other buyers, processing or on-farm use."]
        elif delta < 0:
            actions = [f"This pick could fall {abs(delta):.2f} kg short of confirmed orders. Check available stock and delivery dates."]
        else:
            actions = ["This pick is forecast to cover confirmed orders. Verify the picked weight before dispatch."]
    schema = {"type": "object", "properties": {
        "summary": {"type": "string", "enum": summaries},
        "advice": {"type": "string", "enum": actions}},
        "required": ["summary", "advice"], "additionalProperties": False}
    prompt = ("Brief a grower using separate public studies. Select a supported summary and action. "
              "Order comparisons apply only to the next pick when supplied. Actual losses are unknown. "
              + json.dumps(schema["properties"]))
    body = {"model": MODEL, "messages": [{"role": "user", "content": prompt}],
            "temperature": 0, "max_tokens": 190,
            "response_format": {"type": "json_schema", "json_schema": {"name": "advice", "schema": schema}}}
    with local_server() as (client, base):
        request = Request(base + "/v1/chat/completions", data=json.dumps(body).encode(),
                          headers={"Content-Type": "application/json"})
        with client.open(request, timeout=120) as response:
            reply = json.loads(json.load(response)["choices"][0]["message"]["content"])
    if reply["summary"] not in summaries or reply["advice"] not in actions:
        raise ValueError("Local adviser returned an unsupported recommendation.")
    return reply
