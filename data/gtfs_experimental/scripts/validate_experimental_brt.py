import json
import sys
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
EXPERIMENTAL_DIR = SCRIPT_DIR.parent
BACKEND_DIR = EXPERIMENTAL_DIR.parent.parent
BRT_DIR = EXPERIMENTAL_DIR / "brt"
REPORT_DIR = EXPERIMENTAL_DIR / "validation_reports"

sys.path.insert(0, str(BACKEND_DIR))

from routing.gtfs_loader import load_gtfs  # noqa: E402
from routing.gtfs_validator import validate_gtfs  # noqa: E402
from routing.mode_mapper import build_route_modes  # noqa: E402


def parse_seconds(value):
    hours, minutes, seconds = [int(part) for part in str(value).split(":")]
    return hours * 3600 + minutes * 60 + seconds


def validate_frequency_rows(frequencies):
    errors = []

    if len(frequencies) != 10:
        errors.append(f"Expected 10 frequency rows, found {len(frequencies)}")

    if not frequencies["headway_secs"].isin([90, 180]).all():
        errors.append("BRT headways should be 90 or 180 seconds in the experimental feed")

    return errors


def validate_stop_time_order(stop_times):
    errors = []

    for trip_id, group in stop_times.groupby("trip_id"):
        ordered = group.sort_values("stop_sequence")
        arrivals = [parse_seconds(value) for value in ordered["arrival_time"]]

        if arrivals != sorted(arrivals):
            errors.append(f"{trip_id} arrival times are not non-decreasing")

    return errors


def main():
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stops, stop_times, trips, routes, calendar, frequencies, shapes = load_gtfs(BRT_DIR)
    report = validate_gtfs(
        stops=stops,
        routes=routes,
        trips=trips,
        stop_times=stop_times,
        calendar=calendar,
    )

    custom_errors = []
    custom_warnings = []

    if len(stops) != 14:
        custom_errors.append(f"Expected 14 BRT stations, found {len(stops)}")

    if len(routes) != 1:
        custom_errors.append(f"Expected 1 BRT route, found {len(routes)}")

    if len(trips) != 2:
        custom_errors.append(f"Expected 2 BRT template trips, found {len(trips)}")

    route_modes = build_route_modes(routes)
    if route_modes.get("BRT_PHASE1") != "brt":
        custom_errors.append(
            f"BRT_PHASE1 inferred as {route_modes.get('BRT_PHASE1')}, expected brt"
        )

    custom_errors.extend(validate_frequency_rows(frequencies))
    custom_errors.extend(validate_stop_time_order(stop_times))

    if "shape_id" not in trips.columns:
        custom_errors.append("trips.txt is missing shape_id")

    if len(shapes) < 28:
        custom_warnings.append("shapes.txt has fewer than two full station traces")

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

    report_path = REPORT_DIR / "brt_validation_report.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(json.dumps(report, ensure_ascii=False, indent=2))

    if not report["valid"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
