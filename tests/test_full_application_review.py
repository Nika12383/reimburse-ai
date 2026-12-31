"""Read-only review tests. Real HTTP handlers, Jinja, SQLite, Argon2; mocked Ollama."""
import io
import json
import os
import re
import secrets
from concurrent.futures import ThreadPoolExecutor
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
import database
import repository as repo

@pytest.fixture(scope="session", autouse=True)
def app_context(tmp_path_factory):
    """Initialize the application only after redirecting its database to a temporary path."""
    global api, auth, claim_service, ollama
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("REIMBURSE_SESSION_SECRET", "temporary-test-secret-not-for-deployment")
        patch.setenv("OLLAMA_HOST", "http://127.0.0.1:11434")
        for key in ("ALL_PROXY", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "http_proxy", "https_proxy"):
            patch.delenv(key, raising=False)
        patch.setattr(database, "DB_PATH", tmp_path_factory.mktemp("application") / "test.db")
        import api
        import auth
        import claim_service
        import ollama
        yield

PASSWORD = 'Test-only-passphrase!'
DATE = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()

@pytest.fixture(scope='session')
def seed(tmp_path_factory, app_context):
    db = tmp_path_factory.mktemp('seed') / 'test.db'
    old = database.DB_PATH
    database.DB_PATH = db
    try:
        database.init_db()
        users = {}
        for name,email in [('Treasurer One','admin@example.test'),('Member One','member@example.test'),('Member Two','member2@example.test'),('Treasurer Other','other@example.test')]:
            users[email] = repo.create_user(name,email)
            auth.set_password(email,PASSWORD)
        c = repo.create_club('Test Club',users['admin@example.test'])
        d = repo.create_club('Other Club',users['other@example.test'])
        for email in ('member@example.test','member2@example.test'):
            repo.add_member(users[email],c)
        return db,c,d,users
    finally:
        database.DB_PATH = old

@pytest.fixture
def env(tmp_path,monkeypatch,seed):
    db,c,d,users = seed
    newdb=tmp_path/'test.db'; shutil.copyfile(db,newdb)
    monkeypatch.setattr(database,'DB_PATH',newdb)
    monkeypatch.setattr(api,'BASE_DIR',tmp_path)
    monkeypatch.setattr(claim_service,'BASE_DIR',tmp_path)
    monkeypatch.setattr(claim_service,'UPLOAD_DIR',tmp_path/'uploads')
    state={'calls':[], 'mode':'ok', 'vision_paths':[], 'claim_date_text':DATE, 'receipt_date_text':DATE}
    def fake_chat(**kwargs):
        state['calls'].append(kwargs['model'])
        if kwargs['model']=='qwen3-vl:2b-instruct':
            if state['mode'] in ('receipt_failure', 'both_failure'): raise ConnectionError('mock vision outage')
            path=kwargs['messages'][-1]['images'][0]
            assert Path(path).is_file()
            state['vision_paths'].append(Path(path))
            content = json.dumps({
                'document_type': 'itemized_receipt',
                'merchant_text': 'MOCK STORE',
                'date_text': state['receipt_date_text'],
                'currency_text': 'CAD',
                'transaction_count': None,
                'subtotal': {'label': 'Subtotal', 'value': '50.00'},
                'tax': {'label': 'Tax', 'value': '0.00'},
                'total': {'label': 'Total', 'value': '50.00'},
                'total_candidates': [{'label': 'Total', 'value': '50.00'}],
                'items': [{'description': 'Markers', 'quantity_text': '1', 'amount_text': '50.00'}]
            })
        elif 'format' in kwargs:
            if state['mode'] in ('text_failure', 'both_failure'): raise ConnectionError('mock outage')
            if state['mode']=='bad_json': return SimpleNamespace(message=SimpleNamespace(content='invalid JSON'))
            description=kwargs['messages'][-1]['content']
            content=json.dumps({'request_id':'forged-id','claimant_name':'Forged Name','amount':80. if '80 CAD' in description else 50.,'currency':'CAD','expense_date':state['claim_date_text'],'submission_date':'2000-01-01','category':'supplies','purpose':'Markers for workshop','receipt_type':'itemized'})
        else:
            raise AssertionError('Unexpected AI follow-up call')
        return SimpleNamespace(message=SimpleNamespace(content=content))
    monkeypatch.setattr(ollama,'chat',fake_chat)
    return SimpleNamespace(c=c,d=d,users=users,state=state,db=newdb)

def token(client,path='/login'):
    response=client.get(path)
    assert response.status_code==200,response.text
    return re.search(r'name="csrf_token"\s+value="([^"]+)"',response.text).group(1)

def signin(email='member@example.test'):
    client=TestClient(api.app)
    response=client.post('/login',data={'email':email,'password':PASSWORD,'csrf_token':token(client)},follow_redirects=False)
    assert response.status_code==303,response.text
    return client

def png():
    out=io.BytesIO(); Image.new('RGB',(100,80),'white').save(out,'PNG'); return out.getvalue()

def form_tokens(client, env):
    page = client.get(f'/clubs/{env.c}/member')
    assert page.status_code == 200
    return tuple(
        re.search(r'name="' + name + r'"\s+value="([^"]+)"', page.text).group(1)
        for name in ('csrf_token', 'submission_key')
    )

def submit(client,env,description='50 CAD for markers',receipt=True,csrf=None,key=None):
    if csrf is None or key is None:
        actual_csrf, actual_key = form_tokens(client, env)
        if csrf is None: csrf = actual_csrf
        if key is None: key = actual_key
    if description.strip() and len(description) <= 2900 and env.state['claim_date_text']:
        description += " on " + env.state['claim_date_text']
    data={'description':description,'csrf_token':csrf,'submission_key':key}
    files={'receipt':('receipt.png',png(),'image/png')} if receipt else None
    return client.post(f'/clubs/{env.c}/claims',data=data,files=files,follow_redirects=False)

def claims(env): return repo.get_club_claims(env.c)

def decision(client,env,id,value='approved',csrf=None):
    if csrf is None: csrf=token(client,'/dashboard')
    return client.post(f'/clubs/{env.c}/claims/{id}/decision',data={'decision':value,'csrf_token':csrf},follow_redirects=False)

def test_health_and_guest_redirect(env):
    c=TestClient(api.app)
    assert c.get('/health').json()=={'status':'healthy'}
    assert c.get('/dashboard',follow_redirects=False).status_code==303
    assert c.get(f'/clubs/{env.c}/admin').status_code==401

def test_bad_password_and_unknown_account(env):
    c=TestClient(api.app)
    for email in ['member@example.test','nonexistent@example.test']:
        r=c.post('/login',data={'email':email,'password':'wrong','csrf_token':token(c)},follow_redirects=False)
        assert r.status_code==200
        assert 'Incorrect email or password' in r.text
        assert c.get('/dashboard',follow_redirects=False).status_code==303

def test_failed_login_preserves_email(env):
    c=TestClient(api.app)
    r=c.post('/login',data={'email':'member@example.test','password':'wrong','csrf_token':token(c)})
    assert re.search(r'name="email"[^>]*value="member@example.test"',r.text), 'Email input is not repopulated'

def test_password_is_hashed(env):
    with database.get_connection() as cn:
        h=cn.execute('SELECT password_hash FROM users WHERE email=?',('member@example.test',)).fetchone()[0]
    assert h.startswith('$argon2') and PASSWORD not in h
    assert auth.authenticate_user('member@example.test',PASSWORD)['name']=='Member One'

def test_csrf_login_and_logout(env):
    guest=TestClient(api.app)
    assert guest.post('/login',data={'email':'member@example.test','password':PASSWORD,'csrf_token':'bad'}).status_code==403
    c=signin()
    t=token(c,'/dashboard')
    assert c.post('/logout',data={'csrf_token':'bad'}).status_code==403
    assert c.post('/logout',data={'csrf_token':t},follow_redirects=False).status_code==303
    assert c.get(f'/clubs/{env.c}/member').status_code==401

def test_roles_and_cross_club_isolation(env):
    member=signin(); admin=signin('admin@example.test'); other=signin('other@example.test')
    assert member.get(f'/clubs/{env.c}/admin').status_code==403
    assert admin.get(f'/clubs/{env.c}/member').status_code==403
    assert other.get(f'/clubs/{env.c}/admin').status_code==403
    assert member.get(f'/clubs/{env.d}/member').status_code==403
    assert member.post(f'/clubs/{env.c}/claims/1/decision',data={'decision':'approved','csrf_token':token(member,'/dashboard')}).status_code==403
    assert not env.state['calls']

def test_valid_submission_receipt_and_trusted_fields(env):
    c=signin(); r=submit(c,env)
    assert r.status_code==303,r.text
    claim=claims(env)[0]; assert claim['status']=='pending_review'
    rev=repo.get_claim_reviews(claim['id'])[0]; req=rev['review_result']['extracted_request']
    assert req['claimant_name']=='Member One' and req['request_id']==str(claim['id'])
    assert req['submission_date']==claim['submitted_at'].split()[0]
    assert 'Dear Member One,' in rev['draft_followup']
    assert 'Forged Name' not in rev['draft_followup']
    doc=repo.get_claim_documents(claim['id'],env.c)[0]
    assert doc['extracted_data']['total']==50.
    assert (api.BASE_DIR/doc['file_path']).read_bytes()==png()
    assert env.state['calls']==['qwen3:4b','qwen3-vl:2b-instruct']
    assert 'Automated checks passed' in c.get(f'/clubs/{env.c}/member').text

def test_second_member_and_claim_privacy(env):
    first=signin(); second=signin('member2@example.test')
    assert submit(first,env,'50 CAD PRIVATE FIRST').status_code==303
    assert submit(second,env,'50 CAD PRIVATE SECOND').status_code==303
    assert 'PRIVATE FIRST' not in second.get(f'/clubs/{env.c}/member').text
    assert 'PRIVATE SECOND' not in first.get(f'/clubs/{env.c}/member').text
    assert 'Dear Member Two,' in repo.get_claim_reviews(claims(env)[0]['id'])[0]['draft_followup']
    admin=signin('admin@example.test')
    r=admin.get(f'/clubs/{env.c}/admin'); assert r.status_code==200
    assert 'PRIVATE FIRST' in r.text and 'PRIVATE SECOND' in r.text
    assert 'Dear Member One,' in r.text and 'Dear Member Two,' in r.text

def test_receipt_authorization_and_content(env):
    member=signin(); assert submit(member,env).status_code==303
    doc=repo.get_claim_documents(claims(env)[0]['id'],env.c)[0]
    p=f'/clubs/{env.c}/documents/{doc["id"]}'
    assert member.get(p).status_code==403
    admin=signin('admin@example.test'); r=admin.get(p)
    assert r.status_code==200 and r.content==png()
    assert r.headers['content-type']=='image/png'
    other=signin('other@example.test')
    assert other.get(f'/clubs/{env.d}/documents/{doc["id"]}').status_code==404
    assert other.get(p).status_code==403

def test_mismatch_rejection_and_finality(env):
    member=signin(); assert submit(member,env,'80 CAD for markers').status_code==303
    claim=claims(env)[0]; rev=repo.get_claim_reviews(claim['id'])[0]['review_result']['review']
    assert rev['status']=='Needs human judgment' and rev['issues'][0]['rule_id']=='R06'
    assert env.state['calls']==['qwen3:4b','qwen3-vl:2b-instruct']
    draft=repo.get_claim_reviews(claim['id'])[0]['draft_followup']
    assert 'Dear Member One,' in draft and rev['issues'][0]['message'] in draft
    admin=signin('admin@example.test'); page=admin.get(f'/clubs/{env.c}/admin')
    assert 'Expense amount mismatch' in page.text
    assert decision(admin,env,claim['id'],'rejected').status_code==303
    assert 'Your claim has been rejected' in member.get(f'/clubs/{env.c}/member').text
    assert decision(admin,env,claim['id'],'approved').status_code==409

def test_human_approval_and_csrf(env):
    member=signin(); assert submit(member,env).status_code==303
    claim=claims(env)[0]; admin=signin('admin@example.test')
    assert decision(admin,env,claim['id'],csrf='bad').status_code==403
    assert repo.get_claim(claim['id'])['status']=='pending_review'
    assert decision(admin,env,claim['id']).status_code==303
    assert repo.get_claim(claim['id'])['status']=='approved'
    assert 'Your claim has been approved' in member.get(f'/clubs/{env.c}/member').text

def test_missing_receipt_cannot_be_approved(env):
    member=signin(); assert submit(member,env,receipt=False).status_code==303
    claim=claims(env)[0]; assert claim['status']=='needs_information'
    assert 'An itemized receipt is required' in member.get(f'/clubs/{env.c}/member').text
    admin=signin('admin@example.test'); assert decision(admin,env,claim['id']).status_code==409

def test_invalid_upload_and_description(env):
    member=signin(); t=token(member,f'/clubs/{env.c}/member')
    r=member.post(f'/clubs/{env.c}/claims',data={'description':'50 CAD','csrf_token':t,'submission_key':secrets.token_urlsafe(32)},files={'receipt':('fake.png',b'not an image','image/png')})
    assert r.status_code==400
    assert submit(member,env,' ',csrf=t).status_code==400
    assert submit(member,env,'a'*3001,csrf=t).status_code==400
    assert not claims(env) and not env.state['calls']

def test_oversized_upload(env):
    member=signin(); t=token(member,f'/clubs/{env.c}/member')
    r=member.post(f'/clubs/{env.c}/claims',data={'description':'50 CAD','csrf_token':t,'submission_key':secrets.token_urlsafe(32)},files={'receipt':('big.png',b'x'*(10*1024*1024+1),'image/png')})
    assert r.status_code==413 and not claims(env)

def test_claim_csrf(env):
    assert submit(signin(),env,csrf='bad').status_code==403
    assert not claims(env)

@pytest.mark.parametrize('mode',['text_failure','bad_json','receipt_failure','both_failure'])
def test_ai_failure_modes(env,mode):
    env.state['mode']=mode
    member=signin()
    assert submit(member,env).status_code==303
    claim=claims(env)[0]
    review=repo.get_claim_reviews(claim['id'])[0]
    result=review['review_result']['review']
    assert repo.get_claim_documents(claim['id'],env.c)
    assert claim['status']=='pending_review'
    if mode in ('text_failure','bad_json','both_failure'):
        assert result['error_type']
        if mode != 'both_failure':
            assert repo.get_claim_documents(claim['id'],env.c)[0]['extracted_data']['total']==50.
    if mode in ('receipt_failure','both_failure'):
        assert result['receipt_error_type']
    assert env.state['calls']==['qwen3:4b','qwen3-vl:2b-instruct']
    assert 'Dear Member One,' in review['draft_followup']
    assert all(issue['message'] in review['draft_followup'] for issue in result['issues'])
    assert 'No payment decision has been made.' in review['draft_followup']
    page=signin('admin@example.test').get(f'/clubs/{env.c}/admin')
    assert page.status_code==200
    assert 'Automated follow-up draft' in page.text


def test_replayed_submission_should_not_create_duplicate(env):
    member=signin(); t,key=form_tokens(member,env)
    assert submit(member,env,csrf=t,key=key).status_code==303
    assert submit(member,env,csrf=t,key=key).status_code==303
    assert len(claims(env))==1
    assert len(env.state['calls']) == 2
    # A new form is a new intentional submission, even for identical content.
    assert submit(member,env).status_code==303
    assert len(claims(env))==2

def test_cross_club_decision_denied(env):
    member=signin(); assert submit(member,env).status_code==303
    id=claims(env)[0]['id']; other=signin('other@example.test')
    r=other.post(f'/clubs/{env.d}/claims/{id}/decision',data={'decision':'approved','csrf_token':token(other,'/dashboard')},follow_redirects=False)
    assert r.status_code==409 and repo.get_claim(id)['status']=='pending_review'

def test_migrate_old_database(tmp_path,monkeypatch):
    path=tmp_path/'old.db'; monkeypatch.setattr(database,'DB_PATH',path)
    with sqlite3.connect(path) as cn:
        cn.execute('CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL COLLATE NOCASE UNIQUE, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
        cn.execute("INSERT INTO users(name,email) VALUES ('Original','old@example.test')")
    database.init_db(); database.init_db()
    with database.get_connection() as cn:
        assert cn.execute('SELECT name,password_hash FROM users').fetchone()['name']=='Original'
        assert len(cn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall())==6

def test_model_failure_without_receipt_cannot_be_approved(env):
    env.state['mode']='text_failure'
    member=signin(); assert submit(member,env,receipt=False).status_code==303
    claim=claims(env)[0]
    assert not repo.get_claim_documents(claim['id'],env.c)
    admin=signin('admin@example.test')
    assert decision(admin,env,claim['id']).status_code==409, 'Extraction outage bypassed mandatory receipt rule'

def test_admin_cannot_approve_own_claim(env):
    id=repo.create_claim(env.users['admin@example.test'],env.c,'50 CAD self')
    with database.get_connection() as cn:
        cn.execute("UPDATE claims SET status='pending_review' WHERE id=?",(id,))
    admin=signin('admin@example.test')
    assert decision(admin,env,id).status_code==409

def test_concurrent_submission_key(env):
    key = secrets.token_urlsafe(32)
    def create(_):
        return repo.create_claim_once(env.users['member@example.test'], env.c, 'same form', key)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(create, range(4)))
    assert len({result[0] for result in results}) == 1
    assert sum(result[1] for result in results) == 1


def test_document_is_committed_before_ai_runs(env, monkeypatch):
    original_chat = ollama.chat
    def check_saved(**kwargs):
        claim = claims(env)[0]
        docs = repo.get_claim_documents(claim['id'], env.c)
        assert len(docs) == 1
        assert (api.BASE_DIR / docs[0]['file_path']).read_bytes() == png()
        return original_chat(**kwargs)
    monkeypatch.setattr(ollama, 'chat', check_saved)
    assert submit(signin(), env).status_code == 303
    assert len(repo.get_claim_documents(claims(env)[0]['id'], env.c)) == 1


def test_missing_receipt_approval_guard(env):
    claim_id = repo.create_claim(env.users['member@example.test'], env.c, 'no receipt')
    with database.get_connection() as cn:
        cn.execute("UPDATE claims SET status='pending_review' WHERE id=?", (claim_id,))
    assert decision(signin('admin@example.test'), env, claim_id).status_code == 409


def test_unexpected_review_failure_does_not_delete_original(env, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError('unexpected review failure')
    monkeypatch.setattr(claim_service, 'review_text_details', fail)
    with pytest.raises(RuntimeError):
        submit(signin(), env)
    claim = claims(env)[0]
    assert claim['status'] == 'submitted'
    docs = repo.get_claim_documents(claim['id'], env.c)
    assert len(docs) == 1
    admin = signin('admin@example.test')
    response = admin.get(f'/clubs/{env.c}/documents/{docs[0]["id"]}')
    assert response.status_code == 200 and response.content == png()


def test_text_failure_without_receipt_is_missing_information(env):
    env.state['mode'] = 'text_failure'
    assert submit(signin(), env, receipt=False).status_code == 303
    claim = claims(env)[0]
    assert claim['status'] == 'needs_information'
    issues = repo.get_claim_reviews(claim['id'])[0]['review_result']['review']['issues']
    assert any(issue['rule_id'] == 'R02' for issue in issues)


def test_submission_key_migration_preserves_existing_claim(env):
    claim_id = repo.create_claim(env.users['member@example.test'], env.c, 'old claim')
    with database.get_connection() as cn:
        cn.execute('DROP INDEX unique_claim_submission')
        cn.execute('ALTER TABLE claims DROP COLUMN submission_key')
    database.init_db()
    database.init_db()
    original = repo.get_claim(claim_id)
    assert original['description'] == 'old claim'
    assert original['submission_key'] is None
    new_id, created = repo.create_claim_once(
        env.users['member@example.test'], env.c, 'new claim', secrets.token_urlsafe(32)
    )
    assert created and new_id != claim_id


def test_production_settings_override_benchmark_environment(env, monkeypatch):
    monkeypatch.setenv("REIMBURSE_DATE_ORDER", "DMY")
    monkeypatch.setenv("REIMBURSE_PREPROCESS", "0")
    monkeypatch.setenv("REIMBURSE_VISION_MODEL", "benchmark-only-model")
    env.state["receipt_date_text"] = "05/04/2026"
    env.state["claim_date_text"] = "2026-05-06"
    assert submit(signin(), env).status_code == 303
    claim = claims(env)[0]
    doc = repo.get_claim_documents(claim["id"], env.c)[0]
    assert doc["extracted_data"]["date"] is None
    assert claim["status"] == "pending_review"
    result = repo.get_claim_reviews(claim["id"])[0]["review_result"]["review"]
    assert result["status"] == "Needs human judgment"
    assert any(issue["rule_id"] == "R06" and "Expense date mismatch" in issue["message"]
               for issue in result["issues"])
    original = api.BASE_DIR / doc["file_path"]
    assert original.read_bytes() == png()
    assert len(env.state["vision_paths"]) == 1
    prepared = env.state["vision_paths"][0]
    assert prepared != original and not prepared.exists()


@pytest.mark.parametrize("claim_text, receipt_text, expected", [
    ("05-04-2026", "04/05/2026", "2026-05-04"),
    ("04/05/2026", "05-04-2026", "2026-04-05"),
    ("2026-05-04", "04/05/2026", "2026-05-04"),
])
def test_compatible_ambiguous_date_visible_to_treasurer(env, claim_text, receipt_text, expected):
    env.state["claim_date_text"] = claim_text
    env.state["receipt_date_text"] = receipt_text
    member = signin()
    assert submit(member, env).status_code == 303
    claim = claims(env)[0]
    review_data = repo.get_claim_reviews(claim["id"])[0]["review_result"]
    assert review_data["extracted_request"]["expense_date"] == expected
    doc = repo.get_claim_documents(claim["id"], env.c)[0]["extracted_data"]
    assert doc["date"] is None
    assert doc["date_text"] == receipt_text
    assert doc["date_candidates"] == ["2026-04-05", "2026-05-04"]
    issues = review_data["review"]["issues"]
    assert any("Expense date is compatible" in issue["message"] for issue in issues)
    assert not any("Expense date mismatch" in issue["message"] for issue in issues)
    assert claim["status"] == "pending_review"
    admin = signin("admin@example.test")
    page = admin.get(f"/clubs/{env.c}/admin")
    assert page.status_code == 200
    assert "Expense date is compatible" in page.text and receipt_text in page.text
    assert "Ambiguous" in page.text
    assert decision(admin, env, claim["id"]).status_code == 303
    assert repo.get_claim(claim["id"])["status"] == "approved"


def test_claim_date_normalization_does_not_use_receipt_or_benchmark(env, monkeypatch):
    from llm import normalize_claim_date
    monkeypatch.setenv("REIMBURSE_DATE_ORDER", "DMY")
    assert normalize_claim_date("05/04/2026", "Pizza on 05/04/2026") == "2026-05-04"
    assert normalize_claim_date("05/04/2026", "Pizza on 05/04/2026 (DD/MM/YYYY)") == "2026-04-05"
    assert normalize_claim_date("May 4, 2026", "Pizza on May 4, 2026") == "2026-05-04"
    assert normalize_claim_date("20/12/2026", "Pizza on 20/12/2026") == "2026-12-20"
    assert normalize_claim_date("05/04/2026", "Pizza on 2026-04-05") is None
    assert normalize_claim_date("31/02/2026", "Pizza on 31/02/2026") is None
    assert normalize_claim_date("05/04/26", "Pizza on 05/04/26") is None
    assert normalize_claim_date("05/04/2026", "Pizza on 05/04/2026 (DMY and MDY)") is None
