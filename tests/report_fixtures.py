"""Deterministic test-only diagnoses. These are never used by the running app."""
import io
from PIL import Image, ImageDraw
import diagnosis

TEXT = {
'en': ('Damp patches and peeling paint are visible.', 'Dark damp patch on the wall.', 'Moisture may be entering from outside.', 'Arrange an inspection soon.', 'Repair the moisture source before refinishing.', 'Remove loose material after the source is repaired.', 'Wear gloves and eye protection.', 'Does the damp patch grow after rain?'),
'roman': ('Deewar par seelan aur ukhadta paint nazar aa raha hai.', 'Deewar par seelan ka gehra dhabba hai.', 'Bahar se nami aa sakti hai.', 'Jald maahir se muaina karwayein.', 'Paint se pehle nami ki bunyad durust karein.', 'Nami rukne ke baad dheela material hata dein.', 'Dastanay aur aankhon ki hifazat karein.', 'Kya barish ke baad seelan barhti hai?'),
'ur': ('دیوار پر سیلن اور اکھڑتا پینٹ نظر آ رہا ہے۔', 'دیوار پر سیلن کا گہرا دھبہ ہے۔', 'باہر سے نمی آ سکتی ہے۔', 'جلد ماہر سے معائنہ کروائیں۔', 'پینٹ سے پہلے نمی کی بنیاد درست کریں۔', 'نمی رکنے کے بعد ڈھیلا مواد ہٹا دیں۔', 'دستانے اور آنکھوں کا تحفظ استعمال کریں۔', 'کیا بارش کے بعد سیلن بڑھتی ہے؟')
}

def photo():
    buffer = io.BytesIO()
    image = Image.new('RGB', (640, 480), (210, 205, 200))
    draw = ImageDraw.Draw(image)
    draw.polygon([(270, 20), (255, 150), (290, 220), (240, 330), (265, 460)], fill=(70, 67, 60))
    image.save(buffer, 'JPEG')
    return buffer.getvalue()


def raw(lang='en'):
    reason, obs, cause, urgency, repair, fix, safety, question = TEXT[lang]
    return dict(is_wall_photo=True, issue_type='dampness', reason=reason,
                visible_observations=[obs], probable_causes=[cause], urgency=urgency,
                confidence=0.85, risk_level='yellow', risks_if_ignored=[cause],
                repair_method=repair, recommended_fixes=[fix], safety_precautions=[safety],
                questions=[question], worker_type='mason', work_ids=['R01', 'R07'],
                diy_ok=False, need_more_photos=False, flags={})


def report(lang='en'):
    import product_database
    recs = product_database.recommend_products('dampness', lang=lang)
    return dict(report_id='GD-TEST-'+lang, created_at='2026-12-06', city='Lahore', lang=lang,
                d=raw(lang), level='yellow', reasons=[], need_more=False, qty=100, model='test-only',
                recommended_products=[dict(id=x['product']['id'],name=x['product']['name'],reason=x['reason'],pages=x['product']['catalogue_pages']) for x in recs],
                cost=diagnosis.build_cost_breakdown(['R01','R07'], 'Lahore', 100, 'ultra_seal', lang=lang))
