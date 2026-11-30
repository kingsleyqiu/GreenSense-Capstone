"""Grower advice derived from model outputs and next-pick commitments."""
from math import isfinite

from models import forecast_pick, harvest_signal, market_signal, storage_signal


def run_advisory(*, storage_days, treatment, area_m2=None, picks_kg=None, committed_kg=None):
    """Call all three predictors, then apply the next-pick allocation rules."""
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
    summary = f"{harvest_text} {quality} {market_text}"
    if committed_kg is None:
        advice = "Confirm orders for the next pick before allocating fruit or accepting new commitments."
    else:
        delta = round(harvest["predicted_kg"] - committed_kg, 2)
        if delta > 0:
            advice = (f"About {delta:.2f} kg of this pick is above confirmed orders. "
                      "Check other buyers, processing or on-farm use.")
        elif delta < 0:
            advice = (f"This pick could fall {abs(delta):.2f} kg short of confirmed orders. "
                      "Check available stock and delivery dates.")
        else:
            advice = "This pick is forecast to cover confirmed orders. Verify the picked weight before dispatch."
    return {"summary": summary, "advice": advice}
