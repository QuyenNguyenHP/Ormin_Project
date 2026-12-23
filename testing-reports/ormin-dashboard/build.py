"""Build the standalone dashboard from a complete local stability log."""
import base64
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

folder = Path(__file__).resolve().parent
samples = [json.loads(line) for line in (folder / 'firmware.jsonl').read_text().splitlines()]
data = json.dumps(samples, separators=(',', ':')).replace('<', r'\u003c')
logo = base64.b64encode((folder / 'DRUMS_LOGO.png').read_bytes()).decode()
template = (folder / 'dashboard.html.in').read_text()
created = datetime.now(ZoneInfo('Asia/Singapore')).strftime('%d %b %Y')
template = template.replace('REPORT_DATE', created)
(folder / 'Ormin.html').write_text(template.replace('LOGO_HERE', logo).replace('DATA_HERE', data))
