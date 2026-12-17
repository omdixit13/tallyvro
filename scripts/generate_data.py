"""Write a reproducible TEST_MODE CSV workload and independent fixture expectations."""

import argparse
import csv
import json
import random
from contextlib import ExitStack
from pathlib import Path


HEADERS = {
    "orders": ("merchant_ref", "order_id", "ordered_at", "amount_minor", "currency", "status"),
    "events": (
        "merchant_ref", "event_id", "event_type", "payment_id", "order_id",
        "related_event_id", "payout_id", "occurred_at", "amount_minor", "currency",
    ),
    "bank": (
        "merchant_ref", "bank_entry_id", "booked_at", "amount_minor", "currency",
        "payout_reference", "bank_reference",
    ),
}
STANDARD_DATE = "2026-06-10T09:00:00Z"
LOCAL_WEEK_BOUNDARY = "2026-06-07T18:30:00Z"
MINIMUM_RECORDS = 16


def generate(output: Path, records: int, seed: int, merchant: str) -> dict:
    if records < MINIMUM_RECORDS:
        raise ValueError(f"Generate at least {MINIMUM_RECORDS} base event rows")
    output.mkdir(parents=True, exist_ok=True)
    filenames = ["orders.csv", "events.csv", "bank.csv", "events-next.csv", "expected.json"]
    if any((output / filename).exists() for filename in filenames):
        raise ValueError("One or more output files already exist. Choose a fresh directory.")

    random_values = random.Random(seed)
    counts = dict.fromkeys(HEADERS, 0)
    with ExitStack() as files:
        writers = {}
        for source, header in HEADERS.items():
            file = files.enter_context((output / f"{source}.csv").open("x", newline="", encoding="utf-8"))
            writers[source] = csv.writer(file, lineterminator="\n")
            writers[source].writerow(header)

        def add(source: str, *fields: object) -> None:
            writers[source].writerow((merchant, *fields))
            counts[source] += 1

        def capture(
            key: str, payout: str, amount: int, at: str = STANDARD_DATE, currency: str = "INR",
        ) -> None:
            add("orders", f"O{key}", at, amount, currency, "PAID")
            add("events", f"E{key}", "CAPTURE", f"P{key}", f"O{key}", "", payout, at, amount, currency)

        def bank(key: str, payout: str, amount: int) -> None:
            add("bank", f"B{key}", STANDARD_DATE, amount, "INR", payout, f"REF{key}")

        capture("001", "S104", 6_000_000)
        capture("002", "S104", 4_000_000)
        add("events", "E003", "REFUND", "P001", "O001", "E001", "S104", STANDARD_DATE, -500_000, "INR")
        add("events", "E004", "FEE", "P001", "O001", "E001", "S104", STANDARD_DATE, -200_000, "INR")
        bank("001", "S104", 9_250_000)

        capture("005", "S-EXACT", 700_000)
        bank("005", "S-EXACT", 700_000)
        capture("006", "S-MISSING", 100_000)
        capture("007", "S-AMBIGUOUS", 210_000)
        bank("007A", "S-AMBIGUOUS", 210_000)
        bank("007B", "S-AMBIGUOUS", 210_000)
        capture("008", "S-POSITIVE", 39_000)
        add("events", "E009", "ADJUSTMENT", "", "", "", "S-POSITIVE", STANDARD_DATE, 1_000, "INR")
        bank("008", "S-POSITIVE", 40_000)
        add("events", "E005", "CAPTURE", "P005", "O005", "", "S-EXACT", STANDARD_DATE, 700_000, "INR")
        add("events", "E005", "CAPTURE", "P005", "O005", "", "S-EXACT", STANDARD_DATE, 710_000, "INR")
        add("events", "E010", "CAPTURE", "P010", "O010", "", "S-INVALID", STANDARD_DATE, -10, "INR")
        add("events", "E011", "CAPTURE", "P011", "O011", "", "S-USD", STANDARD_DATE, 10, "USD")
        capture("012", "S-BOUNDARY", 50_000, LOCAL_WEEK_BOUNDARY)
        bank("012", "S-BOUNDARY", 50_000)
        bank("ORPHAN", "S-NONEXISTENT", 12_000)

        for index in range(records - counts["events"]):
            identifier = f"-B{index:07d}"
            payout = f"S{identifier}"
            amount = random_values.randint(10_000, 900_000)
            capture(identifier, payout, amount)
            bank(identifier, payout, amount)

        next_file = files.enter_context((output / "events-next.csv").open("x", newline="", encoding="utf-8"))
        next_writer = csv.writer(next_file, lineterminator="\n")
        next_writer.writerow(HEADERS["events"])
        next_writer.writerow(
            (merchant, "E013", "ADJUSTMENT", "", "", "", "S104", STANDARD_DATE, -50_000, "INR")
        )

    expected = {
        "dataset_source": "TEST_MODE",
        "seed": seed,
        "merchant_ref": merchant,
        "records_definition": "Base provider-event CSV rows including quarantined rows and duplicates",
        "base_csv_rows": counts,
        "incremental_csv_rows": 1,
        "known_base_payouts": {
            "S104": {"expected_minor": 9_300_000, "bank_minor": 9_250_000, "difference_minor": 50_000},
            "S-EXACT": {"expected_minor": 700_000, "bank_minor": 700_000, "difference_minor": 0},
            "S-MISSING": {"expected_minor": 100_000, "bank_minor": None},
            "S-AMBIGUOUS": {"expected_minor": 210_000, "candidate_bank_ids": ["B007A", "B007B"]},
            "S-POSITIVE": {"expected_minor": 40_000, "bank_minor": 40_000, "difference_minor": 0},
        },
        "known_next_s104": {"expected_minor": 9_250_000, "bank_minor": 9_250_000, "difference_minor": 0},
        "same_value_duplicate": "E005",
        "conflicting_business_id": "E005",
        "invalid_sign": "E010",
        "unsupported_currency": "E011",
        "local_boundary_event": {"event_id": "E012", "timestamp": LOCAL_WEEK_BOUNDARY},
        "review_required": True,
        "retry_scenario": "Upload base events again using a different filename and compare import IDs",
    }
    (output / "expected.json").write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")
    return expected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", required=True, type=int, help="Number of base provider-event CSV rows")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seed", default=104, type=int)
    parser.add_argument("--merchant-ref", default="benchmark")
    args = parser.parse_args()
    try:
        manifest = generate(args.output, args.records, args.seed, args.merchant_ref)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(manifest["base_csv_rows"], sort_keys=True))


if __name__ == "__main__":
    main()
