import csv
import json
import math
import os
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree


SCRIPT_DIR = Path(__file__).resolve().parent
EXPERIMENTAL_DIR = SCRIPT_DIR.parent
BACKEND_DIR = EXPERIMENTAL_DIR.parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from routing.rail_projects_shapefile import build_shape_rows_from_rail_projects  # noqa: E402

SOURCE_KMZ = EXPERIMENTAL_DIR / "source_files" / "lrt_stations.kmz"
RAIL_PROJECTS_SHP = EXPERIMENTAL_DIR / "source_files" / "cairo_rail_projects.shp"
OUTPUT_DIR = EXPERIMENTAL_DIR / "lrt"
REPORT_DIR = EXPERIMENTAL_DIR / "validation_reports"

AGENCY_ID = "LRT"
SERVICE_ID = "LRT_EST_DAILY"
DWELL_SECONDS = int(os.getenv("IZEE_LRT_DWELL_SECONDS", "45"))
COMMERCIAL_SPEED_KPH = float(os.getenv("IZEE_LRT_COMMERCIAL_SPEED_KPH", "55"))
PEAK_HEADWAY_SECONDS = int(os.getenv("IZEE_LRT_PEAK_HEADWAY_SECS", "600"))
OFFPEAK_HEADWAY_SECONDS = int(os.getenv("IZEE_LRT_OFFPEAK_HEADWAY_SECS", "1200"))
SERVICE_START = os.getenv("IZEE_LRT_SERVICE_START", "05:00:00")
SERVICE_END = os.getenv("IZEE_LRT_SERVICE_END", "23:30:00")

STATIONS = [
    ("LRT_CITY_CENTER", "مركز المدينة", "City Center"),
    ("LRT_10TH_RAMADAN", "العاشر من رمضان", "10th of Ramadan"),
    ("LRT_WEST_10TH", "غرب العاشر", "West 10th"),
    ("LRT_ADLY_MANSOUR", "عدلي منصور", "Adly Mansour"),
    ("LRT_EL_OBOUR", "العبور", "El Obour"),
    ("LRT_FUTURE", "المستقبل", "Future"),
    ("LRT_EL_SHOROUK", "الشروق", "El Shorouk"),
    ("LRT_NEW_HELIOPOLIS", "هليوبوليس", "New Heliopolis"),
    ("LRT_BADR", "بدر", "Badr"),
    ("LRT_EL_ROBAIKEY", "الروبيكي", "El Robaikey"),
    ("LRT_HADAYEK_AL_ASSEMA", "حدائق العاصمة", "Hadayek Al Assema"),
    ("LRT_CAPITAL_AIRPORT", "مطار العاصمة", "Capital Airport"),
    ("LRT_ARTS_CULTURE", "مدينة الفنون والثقافة", "Arts and Culture City"),
    ("LRT_CATHEDRAL_NATIVITY", "كاتدرائية الميلاد", "Cathedral of the Nativity"),
    ("LRT_STRATEGIC_COMMAND", "القيادة الاستراتيجية", "Strategic Command"),
    ("LRT_INDUSTRIAL_PARK", "المنطقة الصناعية", "Industrial Park"),
    ("LRT_NEW_OBOUR", "العبور الجديدة", "New Obour"),
    ("LRT_INTERNATIONAL_SPORTS_CITY", "المدينة الرياضية الدولية", "International Sports City"),
    ("LRT_CENTRAL_CAPITAL", "العاصمة المركزية", "Central Capital"),
]

PATTERNS = [
    {
        "route_id": "LRT_ADLY_10RAMADAN",
        "short_name": "LRT",
        "long_name": "LRT Adly Mansour - 10th of Ramadan / City Center",
        "stops": [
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
        "confidence": "medium",
    },
    {
        "route_id": "LRT_ADLY_CAPITAL",
        "short_name": "LRT",
        "long_name": "LRT Adly Mansour - Central Capital",
        "stops": [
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
        "confidence": "medium",
    },
]


def haversine_meters(lat1, lon1, lat2, lon2):
    radius = 6371000
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def seconds_to_gtfs_time(total_seconds):
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def time_to_seconds(value):
    hours, minutes, seconds = [int(part) for part in str(value).split(":")]
    return hours * 3600 + minutes * 60 + seconds


def parse_kmz_points(kmz_path):
    with zipfile.ZipFile(kmz_path) as kmz:
        kml_name = next(name for name in kmz.namelist() if name.endswith(".kml"))
        kml_text = kmz.read(kml_name).decode("utf-8", errors="replace")

    kml_text = re.sub(r'\s+xsi:schemaLocation="[^"]*"', "", kml_text)
    root = ElementTree.fromstring(kml_text.encode("utf-8"))
    namespace = {"kml": "http://www.opengis.net/kml/2.2"}
    points = {}
    geometry_summary = {"point_placemarks": 0, "line_placemarks": 0, "polygon_placemarks": 0}

    for placemark in root.findall(".//kml:Placemark", namespace):
        name = placemark.findtext("kml:name", default="", namespaces=namespace).strip()
        point = placemark.find(".//kml:Point/kml:coordinates", namespace)
        line = placemark.find(".//kml:LineString/kml:coordinates", namespace)
        polygon = placemark.find(".//kml:Polygon//kml:coordinates", namespace)

        if point is not None and point.text:
            lon, lat, *_ = point.text.strip().split(",")
            points[name] = {"lat": float(lat), "lon": float(lon)}
            geometry_summary["point_placemarks"] += 1
        elif line is not None:
            geometry_summary["line_placemarks"] += 1
        elif polygon is not None:
            geometry_summary["polygon_placemarks"] += 1

    return points, geometry_summary


def write_csv(path, fieldnames, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def build_stops():
    extracted, geometry_summary = parse_kmz_points(SOURCE_KMZ)
    rows = []
    missing = []

    for stop_id, arabic_name, english_name in STATIONS:
        source = extracted.get(arabic_name)
        if source is None:
            missing.append(arabic_name)
            continue

        rows.append({
            "stop_id": stop_id,
            "stop_name": arabic_name,
            "stop_lat": round(source["lat"], 7),
            "stop_lon": round(source["lon"], 7),
            "location_type": 0,
            "stop_name_en": english_name,
        })

    if missing:
        raise RuntimeError(f"LRT KMZ is missing expected stations: {missing}")

    return rows, extracted, geometry_summary


def cumulative_distances(stops_by_id, stop_ids):
    distances = [0.0]

    for previous_id, current_id in zip(stop_ids, stop_ids[1:]):
        previous = stops_by_id[previous_id]
        current = stops_by_id[current_id]
        segment = haversine_meters(
            float(previous["stop_lat"]),
            float(previous["stop_lon"]),
            float(current["stop_lat"]),
            float(current["stop_lon"]),
        )
        distances.append(distances[-1] + segment)

    return distances


def build_stop_times(stops_by_id, stop_ids, trip_id):
    distances = cumulative_distances(stops_by_id, stop_ids)
    speed_mps = COMMERCIAL_SPEED_KPH * 1000 / 3600
    rows = []

    for index, stop_id in enumerate(stop_ids):
        running_offset = round(distances[index] / speed_mps)
        dwell_offset = DWELL_SECONDS * index
        arrival = running_offset + dwell_offset
        departure = arrival if index == len(stop_ids) - 1 else arrival + DWELL_SECONDS
        rows.append({
            "trip_id": trip_id,
            "arrival_time": seconds_to_gtfs_time(arrival),
            "departure_time": seconds_to_gtfs_time(departure),
            "stop_id": stop_id,
            "stop_sequence": index + 1,
            "shape_dist_traveled": round(distances[index] / 1000, 3),
        })

    return rows


def build_shapes(stops_by_id, stop_ids, shape_id):
    distances = cumulative_distances(stops_by_id, stop_ids)
    return [
        {
            "shape_id": shape_id,
            "shape_pt_lat": stops_by_id[stop_id]["stop_lat"],
            "shape_pt_lon": stops_by_id[stop_id]["stop_lon"],
            "shape_pt_sequence": index + 1,
            "shape_dist_traveled": round(distances[index] / 1000, 3),
        }
        for index, stop_id in enumerate(stop_ids)
    ]


def frequency_windows():
    return [
        (SERVICE_START, "07:00:00", OFFPEAK_HEADWAY_SECONDS),
        ("07:00:00", "10:00:00", PEAK_HEADWAY_SECONDS),
        ("10:00:00", "16:00:00", OFFPEAK_HEADWAY_SECONDS),
        ("16:00:00", "19:00:00", PEAK_HEADWAY_SECONDS),
        ("19:00:00", SERVICE_END, OFFPEAK_HEADWAY_SECONDS),
    ]


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stops, extracted, geometry_summary = build_stops()
    stops_by_id = {stop["stop_id"]: stop for stop in stops}

    agency_rows = [{
        "agency_id": AGENCY_ID,
        "agency_name": "Capital Train / LRT",
        "agency_url": "https://www.mobilitycairo.com/",
        "agency_timezone": "Africa/Cairo",
        "agency_lang": "ar",
    }]
    route_rows = []
    trip_rows = []
    stop_time_rows = []
    shape_rows = []

    for pattern in PATTERNS:
        route_rows.append({
            "route_id": pattern["route_id"],
            "agency_id": AGENCY_ID,
            "route_short_name": pattern["short_name"],
            "route_long_name": pattern["long_name"],
            "route_type": 0,
            "route_color": "0891B2",
            "route_text_color": "FFFFFF",
        })

        for direction_id, ordered_stop_ids in enumerate(
            [pattern["stops"], list(reversed(pattern["stops"]))]
        ):
            trip_id = f"{pattern['route_id']}_{direction_id}"
            shape_id = trip_id
            headsign = stops_by_id[ordered_stop_ids[-1]]["stop_name_en"]
            trip_rows.append({
                "route_id": pattern["route_id"],
                "service_id": SERVICE_ID,
                "trip_id": trip_id,
                "trip_headsign": headsign,
                "direction_id": direction_id,
                "shape_id": shape_id,
            })
            stop_time_rows.extend(build_stop_times(stops_by_id, ordered_stop_ids, trip_id))
            shape_rows.extend(build_shapes(stops_by_id, ordered_stop_ids, shape_id))

    shape_geometry_report = {
        "used": False,
        "reason": "not_attempted",
    }

    try:
        shapefile_shape_rows, shape_geometry_report = build_shape_rows_from_rail_projects(
            RAIL_PROJECTS_SHP,
            stops_by_id,
        )

        if shapefile_shape_rows:
            shape_rows = shapefile_shape_rows
    except Exception as exc:
        shape_geometry_report = {
            "used": False,
            "source": str(RAIL_PROJECTS_SHP),
            "reason": "loader_exception",
            "error": str(exc),
        }

    frequencies_rows = [
        {
            "trip_id": trip["trip_id"],
            "start_time": start_time,
            "end_time": end_time,
            "headway_secs": headway_secs,
            "exact_times": 0,
        }
        for trip in trip_rows
        for start_time, end_time, headway_secs in frequency_windows()
        if time_to_seconds(start_time) < time_to_seconds(end_time)
    ]

    calendar_rows = [{
        "service_id": SERVICE_ID,
        "monday": 1,
        "tuesday": 1,
        "wednesday": 1,
        "thursday": 1,
        "friday": 1,
        "saturday": 1,
        "sunday": 1,
        "start_date": 20250601,
        "end_date": 20261231,
    }]

    write_csv(OUTPUT_DIR / "agency.txt", ["agency_id", "agency_name", "agency_url", "agency_timezone", "agency_lang"], agency_rows)
    write_csv(OUTPUT_DIR / "stops.txt", ["stop_id", "stop_name", "stop_lat", "stop_lon", "location_type"], [
        {key: stop[key] for key in ["stop_id", "stop_name", "stop_lat", "stop_lon", "location_type"]}
        for stop in stops
    ])
    write_csv(OUTPUT_DIR / "routes.txt", ["route_id", "agency_id", "route_short_name", "route_long_name", "route_type", "route_color", "route_text_color"], route_rows)
    write_csv(OUTPUT_DIR / "trips.txt", ["route_id", "service_id", "trip_id", "trip_headsign", "direction_id", "shape_id"], trip_rows)
    write_csv(OUTPUT_DIR / "stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence", "shape_dist_traveled"], stop_time_rows)
    write_csv(OUTPUT_DIR / "calendar.txt", ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "start_date", "end_date"], calendar_rows)
    write_csv(OUTPUT_DIR / "frequencies.txt", ["trip_id", "start_time", "end_time", "headway_secs", "exact_times"], frequencies_rows)
    write_csv(OUTPUT_DIR / "shapes.txt", ["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence", "shape_dist_traveled"], shape_rows)
    write_csv(OUTPUT_DIR / "transfers.txt", ["from_stop_id", "to_stop_id", "transfer_type", "min_transfer_time"], [])
    write_csv(OUTPUT_DIR / "feed_info.txt", ["feed_publisher_name", "feed_publisher_url", "feed_lang", "feed_start_date", "feed_end_date", "feed_version"], [{
        "feed_publisher_name": "IZEE Experimental GTFS",
        "feed_publisher_url": "https://izee.local",
        "feed_lang": "ar",
        "feed_start_date": 20250601,
        "feed_end_date": 20261231,
        "feed_version": "lrt_experimental_v1",
    }])
    write_csv(OUTPUT_DIR / "experimental_metadata.csv", ["key", "value"], [
        {"key": "source_kmz", "value": str(SOURCE_KMZ)},
        {"key": "source_rail_projects_shp", "value": str(RAIL_PROJECTS_SHP)},
        {"key": "station_point_count", "value": len(extracted)},
        {"key": "route_patterns", "value": ", ".join(pattern["route_id"] for pattern in PATTERNS)},
        {"key": "shape_geometry_source", "value": "cairo_rail_projects.shp" if shape_geometry_report.get("used") else "station_straight_lines"},
        {"key": "headways_seconds", "value": f"{PEAK_HEADWAY_SECONDS} peak, {OFFPEAK_HEADWAY_SECONDS} off-peak"},
        {"key": "commercial_speed_kph_estimated", "value": COMMERCIAL_SPEED_KPH},
        {"key": "status", "value": "experimental_not_official_gtfs"},
    ])

    manifest = {
        "feed": "lrt",
        "agency_id": AGENCY_ID,
        "route_type": 0,
        "stop_count": len(stops),
        "point_placemarks": geometry_summary["point_placemarks"],
        "line_placemarks": geometry_summary["line_placemarks"],
        "polygon_placemarks": geometry_summary["polygon_placemarks"],
        "shape_geometry_source": "cairo_rail_projects.shp" if shape_geometry_report.get("used") else "station_straight_lines",
        "routes": [
            {
                "route_id": pattern["route_id"],
                "stop_ids": pattern["stops"],
                "confidence": pattern["confidence"],
            }
            for pattern in PATTERNS
        ],
        "station_names": [stop["stop_name"] for stop in stops],
        "notes": [
            "Station coordinates are point placemarks from the local KMZ.",
            "Service is frequency-based and experimental.",
            "Branch route pattern confidence is lower where public operational details are incomplete.",
        ],
    }
    (REPORT_DIR / "lrt_shape_geometry_report.json").write_text(
        json.dumps(shape_geometry_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (OUTPUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        f"Generated LRT GTFS in {OUTPUT_DIR} "
        f"({len(stops)} stops, {len(route_rows)} routes, "
        f"{len(trip_rows)} template trips, {len(frequencies_rows)} frequency rows)"
    )


if __name__ == "__main__":
    main()
