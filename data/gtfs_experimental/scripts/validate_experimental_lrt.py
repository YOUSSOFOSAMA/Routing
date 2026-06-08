import json
import sys
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
EXPERIMENTAL_DIR = SCRIPT_DIR.parent
BACKEND_DIR = EXPERIMENTAL_DIR.parent.parent
LRT_DIR = EXPERIMENTAL_DIR / "lrt"
REPORT_DIR = EXPERIMENTAL_DIR / "validation_reports"

sys.path.insert(0, str(BACKEND_DIR))

from routing.gtfs_loader import load_gtfs  # noqa: E402
from routing.gtfs_validator import validate_gtfs  # noqa: E402
from routing.mode_mapper import build_route_modes  # noqa: E402


EXPECTED_ROUTE_IDS = {
    "LRT_ADLY_10RAMADAN",
    "LRT_ADLY_CAPITAL",
}

EXPECTED_ROUTE_STOPS = {
    "LRT_ADLY_10RAMADAN": [
        "LRT_ADLY_MANSOUR",
        "LRT_EL_OBOUR",
        "LRT_FUTURE",
        "LRT_EL_SHOROUK",
        "LRT_NEW_HELIOPOLIS",
        "LRT_BADR",
        "LRT_INDUSTRIAL_PARK",
        "LRT_NEW_OBOUR",
        "LRT_WEST_10TH",
        "LRT_10TH_RAMADAN",
        "LRT_CITY_CENTER",
    ],
    "LRT_ADLY_CAPITAL": [
        "LRT_ADLY_MANSOUR",
        "LRT_EL_OBOUR",
        "LRT_FUTURE",
        "LRT_EL_SHOROUK",
        "LRT_NEW_HELIOPOLIS",
        "LRT_BADR",
        "LRT_EL_ROBAIKEY",
        "LRT_HADAYEK_AL_ASSEMA",
        "LRT_CAPITAL_AIRPORT",
        "LRT_ARTS_CULTURE",
        "LRT_CATHEDRAL_NATIVITY",
        "LRT_STRATEGIC_COMMAND",
        "LRT_INTERNATIONAL_SPORTS_CITY",
        "LRT_CENTRAL_CAPITAL",
    ],
}


def parse_seconds(value):
    hours, minutes, seconds = [int(part) for part in str(value).split(":")]
    return hours * 3600 + minutes * 60 + seconds


def validate_stop_time_order(stop_times):
    errors = []

    for trip_id, group in stop_times.groupby("trip_id"):
        ordered = group.sort_values("stop_sequence")
        arrivals = [parse_seconds(value) for value in ordered["arrival_time"]]

        if arrivals != sorted(arrivals):
            errors.append(f"{trip_id} arrival times are not non-decreasing")

    return errors


def validate_route_patterns(stop_times, trips):
    errors = []

    for route_id, expected_stops in EXPECTED_ROUTE_STOPS.items():
        route_trips = trips[trips["route_id"].astype(str) == route_id]

        if len(route_trips) != 2:
            errors.append(f"{route_id} expected 2 directions, found {len(route_trips)}")
            continue

        for _, trip in route_trips.iterrows():
            trip_id = str(trip["trip_id"])
            direction_id = int(trip["direction_id"])
            ordered = (
                stop_times[stop_times["trip_id"].astype(str) == trip_id]
                .sort_values("stop_sequence")
            )
            stop_ids = ordered["stop_id"].astype(str).tolist()
            expected = expected_stops if direction_id == 0 else list(reversed(expected_stops))

            if stop_ids != expected:
                errors.append(f"{trip_id} has unexpected station order")

            if len(stop_ids) != len(set(stop_ids)):
                errors.append(f"{trip_id} has duplicated stations")

    return errors


def main():
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stops, stop_times, trips, routes, calendar, frequencies, shapes = load_gtfs(LRT_DIR)
    report = validate_gtfs(
        stops=stops,
        routes=routes,
        trips=trips,
        stop_times=stop_times,
        calendar=calendar,
    )

    custom_errors = []
    custom_warnings = []
    route_modes = build_route_modes(routes)

    if len(stops) != 19:
        custom_errors.append(f"Expected 19 LRT stations, found {len(stops)}")

    if set(routes["route_id"].astype(str)) != EXPECTED_ROUTE_IDS:
        custom_errors.append(
            f"Unexpected LRT route IDs: {sorted(routes['route_id'].astype(str))}"
        )

    if len(trips) != 4:
        custom_errors.append(f"Expected 4 LRT template trips, found {len(trips)}")

    if len(frequencies) != 20:
        custom_errors.append(f"Expected 20 LRT frequency rows, found {len(frequencies)}")

    for route_id in EXPECTED_ROUTE_IDS:
        if route_modes.get(route_id) != "lrt":
            custom_errors.append(
                f"{route_id} inferred as {route_modes.get(route_id)}, expected lrt"
            )

    custom_errors.extend(validate_stop_time_order(stop_times))
    custom_errors.extend(validate_route_patterns(stop_times, trips))

    if "shape_id" not in trips.columns:
        custom_errors.append("trips.txt is missing shape_id")

    if len(shapes) < 50:
        custom_warnings.append("shapes.txt has fewer than expected route pattern points")

    report["valid"] = report["valid"] and not custom_errors
    report["custom_errors"] = custom_errors
    report["custom_warnings"] = custom_warnings
    report["mode_summary"] = route_modes
    report["experimental_summary"] = {
        "stops": len(stops),
        "routes": len(routes),
        "template_trips": len(trips),
        "stop_times": len(stop_times),
        "frequencies": len(frequencies),
        "shapes": len(shapes),
    }

    report_path = REPORT_DIR / "lrt_validation_report.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(json.dumps(report, ensure_ascii=False, indent=2))

    if not report["valid"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
