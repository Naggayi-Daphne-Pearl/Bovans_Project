"""One-off: extract Bovans Brown cage targets from the guide PDF into a CSV for review.

Usage: python tools/extract_breed_tables.py <guide.pdf> <out.csv>
Output columns: age_week, target_lay_pct, target_egg_weight_g, target_body_weight_g,
target_body_weight_min_g, target_body_weight_max_g, livability_pct_cum, target_weekly_mortality_pct
"""
import csv
import re
import subprocess
import sys


def text(pdf):
    return subprocess.run(['pdftotext', '-layout', pdf, '-'], check=True,
                          capture_output=True, text=True).stdout


def num(s):
    return float(s.replace(',', ''))


def main(pdf, out):
    lines = text(pdf).splitlines()
    rows = {}
    mode = None
    for ln in lines:
        if 'REARING' in ln and 'TABLE' in ln:
            mode = 'rear'
        elif 'PRODUCTION TABLE' in ln:
            mode = 'prod_day'
        elif 'PER HEN HOUSED' in ln:
            mode = 'prod_housed'
        elif 'PER HEN DAY' in ln:
            mode = 'prod_day'
        parts = ln.split()
        if not parts or not re.fullmatch(r'\d{1,3}', parts[0]):
            continue
        age = int(parts[0])
        if not 1 <= age <= 100:
            continue
        vals = parts[1:]
        r = rows.setdefault(age, {})
        try:
            if mode == 'rear' and len(vals) == 7 and '-' in vals[0] and age <= 18:
                # age, days range, feed min/max, feed cum min/max, bw min/max
                r['bw_min'], r['bw_max'] = num(vals[5]), num(vals[6])
            elif mode == 'prod_day' and len(vals) == 5 and 18 <= age <= 100:
                r['lay'], r['egg_w'] = num(vals[0]), num(vals[1])
            elif mode == 'prod_housed' and len(vals) == 6 and 18 <= age <= 100:
                r['liv'], r['bw'] = num(vals[4]), num(vals[5])
        except ValueError:
            pass
    rows = {a: r for a, r in rows.items() if r}
    with open(out, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['age_week', 'target_lay_pct', 'target_egg_weight_g', 'target_body_weight_g',
                    'target_body_weight_min_g', 'target_body_weight_max_g',
                    'livability_pct_cum', 'target_weekly_mortality_pct'])
        livs = {a: r['liv'] for a, r in rows.items() if 'liv' in r}
        for age in sorted(rows):
            r = rows[age]
            # Livability has 1 decimal, so a single week's drop rounds to 0.0/0.1.
            # Use a centred 5-week average of the drop instead (min 2 weeks of data).
            lo, hi = max(age - 2, 18), min(age + 2, 100)
            mort = ''
            if age in livs and hi > lo:
                mort = round((livs[lo] - livs[hi]) / (hi - lo), 3)
            bw = r.get('bw', '')
            if bw == '' and 'bw_min' in r:
                bw = round((r['bw_min'] + r['bw_max']) / 2)
            w.writerow([age, r.get('lay', ''), r.get('egg_w', ''), bw,
                        r.get('bw_min', ''), r.get('bw_max', ''), r.get('liv', ''), mort])


if __name__ == '__main__':
    main(*sys.argv[1:3])
