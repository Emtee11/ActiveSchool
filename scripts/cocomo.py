#!/usr/bin/env python
"""Basic and Intermediate COCOMO estimates for the enhancement (Boehm, 1981).

    python scripts/cocomo.py [--monthly-cost 3000] [--out docs/metrics/cocomo.json]

Size comes from the measured source lines in docs/metrics (enhanced minus
baseline), so the inputs are facts about this repository rather than guesses.
The monthly cost is an ASSUMPTION (fully loaded cost of one developer-month in
pounds) and should be adjusted by the group to its own justified figure.

Basic COCOMO:   effort (person-months) = a * KSLOC ** b
                schedule (months)      = 2.5 * effort ** c
Intermediate:   effort = a_i * KSLOC ** b * EAF, where EAF is the product of the
                15 cost driver multipliers. All drivers are left Nominal (EAF 1.00)
                unless changed in DRIVERS below, so no rating is invented here.
"""
import argparse
import json
from pathlib import Path

METRICS = Path(__file__).resolve().parents[1] / 'docs' / 'metrics'

# mode: (a, b, c, a_intermediate)
MODES = {
    'organic': (2.4, 1.05, 0.38, 3.2),
    'semi-detached': (3.0, 1.12, 0.35, 3.0),
    'embedded': (3.6, 1.20, 0.32, 2.8),
}

# Intermediate COCOMO cost drivers. 1.00 is Nominal. Edit with a written
# justification; the product is the Effort Adjustment Factor.
DRIVERS = {
    'RELY': 1.00, 'DATA': 1.00, 'CPLX': 1.00, 'TIME': 1.00, 'STOR': 1.00,
    'VIRT': 1.00, 'TURN': 1.00, 'ACAP': 1.00, 'AEXP': 1.00, 'PCAP': 1.00,
    'VEXP': 1.00, 'LEXP': 1.00, 'MODP': 1.00, 'TOOL': 1.00, 'SCED': 1.00,
}


def estimate(ksloc: float, mode: str, monthly_cost: float) -> dict:
    a, b, c, a_int = MODES[mode]
    eaf = 1.0
    for value in DRIVERS.values():
        eaf *= value
    basic = a * ksloc ** b
    intermediate = a_int * ksloc ** b * eaf
    schedule = 2.5 * basic ** c
    return {
        'mode': mode,
        'basic_effort_pm': round(basic, 2),
        'basic_schedule_months': round(schedule, 2),
        'basic_average_staff': round(basic / schedule, 2),
        'basic_cost': round(basic * monthly_cost),
        'intermediate_effort_pm': round(intermediate, 2),
        'intermediate_cost': round(intermediate * monthly_cost),
        'eaf': round(eaf, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--monthly-cost', type=float, default=3000.0,
                        help='Assumed fully loaded cost of one developer-month, in pounds.')
    parser.add_argument('--out')
    args = parser.parse_args()

    before = json.loads((METRICS / 'baseline_with_migrations.json').read_text())
    after = json.loads((METRICS / 'enhanced.json').read_text())
    new_sloc = after['production_sloc'] - before['production_sloc']
    report = {
        'size': {
            'baseline_production_sloc': before['production_sloc'],
            'enhanced_production_sloc': after['production_sloc'],
            'net_new_production_sloc': new_sloc,
            'net_new_ksloc': round(new_sloc / 1000, 3),
            'test_sloc_added': after['test_sloc'] - before['test_sloc'],
        },
        'assumed_monthly_cost_gbp': args.monthly_cost,
        'drivers': DRIVERS,
        'enhancement': [estimate(new_sloc / 1000, m, args.monthly_cost) for m in MODES],
        'whole_system': [estimate(after['production_sloc'] / 1000, m, args.monthly_cost) for m in MODES],
    }
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        Path(args.out).write_text(text + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
