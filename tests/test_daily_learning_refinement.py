"""Regression tests for Daily Automation recipient discovery, wake recovery and teaching visuals."""
from datetime import datetime, timezone
import base64
import json

from poda_app.chat import learning, source_excerpts
from poda_app.daily_updates import service as daily
from poda_app.connectors.messaging import service as messages
from poda_app.runtime.db import set_setting


def test_saved_message_destinations_do_not_trigger_full_messages_scan(client, monkeypatch):
    prior = messages.config()
    set_setting(messages._KEY, json.dumps({
        'apple': {'chats': ['iMessage;-;synthetic'],
                  'labels': {'iMessage;-;synthetic': 'Study Group'},
                  'read': False, 'write': True, 'all_chats': False}
    }))
    monkeypatch.setattr(messages, 'list_chats',
                        lambda *args, **kwargs: (_ for _ in ()).throw(
                            AssertionError('Daily Automation must not rescan Messages')))
    try:
        result = client.get('/daily-updates/permissions/catalog')
        assert result.status_code == 200, result.text
        chats = result.json()['messaging_conversations']
        assert {'provider': 'apple', 'id': 'iMessage;-;synthetic',
                'name': 'Study Group', 'writable': True} in chats
    finally:
        set_setting(messages._KEY, json.dumps(prior))


def test_latest_missed_schedule_is_recovered_once_on_wake(client):
    item = daily.save('Wake recovery regression', 'Summarize today',
                      ['08:00', '16:00'], 'UTC',direct=True)
    try:
        now = datetime(2026, 11, 29, 17, tzinfo=timezone.utc)
        matches = [x for x in daily.claim_due(now) if x['task']['id'] == item['id']]
        assert len(matches) == 1
        assert matches[0]['slot'] == '2026-11-29@16:00'
        assert not any(x['task']['id'] == item['id'] for x in daily.claim_due(now))
    finally:
        daily.remove(item['id'],direct=True)


def test_buckling_activity_and_quiz_hints_validate():
    text, widgets = learning.extract(
        'Examine the sample cross-section.\n'
        '```poda-buckling\n'
        '{"title":"Explore stiffness","initial_ratio":1.25}\n'
        '```'
    )
    assert 'Examine' in text
    assert len(widgets) == 1
    assert widgets[0]['kind'] == 'buckling'
    assert widgets[0]['initial_ratio'] == 1.25

    _, quiz = learning.extract(
        '```poda-quiz\n'
        '{"question":"Which is smaller?","choices":[{"label":"A","feedback":"Try comparing cubes."},'
        '{"label":"B","feedback":"Yes."}],"correct":1,"hint":"Use the third power."}\n'
        '```'
    )
    assert quiz[0]['hint'] == 'Use the third power.'


def test_pdf_page_preview_attaches_to_matching_citation():
    image = base64.b64encode(b'illustrative synthetic preview').decode('ascii')
    known = [
        {'id': 'D1', 'file': 'synthetic.pdf', 'page': 2, 'text': 'Problem M-11.1'},
        {'id': 'visual-1', 'file': 'synthetic.pdf', 'page': 2,
         'image': image, 'visual_only': True},
    ]
    response, selected = source_excerpts.resolve('See [D1].', known)
    assert response == 'See .'
    assert selected[0]['image'] == image
