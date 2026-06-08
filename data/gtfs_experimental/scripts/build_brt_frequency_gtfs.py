import csv
import json
import math
import zipfile
from pathlib import Path
from xml.etree import ElementTree


SCRIPT_DIR = Path(__file__).resolve().parent
EXPERIMENTAL_DIR = SCRIPT_DIR.parent
SOURCE_KMZ = EXPERIMENTAL_DIR / "source_files" / "brt_stations_phase1.kmz"
OUTPUT_DIR = EXPERIMENTAL_DIR / "brt"

AGENCY_ID = "BRT_EXP"
ROUTE_ID = "BRT_PHASE1"
SERVICE_ID = "BRT_EST_DAILY"
ONE_WAY_SECONDS = 62 * 60
DWELL_SECONDS = 30

STATION_ORDER = [
    {
        "arabic_name": "نزلة قليوب",
        "stop_id": "BRT_NAZLET_QALYUB",
        "english_name": "Nazlet Qalyub",
    },
    {
        "arabic_name": "الشرقاوية",
        "stop_id": "BRT_AL_SHARQAWIYA",
        "english_name": "Al Sharqawiya",
    },
    {
        "arabic_name": "شبرا بنها",
        "stop_id": "BRT_SHOBRA_BANHA",
        "english_name": "Shobra Banha",
    },
    {
        "arabic_name": "بهتيم",
        "stop_id": "BRT_BAHTEEM",
        "english_name": "Bahteem",
    },
    {
        "arabic_name": "مسطرد",
        "stop_id": "BRT_MOSTOROD",
        "english_name": "Mostorod",
    },
    {
        "arabic_name": "الخصوص",
        "stop_id": "BRT_KHOSOUS",
        "english_name": "Khosous",
    },
    {
        "arabic_name": "المرج",
        "stop_id": "BRT_MARG",
        "english_name": "Marg",
    },
    {
        "arabic_name": "القلج",
        "stop_id": "BRT_QALAG",
        "english_name": "Qalag",
    },
    {
        "arabic_name": "مؤسسة الزكاه",
        "stop_id": "BRT_ZAKAH_FOUNDATION",
        "english_name": "Zakah Foundation",
    },
    {
        "arabic_name": "عرابي",
        "stop_id": "BRT_ORABI",
        "english_name": "Orabi",
    },
    {
        "arabic_name": "السلام",
        "stop_id": "BRT_SALAM",
        "english_name": "Salam",
    },
    {
        "arabic_name": "عدلي منصور",
        "stop_id": "BRT_ADLY_MANSOUR",
        "english_name": "Adly Mansour",
    },
    {
        "arabic_name": "طريق السويس",
        "stop_id": "BRT_SUEZ_ROAD",
        "english_name": "Suez Road",
    },
    {
        "arabic_name": "اكاديمية الشرطة",
        "stop_id": "BRT_POLICE_ACADEMY",
        "english_name": "Police Academy",
    },
]

FREQUENCY_WINDOWS = [
    ("05:00:00", "07:00:00", 180),
    ("07:00:00", "10:00:00", 90),
    ("10:00:00", "16:00:00", 180),
    ("16:00:00", "19:00:00", 90),
    ("19:00:00", "23:30:00", 180),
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


def parse_kmz_station_centroids(kmz_path):
    with zipfile.ZipFile(kmz_path) as kmz:
        kml_name = next(name for name in kmz.namelist() if name.endswith(".kml"))
        kml_data = kmz.read(kml_name)

    root = ElementTree.fromstring(kml_data)
    namespace = {"kml": "http://www.opengis.net/kml/2.2"}
    stations = {}

    for placemark in root.findall(".//kml:Placemark", namespace):
        name_node = placemark.find("kml:name", namespace)
        coord_node = placemark.find(".//kml:coordinates", namespace)

        if name_node is None or coord_node is None or not coord_node.text:
            continue

        name = name_node.text.strip()
        points = []

        for raw_coord in coord_node.text.split():
            parts = raw_coord.split(",")
            if len(parts) < 2:
                continue

            lon = float(parts[0])
            lat = float(parts[1])
            points.append((lat, lon))

        if len(points) > 1 and points[0] == points[-1]:
            points = points[:-1]

        if not points:
            continue

        stations[name] = {
            "lat": sum(point[0] for point in points) / len(points),
            "lon": sum(point[1] for point in points) / len(points),
            "source_vertex_count": len(points),
        }

    return stations


def seconds_to_gtfs_time(total_seconds):
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def write_csv(path, fieldnames, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def build_ordered_stops():
    extracted = parse_kmz_station_centroids(SOURCE_KMZ)
    missing = [
        station["arabic_name"]
        for station in STATION_ORDER
        if station["arabic_name"] not in extracted
    ]

    if missing:
        raise RuntimeError(f"KMZ is missing BRT stations: {missing}")

    ordered = []

    for index, station in enumerate(STATION_ORDER, start=1):
        source = extracted[station["arabic_name"]]
        ordered.append(
            {
                "stop_id": station["stop_id"],
                "stop_name": station["arabic_name"],
                "stop_name_en": station["english_name"],
                "stop_lat": round(source["lat"], 7),
                "stop_lon": round(source["lon"], 7),
                "stop_sequence_estimate": index,
                "location_type": 0,
                "source_vertex_count": source["source_vertex_count"],
            }
        )

    return ordered


def cumulative_distances(stops):
    distances = [0.0]

    for previous, current in zip(stops, stops[1:]):
        segment = haversine_meters(
            float(previous["stop_lat"]),
            float(previous["stop_lon"]),
            float(current["stop_lat"]),
            float(current["stop_lon"]),
        )
        distances.append(distances[-1] + segment)

    return distances


def build_stop_times(stops, trip_id):
    distances = cumulative_distances(stops)
    total_distance = distances[-1] or 1
    running_seconds = ONE_WAY_SECONDS - DWELL_SECONDS * (len(stops) - 1)
    rows = []

    for index, stop in enumerate(stops):
        running_offset = round((distances[index] / total_distance) * running_seconds)
        dwell_offset = DWELL_SECONDS * index
        arrival = running_offset + dwell_offset
        departure = arrival if index == len(stops) - 1 else arrival + DWELL_SECONDS

        rows.append(
            {
                "trip_id": trip_id,
                "arrival_time": seconds_to_gtfs_time(arrival),
                "departure_time": seconds_to_gtfs_time(departure),
                "stop_id": stop["stop_id"],
                "stop_sequence": index + 1,
                "shape_dist_traveled": round(distances[index] / 1000, 3),
            }
        )

    return rows


def build_shapes(stops, shape_id):
    distances = cumulative_distances(stops)
    return [
        {
            "shape_id": shape_id,
            "shape_pt_lat": stop["stop_lat"],
            "shape_pt_lon": stop["stop_lon"],
            "shape_pt_sequence": index + 1,
            "shape_dist_traveled": round(distances[index] / 1000, 3),
        }
        for index, stop in enumerate(stops)
    ]


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stops = build_ordered_stops()
    reversed_stops = list(reversed(stops))

    agency_rows = [
        {
            "agency_id": AGENCY_ID,
            "agency_name": "Experimental Cairo BRT",
            "agency_url": "https://izee.local/experimental-brt",
            "agency_timezone": "Africa/Cairo",
            "agency_lang": "ar",
        }
    ]
    route_rows = [
        {
            "route_id": ROUTE_ID,
            "agency_id": AGENCY_ID,
            "route_short_name": "BRT",
            "route_long_name": "BRT Phase 1: Nazlet Qalyub - Police Academy",
            "route_type": 3,
            "route_color": "10B981",
            "route_text_color": "FFFFFF",
        }
    ]
    trip_rows = [
        {
            "route_id": ROUTE_ID,
            "service_id": SERVICE_ID,
            "trip_id": "BRT_PHASE1_0",
            "trip_headsign": "Police Academy",
            "direction_id": 0,
            "shape_id": "BRT_PHASE1_0",
        },
        {
            "route_id": ROUTE_ID,
            "service_id": SERVICE_ID,
            "trip_id": "BRT_PHASE1_1",
            "trip_headsign": "Nazlet Qalyub",
            "direction_id": 1,
            "shape_id": "BRT_PHASE1_1",
        },
    ]
    calendar_rows = [
        {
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
        }
    ]
    frequencies_rows = [
        {
            "trip_id": trip["trip_id"],
            "start_time": start_time,
            "end_time": end_time,
            "headway_secs": headway_secs,
            "exact_times": 0,
        }
        for trip in trip_rows
        for start_time, end_time, headway_secs in FREQUENCY_WINDOWS
    ]
    stop_time_rows = build_stop_times(stops, "BRT_PHASE1_0") + build_stop_times(
        reversed_stops,
        "BRT_PHASE1_1",
    )
    shape_rows = build_shapes(stops, "BRT_PHASE1_0") + build_shapes(
        reversed_stops,
        "BRT_PHASE1_1",
    )

    write_csv(
        OUTPUT_DIR / "agency.txt",
        ["agency_id", "agency_name", "agency_url", "agency_timezone", "agency_lang"],
        agency_rows,
    )
    write_csv(
        OUTPUT_DIR / "stops.txt",
        [
            "stop_id",
            "stop_name",
            "stop_lat",
            "stop_lon",
            "location_type",
        ],
        [
            {
                "stop_id": stop["stop_id"],
                "stop_name": stop["stop_name"],
                "stop_lat": stop["stop_lat"],
                "stop_lon": stop["stop_lon"],
                "location_type": stop["location_type"],
            }
            for stop in stops
        ],
    )
    write_csv(
        OUTPUT_DIR / "routes.txt",
        [
            "route_id",
            "agency_id",
            "route_short_name",
            "route_long_name",
            "route_type",
            "route_color",
            "route_text_color",
        ],
        route_rows,
    )
    write_csv(
        OUTPUT_DIR / "trips.txt",
        [
            "route_id",
            "service_id",
            "trip_id",
            "trip_headsign",
            "direction_id",
            "shape_id",
        ],
        trip_rows,
    )
    write_csv(
        OUTPUT_DIR / "stop_times.txt",
        [
            "trip_id",
            "arrival_time",
            "departure_time",
            "stop_id",
            "stop_sequence",
            "shape_dist_traveled",
        ],
        stop_time_rows,
    )
    write_csv(
        OUTPUT_DIR / "calendar.txt",
        [
            "service_id",
            "monday",
            "tuesday",
            "wednesday",
            "thursday",
            "friday",
            "saturday",
            "sunday",
            "start_date",
            "end_date",
        ],
        calendar_rows,
    )
    write_csv(
        OUTPUT_DIR / "frequencies.txt",
        ["trip_id", "start_time", "end_time", "headway_secs", "exact_times"],
        frequencies_rows,
    )
    write_csv(
        OUTPUT_DIR / "shapes.txt",
        [
            "shape_id",
            "shape_pt_lat",
            "shape_pt_lon",
            "shape_pt_sequence",
            "shape_dist_traveled",
        ],
        shape_rows,
    )
    write_csv(
        OUTPUT_DIR / "transfers.txt",
        ["from_stop_id", "to_stop_id", "transfer_type", "min_transfer_time"],
        [],
    )
    write_csv(
        OUTPUT_DIR / "feed_info.txt",
        [
            "feed_publisher_name",
            "feed_publisher_url",
            "feed_lang",
            "feed_start_date",
            "feed_end_date",
            "feed_version",
        ],
        [
            {
                "feed_publisher_name": "IZEE Experimental GTFS",
                "feed_publisher_url": "https://izee.local",
                "feed_lang": "ar",
                "feed_start_date": 20250601,
                "feed_end_date": 20261231,
                "feed_version": "brt_phase1_estimated_v1",
            }
        ],
    )
    write_csv(
        OUTPUT_DIR / "experimental_metadata.csv",
        [
            "key",
            "value",
        ],
        [
            {"key": "source_kmz", "value": str(SOURCE_KMZ)},
            {"key": "source_pdf", "value": str(EXPERIMENTAL_DIR / "source_files" / "brt_operational_data.pdf")},
            {"key": "one_way_minutes_estimated", "value": ONE_WAY_SECONDS // 60},
            {"key": "dwell_seconds_estimated", "value": DWELL_SECONDS},
            {"key": "headways_seconds", "value": "90 peak, 180 off-peak"},
            {"key": "status", "value": "experimental_not_official_gtfs"},
        ],
    )

    manifest = {
        "feed": "brt",
        "route_id": ROUTE_ID,
        "agency_id": AGENCY_ID,
        "stop_count": len(stops),
        "trip_templates": len(trip_rows),
        "frequency_rows": len(frequencies_rows),
        "source_station_names": [station["stop_name"] for station in stops],
        "notes": [
            "Station coordinates are centroids from the source KMZ polygons.",
            "Schedule is frequency-based and estimated from available operational notes.",
            "Cross-feed transfers are left to the backend walking-transfer generator.",
        ],
    }

    (OUTPUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        f"Generated BRT GTFS in {OUTPUT_DIR} "
        f"({len(stops)} stops, {len(trip_rows)} template trips, {len(frequencies_rows)} frequency rows)"
    )


if __name__ == "__main__":
    main()
