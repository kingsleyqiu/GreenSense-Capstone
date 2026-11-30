"""Interactive PowerShell entry point for GreenSense."""
from math import isfinite

from advisor import run_advisory


def choice(prompt, options):
    while True:
        value = input(f"{prompt} ({'/'.join(options)}): ").strip().upper()
        if value in options:
            return value
        print("Choose one of the displayed options.")


def weight_or_area(prompt, *, positive=False, optional=False):
    while True:
        value = input(prompt + ": ").strip()
        if optional and not value:
            return None
        try:
            number = float(value)
        except ValueError:
            number = float("nan")
        if isfinite(number) and (number > 0 if positive else number >= 0):
            return number
        print("Enter a positive number." if positive else "Enter zero or a positive number.")


def main():
    print("GreenSense | Plan the next tomato pick")
    try:
        area = weight_or_area("Harvested area of this compartment (m2)", positive=True)
        print("Enter the total Class A tomato weight for each pick in this same area (kg).")
        picks = [weight_or_area(f"{label} pick (kg)")
                 for label in ("Oldest", "Middle", "Most recent")]
        orders = weight_or_area(
            "Confirmed orders to fill from this next pick (kg; Enter if unknown)", optional=True)
        print("Storage comparison: select a condition from the public experiment.")
        treatment = choice("Study treatment", [f"T{i}" for i in range(1, 7)])
        days = int(choice("Storage age in days", ["1", "4", "8", "12"]))
        print("Loading Ontario market data and running the three predictors...", flush=True)
        result = run_advisory(storage_days=days, treatment=treatment, area_m2=area,
                              picks_kg=picks, committed_kg=orders)
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("Input cancelled.")
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(f"Could not complete the advisory: {exc}")

    market = result["market"]
    print(f"\nOntario market outlook for {market['year']} (tonnes/year)")
    for key, label in [("estimated_consumption_kg", "Estimated fresh consumption"),
                       ("exports_kg", "International exports"), ("marketed_kg", "Marketed production")]:
        score = market["targets"][key]
        print(f"  {label}: {score['tonnes']:,} t ({score['method']})")
    harvest = result["harvest"]
    print(f"Next Class A pick (your compartment, {harvest['area_m2']:g} m2): {harvest['predicted_kg']:.2f} kg")
    print(f"Study firmness ({treatment}, day {days}): {result['storage']['predicted_firmness']:.2f} kgf/cm2")
    print("Confirmed orders for this pick: " + ("unknown" if orders is None else f"{orders:.2f} kg"))
    print(f"\nGrower brief: {result['brief']['summary']}\nSuggested action: {result['brief']['advice']}")


if __name__ == "__main__":
    main()
