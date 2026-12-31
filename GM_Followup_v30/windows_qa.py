"""Windows pre-acceptance smoke tests for GM Followup v6+.
Run from project folder: python windows_qa.py
This validates date conversion when hijridate is installed and static UI layout guards.
It does NOT replace a human Windows/pywebview acceptance run.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
HTML = ROOT / 'web' / 'index.html'
DESKTOP = ROOT / 'desktop.py'


def check(condition, label):
    if not condition:
        raise AssertionError(label)
    print('[PASS]', label)


def main():
    check(HTML.exists() and DESKTOP.exists(), 'desktop entry and web UI exist')
    html = HTML.read_text(encoding='utf-8')
    desktop = DESKTOP.read_text(encoding='utf-8')
    check('html,body{height:100%;overflow:hidden}' in html.replace(' ', ''), 'whole-window page scroll disabled')
    check('overflow:auto' in html and 'overscroll-behavior:contain' in html, 'inner scroll areas and scroll containment declared')
    check('@media(max-width:1100px)' in html and '@media(max-width:620px)' in html, 'responsive breakpoints declared')
    check('dashboard' in html and 'dash-kpi' in html and 'dash-pie' in html and 'dash-bars' in html, 'dashboard KPI and chart elements exist')
    check('convert_calendar_date' in desktop and 'from hijridate import Gregorian, Hijri' in desktop, 'calendar conversion bridge uses Umm al-Qura library')
    try:
        from hijridate import Gregorian, Hijri
    except ImportError:
        print('[BLOCKED] hijridate is not installed; install requirements.txt and rerun for conversion tests')
        return 2

    # Representative dates across the supported Umm al-Qura range.
    for hijri in ('1445-01-01', '1446-09-01', '1447-01-01'):
        y, m, d = map(int, hijri.split('-'))
        g = Hijri(y, m, d).to_gregorian()
        back = Gregorian(g.year, g.month, g.day).to_hijri()
        check(back.isoformat() == hijri, f'Hijri/Gregorian round-trip: {hijri} -> {g.isoformat()} -> {back.isoformat()}')
    for gregorian in ('2024-01-01', '2025-03-01', '2026-06-15'):
        y, m, d = map(int, gregorian.split('-'))
        h = Gregorian(y, m, d).to_hijri()
        back = Hijri(h.year, h.month, h.day).to_gregorian()
        check(back.isoformat() == gregorian, f'Gregorian/Hijri round-trip: {gregorian} -> {h.isoformat()} -> {back.isoformat()}')
    print('Date conversion smoke tests completed. GUI acceptance still requires Windows desktop testing.')
    return 0

if __name__ == '__main__':
    sys.exit(main())
