"""Release regressions: real local database and UI, deterministic mocked Gemini only."""
import concurrent.futures
import io
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from unittest.mock import Mock

import pytest
from pypdf import PdfReader
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph
from streamlit.testing.v1 import AppTest

import ai_engine
import authentication
import database
import diagnosis
import pdf_report
import pricing
import product_database
from product_localization import localize_product
from report_fixtures import photo, raw, report

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / 'app.py')

def app():
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    return at


def click(at,key):
    at.button(key=key).click().run()
    assert not at.exception, at.exception


def html(at):
    return ' '.join(str(getattr(h,'proto','')) for h in at.get('html'))


def fixture_ai(monkeypatch, lang='en'):
    monkeypatch.setattr(ai_engine,'is_configured',lambda: True)
    mock = Mock(return_value=(json.dumps(raw(lang)), 'test-only'))
    monkeypatch.setattr(ai_engine,'_call',mock)
    return mock


def upload(at):
    data=photo()
    at.session_state['scan_store']=[('fixture',data,ai_engine.make_thumb(data))]
    at.run()


def signup(at, username='release_user',email='release@example.com'):
    click(at,'menu_settings')
    for key,value in [('su_user',username),('su_email',email),('su_name','Test User'),('su_pw','ReleasePass123!')]:
        at.text_input(key=key).set_value(value)
    click(at,'btn_signup')
    return dict(at.session_state['user'])


def test_guest_photo_diagnosis_without_signup(monkeypatch):
    fixture_ai(monkeypatch)
    at=app();upload(at);click(at,'go_scan')
    assert at.session_state['user'] is None
    assert at.session_state['scan'][0]['d']['reason']==raw()['reason']
    assert len(at.session_state['history'])==1
    with database.connect() as conn:
        assert conn.execute('SELECT COUNT(*) FROM diagnoses').fetchone()[0]==0


def test_save_is_optional_and_persists_after_new_session_and_login(monkeypatch):
    fixture_ai(monkeypatch)
    at=app();user=signup(at);click(at,'navbtn_home');upload(at);click(at,'go_scan')
    assert database.list_diagnoses(user['id'])==[]
    click(at,'save_report')
    assert len(database.list_diagnoses(user['id']))==1
    click(at,'navbtn_history')
    assert raw()['reason'] in html(at)
    # Fresh session stands in for a browser refresh: sign in again and read from disk.
    fresh=app();click(fresh,'menu_settings')
    fresh.text_input(key='li_id').set_value('release_user')
    fresh.text_input(key='li_pw').set_value('ReleasePass123!')
    click(fresh,'btn_login');click(fresh,'navbtn_history')
    assert raw()['reason'] in html(fresh)
    click(fresh,'menu_settings');click(fresh,'btn_logout')
    fresh.text_input(key='li_id').set_value('release_user')
    fresh.text_input(key='li_pw').set_value('ReleasePass123!')
    click(fresh,'btn_login');click(fresh,'navbtn_history')
    assert raw()['reason'] in html(fresh)


def test_second_users_ui_history_is_private(monkeypatch):
    fixture_ai(monkeypatch)
    at=app();first=signup(at);click(at,'navbtn_home');upload(at);click(at,'go_scan');click(at,'save_report')
    click(at,'menu_settings');click(at,'btn_logout')
    assert at.session_state['history']==[]
    assert 'scan_store' not in at.session_state or not at.session_state['scan_store']
    second=signup(at,'second_user','second@example.com')
    click(at,'navbtn_history')
    assert raw()['reason'] not in html(at)
    first_report=database.list_diagnoses(first['id'])[0]
    assert database.get_diagnosis(first_report['id'],second['id']) is None


def test_ai_failure_preserves_photo_and_note(monkeypatch):
    monkeypatch.setattr(ai_engine,'is_configured',lambda: True)
    monkeypatch.setattr(ai_engine,'_call',Mock(side_effect=ai_engine.AIUnavailable('busy')))
    at=app();upload(at);at.text_area(key='note').set_value('Visible wall damage after rain.');click(at,'go_scan')
    assert at.session_state['scan_store'][0][1]==photo()
    assert at.text_area(key='note').value=='Visible wall damage after rain.'
    assert 'scan' not in at.session_state


def test_all_available_diagnosis_entries_are_retained():
    data=raw()
    for key in ['visible_observations','probable_causes','risks_if_ignored','safety_precautions','questions','recommended_fixes']:
        data[key]=[f'{key} item {i}' for i in range(17)]
    result=ai_engine.normalize_diagnosis(data,{'R01','R07'})
    for key in ['visible_observations','probable_causes','risks_if_ignored','safety_precautions','questions','recommended_fixes']:
        assert result[key]==data[key]


def test_string_false_does_not_enable_diy_or_wall_identification():
    result=ai_engine.normalize_diagnosis({'is_wall_photo':'false','diy_ok':'false'},set())
    assert result['is_wall_photo'] is False
    assert result['diy_ok'] is False


def test_truncated_provider_response_is_retried(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(ai_engine,'get_api_key',lambda:'test-only-not-a-real-key')
    responses=[SimpleNamespace(text='{"reason":"truncated',candidates=[SimpleNamespace(finish_reason='MAX_TOKENS')]),
               SimpleNamespace(text=json.dumps(raw()),candidates=[SimpleNamespace(finish_reason='STOP')])]
    models=Mock();models.generate_content.side_effect=responses
    monkeypatch.setattr(ai_engine,'_client',lambda key:SimpleNamespace(models=models))
    text,_=ai_engine._call(['test'])
    assert json.loads(text)['reason']==raw()['reason']
    assert models.generate_content.call_count==2
    assert models.generate_content.call_args.kwargs['config'].max_output_tokens==16384


def test_profile_and_password_controls_work():
    at=app();user=signup(at)
    at.text_input(key='prof_name').set_value('Updated Test User')
    click(at,'btn_save_prof')
    assert authentication.get_user_by_id(user['id'])['full_name']=='Updated Test User'
    at.text_input(key='cpw').set_value('ReleasePass123!')
    at.text_input(key='npw').set_value('ChangedPass123!')
    click(at,'btn_chpw')
    assert authentication.login('release_user','ChangedPass123!')[0]
    assert not authentication.login('release_user','ReleasePass123!')[0]


def test_password_and_recovery_code_are_salted_hashes():
    ok,account=authentication.signup('hash_user','hash@example.com','HashPassword123!')
    assert ok
    with database.connect() as conn:
        row=conn.execute('SELECT * FROM users WHERE id=?',(account['user']['id'],)).fetchone()
    assert row['password_hash']!='HashPassword123!'
    assert len(row['password_hash'])==64 and len(row['password_salt'])==32
    assert row['recovery_code_hash']!=account['recovery_code']
    assert len(row['recovery_code_hash'])==64


def test_recovery_code_is_consumed_once_even_concurrently():
    ok,account=authentication.signup('race_user','race@example.com','RacePassword123!')
    assert ok
    def recover(_):return authentication.recover_password('race_user',account['recovery_code'],'RecoveredPass123!')[0]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        outcomes=list(pool.map(recover,range(2)))
    assert outcomes.count(True)==1


def test_clear_history_removes_saved_photos_and_feedback():
    ok,account=authentication.signup('delete_user','delete@example.com','DeletePassword123!')
    assert ok
    uid=account['user']['id'];rec=report()
    did=database.save_diagnosis(uid,rec['report_id'],'Lahore','en',photo(),photo(),rec)
    path=Path(database.get_diagnosis(did,uid)['photo_path'])
    database.save_feedback(did,uid,5,5,5,5)
    database.delete_user_history(uid)
    assert not path.exists()
    assert database.list_diagnoses(uid)==[]
    assert database.get_feedback_for_diagnosis(did,uid)==[]


def test_unverified_prices_do_not_enter_confirmed_subtotal():
    cost=diagnosis.build_cost_breakdown(['R01','R07'],'Lahore',100,'ultra_seal')
    assert (cost['confirmed_total_min'],cost['confirmed_total_max'])==(2000,8000)
    assert [x['id'] for x in cost['unverified_labour']]==['R07']
    assert [x['id'] for x in cost['missing_prices']]==['ultra_seal']
    assert cost['is_complete'] is False


def test_work_prices_missing_for_city_are_not_silently_omitted():
    cost=diagnosis.build_cost_breakdown(['R01'],'Karachi',100)
    assert cost['confirmed_total_min'] is None
    assert [x['id'] for x in cost['missing_prices']]==['R01']


def test_area_is_not_used_as_days_or_linear_feet():
    # A verified row fixture isolates the unit rule without changing delivered Lahore data.
    df=pricing.load_rates();df.loc[df['id']=='R11','verification_status']='verified'
    result=pricing.estimate(['R11'],df,qty=100)
    assert result[0]['total_min'] is None


def test_no_duplicate_work_billing():
    cost=diagnosis.build_cost_breakdown(['R01','R01'],'Lahore',100)
    assert cost['confirmed_total_min']==2000


@pytest.mark.parametrize('pid',['ultra_seal_flex','ultra_bitumen_emulsion','ultra_weather_guard','ultra_swelling_bar','ultra_rapid_plug'])
def test_ambiguous_or_missing_catalogue_coverage_does_not_calculate(pid):
    assert product_database.calculate_quantity(pid,200)['calculable'] is False


def test_pu_bucket_label_matches_15kg_quantity():
    result=product_database.calculate_quantity('ultra_pu_flex',100)
    assert result['pack_label']=='15 kg bucket'
    assert result['pack_kg']==15 and result['packs_min']==2 and result['total_kg_min']==30


def test_catalogue_thickness_not_arbitrary_coat_multiplier():
    a=product_database.calculate_quantity('ultra_seal',200,coats=1)
    b=product_database.calculate_quantity('ultra_seal',200,coats=4)
    assert (a['packs_min'],a['packs_max'])==(b['packs_min'],b['packs_max'])==(2,2)


def test_thermoshield_density_based_theoretical_estimate():
    result=product_database.calculate_quantity('ultra_thermoshield',600)
    assert result['calculable'] is True
    assert result['packs_min']==1 and result['packs_max']==2
    assert result['pack_label']=='15 kg bucket'
    product=product_database.get_product('ultra_thermoshield')
    assert product['coverage_sqft_per_pack_min']==pytest.approx(553.57,abs=.01)
    assert product['coverage_sqft_per_pack_max']==pytest.approx(900.44,abs=.01)


@pytest.mark.parametrize('area',[0,-1,float('inf'),float('nan')])
def test_invalid_area_cannot_create_quantity(area):
    assert product_database.calculate_quantity('ultra_seal',area)['calculable'] is False


def test_verified_price_for_wrong_pack_is_not_used(tmp_path):
    path=tmp_path/'prices.csv'
    path.write_text('product_id,price_pkr,verification_status,pack_size\nultra_pu_flex,999,verified,5 kg bucket\n')
    assert product_database.calculate_quantity('ultra_pu_flex',100,prices_path=str(path))['unit_price_pkr'] is None


def test_structural_cracks_are_not_treated_as_waterstop_repairs():
    assert product_database.recommend_products('structural_crack','roof pipe active leak')==[]
    ids=[x['product']['id'] for x in product_database.recommend_products('dampness')]
    assert 'ultra_wall_putty' not in ids and 'ultra_swelling_bar' not in ids


@pytest.mark.parametrize('lang',['en','roman','ur'])
def test_complete_pdf_with_correct_language_and_escaped_user_input(lang):
    rec=report(lang)
    rec['d']['questions'].append({'en':'Is Ultra Seal suitable for this substrate? <check> & confirm.',
                                 'roman':'Kya Ultra Seal is satah ke liye munasib hai? <dekhein> & tasdeeq karein.',
                                 'ur':'کیا Ultra Seal اس سطح کے لیے موزوں ہے؟ <دیکھیں> & تصدیق کریں۔'}[lang])
    data=pdf_report.generate_pdf_bytes(rec,lang,photo())
    reader=PdfReader(io.BytesIO(data))
    assert len(reader.pages)>=2
    text='\n'.join(x.extract_text() for x in reader.pages)
    assert 'Ultra Seal' in text
    if lang!='ur':assert rec['d']['questions'][-1] in text
    assert all(x.mediabox.width==pytest.approx(595.276,abs=.01) for x in reader.pages)


def test_pdf_all_family_variants_map_without_fontconfig(monkeypatch):
    monkeypatch.setattr(subprocess,'check_output',Mock(side_effect=FileNotFoundError))
    pdf_report._FONTS_REGISTERED=False;pdf_report._register_fonts()
    for font in ['GDLatin','GDUrdu']:
        paragraph=Paragraph('<b>Ultra Seal</b> <i>test</i> <b><i>bold italic</i></b>',ParagraphStyle('test',fontName=font))
        assert paragraph.wrap(200,200)[1]>0


def test_urdu_paragraph_wraps_to_actual_cell_width():
    pdf_report._register_fonts()
    style=ParagraphStyle('urdu',fontName='GDUrdu',fontSize=10,leading=17)
    paragraph=pdf_report.UrduParagraph('یہ طویل عبارت Ultra Membrane Seal کے لیے متعدد سطروں میں صحیح سمت اور مربوط حروف کے ساتھ لکھی گئی ہے۔ '*8,style)
    width,height=paragraph.wrap(150,1000)
    assert height>34
    assert all(paragraph.measure(line)<=150.001 for line in paragraph.lines)
    assert len(paragraph.split(150,51))==2


@pytest.mark.parametrize('lang',['roman','ur'])
def test_all_ten_products_have_localized_explanations(lang):
    for product in product_database.load_products():
        localized=localize_product(product,lang)
        assert localized['name']==product['name']
        assert localized['description']!=product['description']
        assert localized['mixing_instructions']!=product['mixing_instructions']
        assert localized['coverage_basis']!=product['coverage_basis']



def test_gemini_model_fallback_moves_to_next_model(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(ai_engine, "get_api_key", lambda: "test-only")
    monkeypatch.setattr(ai_engine.config, "MODELS", ["missing-model", "working-model"])
    monkeypatch.setattr(ai_engine.config, "RETRIES_PER_MODEL", 2)
    calls = []
    class Models:
        def generate_content(self, **kwargs):
            calls.append(kwargs["model"])
            if kwargs["model"] == "missing-model":
                raise RuntimeError("404 NOT_FOUND: model not found")
            return SimpleNamespace(text=json.dumps(raw()), candidates=[])
    monkeypatch.setattr(ai_engine, "_client", lambda key: SimpleNamespace(models=Models()))
    result, model = ai_engine._call(["test"])
    assert model == "working-model"
    assert json.loads(result)["reason"] == raw()["reason"]
    assert calls == ["missing-model", "working-model"]


def test_gemini_invalid_key_stops_without_trying_fallback(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(ai_engine, "get_api_key", lambda: "test-only")
    monkeypatch.setattr(ai_engine.config, "MODELS", ["first-model", "second-model"])
    calls = []
    class Models:
        def generate_content(self, **kwargs):
            calls.append(kwargs["model"])
            raise RuntimeError("API_KEY_INVALID: API key not valid")
    monkeypatch.setattr(ai_engine, "_client", lambda key: SimpleNamespace(models=Models()))
    with pytest.raises(ai_engine.AIUnavailable) as err:
        ai_engine._call(["test"])
    assert err.value.code == "bad_key"
    assert calls == ["first-model"]


def test_gemini_temporary_failure_retries_then_falls_back(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(ai_engine, "get_api_key", lambda: "test-only")
    monkeypatch.setattr(ai_engine.config, "MODELS", ["busy-model", "backup-model"])
    monkeypatch.setattr(ai_engine.config, "RETRIES_PER_MODEL", 2)
    monkeypatch.setattr(ai_engine.time, "sleep", lambda *_: None)
    calls = []
    class Models:
        def generate_content(self, **kwargs):
            calls.append(kwargs["model"])
            if kwargs["model"] == "busy-model":
                raise RuntimeError("503 UNAVAILABLE")
            return SimpleNamespace(text=json.dumps(raw()), candidates=[])
    monkeypatch.setattr(ai_engine, "_client", lambda key: SimpleNamespace(models=Models()))
    _, model = ai_engine._call(["test"])
    assert model == "backup-model"
    assert calls == ["busy-model", "busy-model", "backup-model"]
