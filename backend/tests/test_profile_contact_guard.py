"""PATCH /auth/me must not change a phone or email without an OTP (2026-12-22).

Runs without a database: server.db is replaced by a small stand-in.
"""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

LOOP = asyncio.new_event_loop()


class Users:
    def __init__(self, user):
        self.user, self.writes = user, []

    async def update_one(self, _query, change):
        self.writes.append(change['$set'])
        self.user.update({k: v for k, v in change['$set'].items() if '.' not in k})

    async def find_one(self, _query, _projection=None):
        return dict(self.user)


@pytest.fixture
def users(monkeypatch):
    table = Users({'id': 'u1', 'role': 'pi', 'full_name': 'Old Name', 'email': 'pi@example.com',
                   'phone': '+919000000001', 'email_verified': True, 'phone_verified': True})
    async def written(_row):
        return None
    monkeypatch.setattr(server, 'db', SimpleNamespace(
        users=table, audit_logs=SimpleNamespace(insert_one=written)))
    return table


def patch(users, **body):
    return LOOP.run_until_complete(server.update_me(server.ProfileUpdateIn(**body), dict(users.user)))


@pytest.mark.parametrize('body', [
    {'phone': '+919000000002'}, {'phone': ''}, {'email': 'other@example.com'},
    {'full_name': 'New Name', 'phone': '+919000000002'},
])
def test_a_new_contact_is_refused_and_nothing_is_saved(users, body):
    with pytest.raises(HTTPException) as err:
        patch(users, **body)
    assert err.value.status_code == 400 and 'OTP' in err.value.detail
    assert users.writes == []


def test_name_and_unchanged_contact_are_saved_without_touching_the_contact(users):
    result = patch(users, full_name='New Name', phone='9000000001', email='PI@example.com')
    assert result['full_name'] == 'New Name'
    assert users.writes == [{'full_name': 'New Name', 'avatar_initials': 'NN'}]


def test_an_account_with_no_phone_can_still_save_its_name(users):
    users.user['phone'] = ''
    assert patch(users, full_name='New Name', phone='')['full_name'] == 'New Name'


@pytest.mark.parametrize('phone, verified', [
    ('+919000000002', False),       # a new number: nobody verified it
    ('90000 00001', True),          # the same number typed another way
    (None, True),                   # the phone was not part of the edit
])
def test_an_admin_changing_a_members_phone_clears_its_verified_mark(users, monkeypatch, phone, verified):
    async def nothing(*_args, **_kwargs):
        return None

    async def member(_user, _member_id):
        return dict(users.user)

    monkeypatch.setattr(server, '_manageable_team_member', member)
    monkeypatch.setattr(server, 'write_audit', nothing)
    monkeypatch.setattr(server, '_contact_value_taken', nothing)
    server.db.notifications = SimpleNamespace(insert_one=nothing)
    body = server.TeamMemberPatchIn(full_name='Old Name', phone=phone)
    result = LOOP.run_until_complete(
        server.patch_team_member('u1', body, {'id': 'admin', 'role': 'pi', 'full_name': 'Admin'}))
    assert result['phone_verified'] is verified
    assert result['email_verified'] is True
