import unittest
from datetime import datetime,timezone
from news_digest import digest,category,select
NOW=datetime(2026,12,17,12,tzinfo=timezone.utc).timestamp()
def row(title,i=0,date='2026-12-17T11:00:00Z'):
    return {'title':title,'url':'https://example.org/'+str(i),'published_or_updated':date}
def result(rows):return {'status':'OK','entries':rows}
class NewsTests(unittest.TestCase):
    def test_category(self):
        self.assertEqual(category('首相が法案を説明','general'),'politics')
        self.assertEqual(category('警察が捜査','general'),'society')
    def test_invalid(self):
        self.assertEqual(digest(['mof'],loader=lambda *a:self.fail('fetch'))['status'],'INVALID_INPUT')
        self.assertEqual(digest([{}],loader=lambda *a:self.fail('fetch'))['status'],'INVALID_INPUT')
    def test_diverse(self):
        items=[row(t,i) for i,t in enumerate(['国債'+str(i) for i in range(10)]+['首相会見','警察発表','地震情報','医療改革'])]
        r=digest(['news_nippon'],loader=lambda *a:result(items),clock=lambda:NOW)
        self.assertLessEqual(r['category_counts']['economy'],3)
        self.assertIn('politics',r['category_counts'])
        self.assertIn('society',r['category_counts'])
        self.assertLessEqual(r['returned_count'],6)
        self.assertEqual(r['status'],'PARTIAL')
    def test_dedup(self):
        rows=[row('ＡＢＣ',1),row('ABC',2),row('別の見出し',1)]
        r,_,_=select({'news_nippon':result(rows)},NOW,10)
        self.assertEqual(len(r),1)
    def test_dates(self):
        r,_,e=select({'news_nippon':result([row('古い',1,'2026-12-14T00:00:00Z'),row('未知',2,None),row('未来',3,'2026-12-18T00:00:00Z')])},NOW,10)
        self.assertEqual(r,[]);self.assertEqual(e['stale_or_unknown_date'],3)
    def test_failure(self):
        r=digest(['news_nippon','news_life'],loader=lambda k,n:result([row('生活',1)]) if k=='news_life' else {'status':'UNAVAILABLE','error':'http_error:429'},clock=lambda:NOW)
        self.assertEqual(r['status'],'PARTIAL');self.assertEqual(r['source_status']['news_nippon']['error'],'http_error:429')
    def test_cap(self):
        r=digest(['news_itmedia','news_science'],loader=lambda k,n:result([row(k+str(i),i+(100 if k=='news_science' else 0)) for i in range(10)]),clock=lambda:NOW)
        self.assertEqual(r['returned_count'],3)
    def test_default_calls(self):
        calls=[]
        def f(k,n):calls.append((k,n));return result([])
        self.assertEqual(digest(loader=f,clock=lambda:NOW)['status'],'UNAVAILABLE')
        self.assertEqual(len(calls),3)
    def test_no_official_fill(self):
        r=digest(['news_nippon'],loader=lambda *a:result([row('国債入札',1)]),clock=lambda:NOW)
        self.assertEqual(r['returned_count'],1);self.assertIn('society',r['missing_categories'])
