"""Exercise mixed legacy and brief visits in the team calendar without Atlas."""

import asyncio
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


def test_team_calendar_uses_pinned_brief_and_keeps_legacy_visits(monkeypatch):
    legacy = {'id': 'legacy', 'trial_id': 'trial'}
    brief = {'id': 'brief-patient', 'trial_id': 'trial', 'brief': {'record': {}}, 'brief_version': 2}
    instance = {
        'id': 'instance', 'patient_id': 'legacy', 'name': 'Baseline',
        'scheduled_date': datetime(2026, 12, 22, 9, tzinfo=timezone.utc),
    }
    instance_cursor = Mock()
    instance_cursor.sort.return_value.to_list = AsyncMock(return_value=[instance])
    database = SimpleNamespace(
        patients=Mock(find=Mock(return_value=SimpleNamespace(to_list=AsyncMock(return_value=[legacy, brief])))),
        visit_instances=Mock(find=Mock(return_value=instance_cursor)),
        users=Mock(find=Mock(side_effect=lambda *_: Cursor())),
        trials=Mock(find=Mock(side_effect=lambda *_: Cursor())),
        organizations=Mock(find_one=AsyncMock(return_value=None)),
        trial_archives=Mock(find=Mock(side_effect=lambda *_: Cursor())),
    )
    schedule = AsyncMock(return_value=({}, {'visits': [
        {'visit': 'V2', 'n': 3, 'name': 'Follow-up', 'date': '2026-12-21', 'status': 'planned'},
        {'visit': 'V3', 'n': 1, 'name': 'Held', 'date': '2026-12-22', 'status': 'waiting'},
        {'visit': 'V4', 'n': 1, 'name': 'Later', 'date': '2026-12-29', 'status': 'planned'},
    ]}))
    monkeypatch.setattr(server, 'db', database)
    monkeypatch.setattr(server.brief_routes, 'schedule_for', schedule)
    monkeypatch.setattr(server.local_day, 'today', lambda: date(2026, 12, 21))

    rows = asyncio.run(server.team_calendar('2026-12-21', '2026-12-22', {'id': 'pi', 'role': 'pi'}))

    assert [row['id'] for row in rows] == ['brief:brief-patient:V2:3', 'instance']
    assert rows[0]['scheduled_date'] == '2026-12-21'
    assert rows[0]['source'] == 'brief'
    assert rows[0]['status'] == 'upcoming'
    database.patients.find.assert_called_once_with({'pi_id': 'pi'}, {'_id': 0})
    assert database.visit_instances.find.call_args.args[0]['patient_id'] == {'$in': ['legacy']}
    schedule.assert_awaited_once_with(database, brief, '2026-12-21')


class Cursor:
    """A query that finds nothing."""
    async def to_list(self, _length):
        return []

    async def __aiter__(self):
        for row in ():
            yield row
