from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.services import hub_plans, job_queue


@pytest.fixture(autouse=True)
def fresh_plans(monkeypatch):
    for name in ('_PLANS', '_LATEST', '_RETIRED'):
        monkeypatch.setattr(hub_plans, name, {})


@pytest.mark.parametrize(('query', 'expected', 'channel'), [
    ('Запусти мне упругое рассеяние при 150 МэВ для протона и кальция 40. Проведи самостоятельно подбор потенциала на основе физики.',
     ['calculate', 'potential'], 'elastic'),
    ('Найди данные и найди потенциал и посчитай и отфитируй упругое p + Ca-40, 150 МэВ',
     ['data', 'potential', 'calculate', 'fit'], 'elastic'),
    ('Select a potential and compute elastic p + Ca-40 at 150 MeV without fit',
     ['potential', 'calculate'], 'elastic'),
    ('Calculate inelastic p + Ca-40 at 150 MeV', ['calculate'], 'inelastic'),
    ('Посчитай бета-распад Co-60', ['calculate'], 'beta'),
    ('Хочу увидеть теоретическое угловое распределение для упругого рассеяния p + Ca-40 при 150 МэВ, с подходящей глобальной систематикой ОМП. Фит не нужен.',
     ['calculate', 'potential'], 'elastic'),
])
def test_request_combinations(query, expected, channel):
    proposal = hub_plans._parse(query, False)
    assert proposal.actions == expected
    assert proposal.channel == channel
    if channel == 'elastic':
        assert (proposal.projectile, proposal.target, proposal.energies) == ('p', 'Ca-40', [150])


def test_energy_before_quality_and_identity(monkeypatch):
    from app.services import exfor, kb_store

    def frame(identifier, energy, count, target='Ca-40'):
        return {'id': identifier, 'source_id': identifier, 'projectile': 'p', 'target': target,
                'reaction_type': 'elastic', 'energy_mev': energy, 'energy_frame': 'lab',
                'points': [{'angle_deg': i, 'value': 1} for i in range(count)]}

    rows = [frame('far', 147, 30), frame('near-low', 149, 3), frame('near-high', 149, 12),
            frame('wrong', 150, 30, 'Ca-42'), frame('natural', 150, 30, 'natCa')]
    monkeypatch.setattr(kb_store, 'read_dataset_frames', lambda limit: rows)
    monkeypatch.setattr(exfor.ExforClient, 'search_angular_distribution', lambda *a, **kw: {})
    ranked, _ = hub_plans._find_data('p', 'Ca-40', 150, 'lab', 'elastic')
    assert [item['id'] for _, _, item in ranked] == ['near-high', 'near-low', 'far']


def test_confirmation_is_scoped_and_idempotent(monkeypatch):
    monkeypatch.setattr(hub_plans, '_potential', lambda *args: ({'v0': 48}, {'library_id': 12}))
    calls = []

    def submit(kind, payload, title, *, idempotency_key):
        calls.append((kind, payload, idempotency_key))
        return {'id': 'JOB-test'}

    monkeypatch.setattr(job_queue, 'submit', submit)
    scope = ('owner', 'tab')
    first = hub_plans.prepare(scope, 'Find potential and calculate elastic p + Ca-40 at 150 MeV', False)
    second = hub_plans.prepare(scope, 'Передумал, давай энергию 136 МэВ', False)
    assert not calls
    assert second['revision'] == 2
    with pytest.raises(ValueError):
        hub_plans.confirm(scope, first['id'], first['revision'])
    with pytest.raises(ValueError):
        hub_plans.confirm(('stranger', 'tab'), second['id'], 2)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: hub_plans.confirm(scope, second['id'], 2), range(4)))
    assert {item['job_id'] for item in results} == {'JOB-test'}
    assert len(calls) == 1
    assert calls[0][1]['steps'][0]['input']['energy_mev'] == 136
    hub_plans.close(scope)
    with pytest.raises(ValueError):
        hub_plans.confirm(scope, second['id'], 2)


def test_http_boundary(monkeypatch):
    monkeypatch.setattr(hub_plans, '_potential', lambda *args: ({'v0': 48}, {'library_id': 12}))
    monkeypatch.setattr(job_queue, 'submit', lambda *args, **kwargs: {'id': 'JOB-confirmed'})
    client = TestClient(app)
    def ask(query):
        return client.post('/api/hub/ask', json={'query': query, 'use_llm': False, 'conversation_id': 'dialog'})

    response = ask('Find potential and calculate elastic p + Ca-40 at 150 MeV')
    assert response.status_code == 200
    plan = response.json()['plan']
    assert plan['ready'] and plan['job_id'] is None
    path = f'/api/hub/plans/{plan["id"]}/confirm'
    body = {'conversation_id': 'dialog', 'revision': plan['revision']}
    assert TestClient(app).post(path, json=body).status_code == 403
    assert client.post(path, json=body).json()['job_id'] == 'JOB-confirmed'
    assert client.post('/api/jobs', json={'kind': 'hub_plan', 'payload': {}}).status_code in {403, 422}
    unsupported = ask('Calculate inelastic p + Ca-40 at 150 MeV').json()['plan']
    assert not unsupported['ready'] and not unsupported['steps']
    assert client.post('/api/hub/plans/close', json={'conversation_id': 'dialog'}).status_code == 200
    assert ask('Find potential and calculate elastic p + Ca-40 at 150 MeV').status_code == 422


def test_plan_dataset_access_is_scoped(monkeypatch):
    dataset = {'id': 'confirmed-frame', 'energy_mev': 150, 'energy_frame': 'lab',
               'points': [{'angle_deg': 25, 'value': 1.2}]}
    monkeypatch.setattr(hub_plans, '_find_data', lambda *args: ([(0, -90, dataset)], []))
    owner = TestClient(app)
    plan = owner.post('/api/hub/ask', json={
        'query': 'Find experimental data for elastic p + Ca-40 at 150 MeV',
        'conversation_id': 'dialog', 'use_llm': False,
    }).json()['plan']
    candidate = plan['steps'][0]['output']['selected']
    assert 'points' not in candidate
    path = f'/api/hub/plans/{plan["id"]}/dataset'
    params = {'conversation_id': 'dialog', 'key': candidate['dataset_key']}
    assert owner.get(path, params=params).json() == dataset
    assert owner.get(path, params={**params, 'conversation_id': 'wrong'}).status_code == 404
    assert TestClient(app).get(path, params=params).status_code == 403


def test_amendments_and_series(monkeypatch):
    monkeypatch.setattr(hub_plans, '_potential', lambda *args: ({'v0': 48, 'r0': 1.2}, {'library_id': 12}))
    scope = ('owner', 'series')
    first = hub_plans.prepare(scope, 'Find potential and calculate elastic p + Ca-40 from 130 to 140 MeV step 5', False)
    assert first['energies'] == [130, 135, 140]
    ambiguous = hub_plans.prepare(scope, 'Объёмную часть радиус лучше на 0.4 больше сделать', False)
    assert not ambiguous['ready']
    revised = hub_plans.prepare(scope, 'Increase real r0 by 0.1 fm', False)
    assert revised['ready']
    assert [step['input']['r0'] for step in revised['steps'] if step['action'] == 'calculate'] == pytest.approx([1.3] * 3)
    from app.services import local_llm
    monkeypatch.setattr(local_llm, 'status', lambda: pytest.fail('An energy amendment reached the model.'))
    energy_only = hub_plans.prepare(scope, 'Давай энергию 136 МэВ', True)
    assert energy_only['ready'] and energy_only['actions'] == first['actions']


def test_independent_results_survive_a_failure(monkeypatch):
    class Context:
        def check(self): pass
        def update(self, *args): pass

    def run(action, values):
        if values.get('fail'):
            raise ValueError('Controlled failure')
        return values

    monkeypatch.setattr(hub_plans, '_execute_step', run)
    result = hub_plans.execute({'steps': [
        {'action': 'calculate', 'energy': 136, 'input': {'fail': True}},
        {'action': 'fit', 'energy': 136, 'input': {}},
        {'action': 'calculate', 'energy': 150, 'input': {'energy': 150}},
    ]}, Context())
    assert result['partial']
    assert [step['status'] for step in result['steps']] == ['failed', 'skipped', 'completed']


def test_model_cannot_supply_an_unregistered_action(monkeypatch):
    from app.services import local_llm
    monkeypatch.setattr(local_llm, 'status', lambda: {'configured_model_installed': True})
    monkeypatch.setattr(local_llm, 'generate_json', lambda **kwargs: {
        'actions': ['shell'], 'projectile': 'p', 'target': 'Ca-40',
        'path': 'C:/private', 'confirm': True,
    })
    plan = hub_plans.prepare(('owner', 'injection'), 'Find potential and calculate elastic p + Ca-40 at 150 MeV', True)
    assert plan['job_id'] is None
    assert plan['actions'] == ['potential', 'calculate']


def test_superscript_and_pending_decay_clarification():
    scope = ('owner', 'clarification')
    direct = hub_plans.prepare(scope, 'Альфа распада ²³⁸U', False)
    assert direct['steps'][0]['input']['notation'] == 'U-238'
    assert not hub_plans.prepare(scope, 'Посчитай альфа-распад', False)['ready']
    clarified = hub_plans.prepare(scope, 'Уран 238', False)
    assert clarified['ready'] and clarified['revision'] == 3
    assert clarified['steps'][0]['action'] == 'alpha'
    assert clarified['steps'][0]['input'] == {'notation': 'U-238'}


def test_explicit_actions_survive_model_and_missing_fit_data(monkeypatch):
    from app.services import local_llm
    monkeypatch.setattr(local_llm, 'status', lambda: {'configured_model_installed': True})
    monkeypatch.setattr(local_llm, 'generate_json', lambda **kwargs: {'exclude': ['potential', 'calculate', 'data']})
    monkeypatch.setattr(hub_plans, '_potential', lambda *args: ({'v0': 48}, {'library_id': 12}))
    monkeypatch.setattr(hub_plans, '_find_data', lambda *args: ([], []))
    plan = hub_plans.prepare(('owner', 'compound'), 'Найди экспериментальные данные и подбери оптический потенциал для упругого рассеяния p + Ca-40 при 136 МэВ LAB. Посчитай базовый результат. Если найдёшь подходящие данные, отфитируй.', True)
    assert plan['ready']
    assert [step['action'] for step in plan['steps']] == ['data', 'potential', 'calculate']
    assert any('No compatible fit dataset' in note for note in plan['warnings'])
    catalog = hub_plans.prepare(('owner', 'catalog'), 'Подбери потенциал p + Ca-40 при 136 МэВ. Без расчёта.', False)
    assert not catalog['ready']
    assert [step['action'] for step in catalog['steps']] == ['potential']
    standalone = hub_plans.prepare(('owner', 'omp'), 'Сравни ОМП p + Ca-40 при 136 МэВ. Без отдельного расчёта.', False)
    assert standalone['ready']
    assert [step['action'] for step in standalone['steps']] == ['potential', 'omp_screen']


@pytest.mark.parametrize(('dataset_energy', 'expected'), [
    (30.8, ['data', 'potential', 'calculate']),
    (99.0, ['data', 'potential', 'calculate', 'fit']),
])
def test_colloquial_calculation_and_fit_keep_independent_steps(monkeypatch, dataset_energy, expected):
    from app.services import local_llm
    monkeypatch.setattr(local_llm, 'status', lambda: pytest.fail('Complete request should not need the model'))
    dataset = {'id': 'ni60-data', 'energy_mev': dataset_energy, 'energy_frame': 'lab',
               'angle_frame': 'cm', 'y_unit': 'mb/sr', 'observable': 'absolute_mb_sr',
               'points': [{'angle_deg': angle, 'value': 10.0} for angle in (10, 20, 30, 40)]}
    monkeypatch.setattr(hub_plans, '_find_data', lambda *args, **kwargs: ([(abs(100 - dataset_energy), -90, dataset)], []))
    monkeypatch.setattr(hub_plans, '_potential', lambda *args, **kwargs: ({'v0': 48}, {'library_id': 12}))
    tasks = []
    monkeypatch.setattr(job_queue, 'submit', lambda kind, payload, *args, **kwargs: tasks.extend(payload['steps'])
                        or {'id': 'test-modeling'})
    scope = ('owner', 'colloquial')
    plan = hub_plans.prepare(scope, 'Сделай мне упругое рассеяние p на Ni60 при около 100 МэВ. '
                             'Найди данные, подбери потенциал, сделай фиттирование', True)
    assert plan['target'] == 'Ni-60'
    assert plan['ready'], plan['issues']
    assert [step['action'] for step in plan['steps']] == expected
    assert plan['steps'][2]['input']['energy_mev'] == 100
    if dataset_energy < 98:
        assert plan['skipped_steps'] == [{'action': 'fit', 'energy': 100, 'reason': 'no_fit_data'}]
        assert not plan['steps'][2]['input']['dataset_frame_id']
    else:
        assert plan['steps'][3]['input']['energy_mev'] == dataset_energy
        assert plan['skipped_steps'] == []
    assert tasks == []
    hub_plans.confirm(scope, plan['id'], plan['revision'])
    assert [step['action'] for step in tasks] == expected[2:]
    assert not tasks[0]['input'].get('experimental_points')


def test_modeling_colloquial_with_fit_prohibition_and_implicit_omp(monkeypatch):
    monkeypatch.setattr(hub_plans, '_potential', lambda *args, **kwargs: ({'v0': 48}, {'library_id': 12}))
    plan = hub_plans.prepare(('owner', 'colloquial-theory'),
        'Сделай моделирование упругого рассеяния p + Ni-60 при 100 МэВ без фитирования', False)
    assert plan['ready'], plan['issues']
    assert [step['action'] for step in plan['steps']] == ['potential', 'calculate']


def test_interpret_only_and_explicit_pause_are_distinct(monkeypatch):
    monkeypatch.setattr(hub_plans, '_find_data', lambda *args, **kw: pytest.fail('Unexpected search'))
    monkeypatch.setattr(hub_plans, '_potential', lambda *args, **kw: pytest.fail('Unexpected OMP lookup'))
    preview = hub_plans.prepare(('owner', 'parse'),
        'Только разбери запрос: найди данные и посчитай p + Ca-40 при 136 МэВ LAB.', False)
    assert preview['options']['interpret_only'] and not preview['ready']
    assert preview['target'] == 'Ca-40' and preview['energies'] == [136]
    assert preview['steps'] == []
    parsed = hub_plans._parse(
        'Найди только локальные данные p + Ca-40 при 136 МэВ LAB. Остановись после поиска ОМП.', False)
    assert parsed.data_source == 'local' and parsed.pause_after == 'global_omp'


def test_plan_conditions_and_skipped_fit_are_structured_per_branch(monkeypatch):
    monkeypatch.setattr(hub_plans, '_find_data', lambda *args, **kwargs: ([], []))
    monkeypatch.setattr(hub_plans, '_potential', lambda *args, **kwargs: ({'v0': 48, 'r0': 1.2}, {'id': 'test-omp'}))
    plan = hub_plans.prepare(('owner', 'diagram'),
        'Find a potential and calculate elastic p + Ca-40 at 40 MeV. Find data and fit if available; '
        'Find a potential and calculate elastic p + Ca-40 at 45 MeV CM', False)
    assert plan['ready'], plan['issues']
    assert [(row['frame'], row['frame_proposed']) for row in plan['branches']] == [('lab', True), ('cm', False)]
    assert plan['skipped_steps'] == [{'action': 'fit', 'energy': 40, 'reason': 'no_fit_data', 'branch': 1}]
    assert not any(step['action'] == 'fit' for step in plan['steps'])


def test_local_observable_restriction_never_queries_exfor(monkeypatch):
    from app.services import exfor, kb_store
    common = {'projectile': 'p', 'target': 'Ca-40', 'reaction_type': 'elastic',
              'energy_mev': 135, 'energy_frame': 'lab', 'points': [{'angle_deg': 10, 'value': 1}]}
    monkeypatch.setattr(kb_store, 'read_dataset_frames', lambda _: [
        {**common, 'id': 'absolute', 'observable': 'absolute_mb_sr'},
        {**common, 'id': 'ratio', 'observable': 'ratio_to_rutherford'},
    ])
    monkeypatch.setattr(exfor.ExforClient, 'search_angular_distribution', lambda *a, **kw: pytest.fail('Unexpected EXFOR query'))
    rows, _ = hub_plans._find_data('p', 'Ca-40', 136, 'lab', 'elastic', source='local', observable='rutherford')
    assert [row[2]['id'] for row in rows] == ['ratio']


def test_continue_after_completed_fit_reuses_saved_artifacts(monkeypatch):
    from app.services import adaptive_optical_workflow as workflow

    inputs = {'projectile': 'p', 'target': 'Ca-40', 'energy_mev': 135, 'solver_mode': 'fast'}
    saved = {'workflow_id': 'WF-test', 'inputs': inputs, 'revision': 1, 'status': 'paused',
             'current_stage': 'fit', 'paused_after': 'fit', 'execution_trace': [],
             'artifacts': {'experiment': {'dataset': None}, 'global_omp': {},
                           'baseline': {'selected': {'calculation': {'input': inputs}, 'parameters': {}}},
                           'fit': {'trials': [], 'accepted': None}}}
    monkeypatch.setattr(workflow, 'load_workflow', lambda _: saved)
    monkeypatch.setattr(workflow, 'save_workflow', lambda _: None)
    monkeypatch.setattr(workflow, '_baseline', lambda *a, **kw: pytest.fail('Saved baseline was recalculated'))
    result = workflow.run_adaptive_optical_workflow(
        **inputs, workflow_id='WF-test', resume=True, confirmed=workflow.ConfirmedOpticalInputs(None, resumable=True))
    assert result['status'] == 'completed'
    assert result['workflow_id'] == 'WF-test'
    assert result['last_resume']['reused_stages'] == ['experiment', 'global_omp', 'baseline', 'fit']


def test_read_only_results_do_not_require_jobs(monkeypatch):
    monkeypatch.setattr(job_queue, 'submit', lambda *a, **kw: pytest.fail('read-only request queued'))
    client = TestClient(app)
    cases = [
        ('Посчитай Q-value для p + Ca-40 -> p + Ca-40.', 'q_value', 'q_value_mev'),
        ('Посчитай Q-value упругого рассеяния p + Ca-40 -> p + Ca-40.', 'q_value', 'q_value_mev'),
        ('Посчитай кинематику для p + Ca-40 -> p + Ca-40 при 136 МэВ.', 'kinematics', 'beam_energy_mev'),
        ('Найди каналы реакции для p + Ca-40 при 136 МэВ.', 'channels', 'channels'),
        ('Сделай оценку слияния C-12 + C-12.', 'fusion', 'coulomb_barrier_mev'),
    ]
    for query, action, field in cases:
        plan = client.post('/api/hub/ask', json={'query': query, 'use_llm': False}).json()['plan']
        output = plan['steps'][0]['output']
        assert plan['steps'][0]['action'] == action and output['ok'] and field in output
        assert not plan['ready']


def test_chat_reaction_revision_rebuilds_search_and_waits_for_confirmation(monkeypatch):
    searched = []
    screened = []

    def search(projectile, target, energy, frame, channel):
        searched.append((projectile, target, energy, frame, channel))
        return [], []

    def potential(projectile, target, energy):
        screened.append((projectile, target, energy))
        return {'v0': 48}, {'name': target}

    monkeypatch.setattr(hub_plans, '_find_data', search)
    monkeypatch.setattr(hub_plans, '_potential', potential)
    monkeypatch.setattr(job_queue, 'submit', lambda *a, **kw: pytest.fail('An update must not run a calculation.'))
    client = TestClient(app)
    def ask(query):
        response = client.post('/api/hub/ask', json={'query': query, 'use_llm': False, 'conversation_id': 'edit'})
        assert response.status_code == 200, response.text
        return response.json()

    first = ask('Сделай мне упругое рассеяние H1 на He56 при 30.3 МэВ. Найди данные, подбери потенциал, сделай фиттирование.')['plan']
    second = ask('H1 на Fe56')['plan']
    assert (second['revision'], second['projectile'], second['target'], second['frame']) == (2, 'p', 'Fe-56', 'lab')
    assert second['energies'] == first['energies'] == [30.3]
    assert second['actions'] == first['actions']
    assert second['ready'] and second['job_id'] is None
    assert second['skipped_steps'][0]['action'] == 'fit'
    assert [item[1] for item in searched] == [first['target'], 'Fe-56']
    assert [item[1] for item in screened] == [first['target'], 'Fe-56']
    assert 'plan' not in ask('Какие свойства у H1 и Fe56?')

    fields = dict(conversation_id='edit', revision=2, projectile='H1', target='Ni60',
                  channel='elastic', energies=[30.8], frame='lab')
    url = f"/api/hub/plans/{second['id']}/reaction"
    stranger = TestClient(app)
    assert stranger.post(url, json=fields).status_code == 403
    assert client.post(url, json={**fields, 'target': 'not-a-nuclide'}).status_code == 409
    assert client.post(url, json={**fields, 'energies': [-1]}).status_code == 422
    response = client.post(url, json=fields)
    assert response.status_code == 200, response.text
    third = response.json()['plan']
    assert (third['revision'], third['target'], third['energies'], third['job_id']) == (3, 'Ni-60', [30.8], None)
    assert third['actions'] == first['actions']
    assert searched[-1] == ('p', 'Ni-60', 30.8, 'lab', 'elastic')
    assert client.post(url, json=fields).status_code == 409
    assert client.post(f"/api/hub/plans/{second['id']}/confirm",
                       json={'conversation_id': 'edit', 'revision': 2}).status_code == 409
