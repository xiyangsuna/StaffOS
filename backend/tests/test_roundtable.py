import sys; sys.path.insert(0, 'backend')
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)
def test_report():
    r = c.get('/api/roundtable/report'); assert r.status_code == 200
    d = r.json(); assert len(d['seats']) == 8 and len(d['consensus_p0']) == 8 and len(d['roadmap']) == 3
def test_p0():
    r = c.get('/api/roundtable/p0'); assert r.json()['count'] == 8
