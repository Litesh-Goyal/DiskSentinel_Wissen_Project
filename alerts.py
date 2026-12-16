"""Wissen disk monitor: independent state for each configured rule."""
import argparse
import csv
import json
import sys
from collections import defaultdict, deque
from datetime import date
from decimal import Decimal, InvalidOperation


def number(value):
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError('Numbers must be finite')
    return result


def load_data(path):
    hosts = defaultdict(list)
    seen = set()
    with open(path, newline='', encoding='utf-8-sig') as file:
        reader = csv.DictReader(file)
        if not {'date', 'host', 'used_gb', 'total_gb', 'inode_pct'} <= set(reader.fieldnames or []):
            raise ValueError('Missing CSV columns')
        for row in reader:
            day = date.fromisoformat(row['date'])
            host = row['host'].strip()
            used, total, inode = (number(row[k]) for k in ('used_gb', 'total_gb', 'inode_pct'))
            if not host or total <= 0 or not 0 <= used <= total or not 0 <= inode <= 100:
                raise ValueError(f'Invalid snapshot on line {reader.line_num}')
            if (host, day) in seen:
                raise ValueError(f'Duplicate snapshot: {host} {day}')
            seen.add((host, day))
            hosts[host].append((day, used, total, inode))
    for records in hosts.values():
        records.sort()
    return hosts


def fmt(n):
    return format(n.normalize(), 'f')


def evaluate(records, rule):
    """Yield (date, explanation) only when a rule enters its alert state."""
    kind = rule['type']
    active = False
    streak = 0
    previous = None
    previous_gap = None
    if kind == 'utilization_pct':
        threshold = number(rule['threshold_pct'])
        hysteresis = number(rule['hysteresis_pct'])
        if not 0 <= hysteresis <= threshold <= 100:
            raise ValueError('Invalid utilization rule')
        message = f'utilization_pct >= {fmt(threshold)}%'
    elif kind == 'daily_growth_gb':
        threshold = number(rule['min_delta_gb'])
        window = positive_int(rule['streak_days'])
        message = f'daily_growth_gb >= {fmt(threshold)}GB ({window}d)'
    elif kind == 'days_to_full':
        window = positive_int(rule['lookback_days'])
        threshold = number(rule['max_days_left'])
        if threshold < 0:
            raise ValueError('Negative days threshold')
        history = deque(maxlen=window)
        message = f'days_to_full <= {fmt(threshold)}d ({window}d)'
    elif kind == 'inode_divergence':
        threshold = number(rule['min_gap_pct'])
        message = f'inode_divergence >= {fmt(threshold)}%'
    else:
        raise ValueError(f'Unknown rule type: {kind}')
    for day, used, total, inode in records:
        utilization = used * 100 / total
        consecutive = previous is not None and (day - previous[0]).days == 1
        fire = False
        if kind == 'utilization_pct':
            if active and utilization < threshold - hysteresis:
                active = False
            if not active and utilization >= threshold:
                fire = active = True
        elif kind == 'daily_growth_gb':
            streak = streak + 1 if consecutive and used - previous[1] >= threshold else 0
            fire = streak == window
        elif kind == 'days_to_full':
            if not consecutive:
                history.clear()
                active = False
            else:
                history.append(used - previous[1])
            growth = sum(history) if len(history) == window else 0
            # Cross multiply to avoid rounding the forecast at the threshold.
            risky = growth > 0 and (total - used) * window <= threshold * growth
            fire = risky and not active
            active = risky
        else:
            gap = inode - utilization
            fire = consecutive and previous_gap < threshold <= gap
            previous_gap = gap
        if fire:
            yield day, message
        previous = (day, used)


def positive_int(value):
    n = number(value)
    if n < 1 or n != int(n):
        raise ValueError('Window must be a positive integer')
    return int(n)


def run(csv_path, json_path):
    hosts = load_data(csv_path)
    with open(json_path, encoding='utf-8-sig') as file:
        rules = json.load(file, parse_float=Decimal)
    if not isinstance(rules, list):
        raise ValueError('Rules must be a JSON array')
    alerts = []
    ids = set()
    for rule in rules:
        rule_id = str(rule['id'])
        if rule_id in ids:
            raise ValueError(f'Duplicate rule ID: {rule_id}')
        ids.add(rule_id)
        host = rule['host']
        for day, message in evaluate(hosts.get(host, []), rule):
            alerts.append((day, rule_id, host, message))
    return sorted(alerts, key=lambda a: (a[0], (0, int(a[1]), a[1]) if a[1].isdigit() else (1, a[1], a[1])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv_file')
    parser.add_argument('rules_file')
    args = parser.parse_args()
    try:
        for day, rule_id, host, message in run(args.csv_file, args.rules_file):
            print(f'{day}  {rule_id}  {host}  {message}')
    except (OSError, ValueError, KeyError, TypeError, InvalidOperation) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
