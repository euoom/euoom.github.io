import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

spec = importlib.util.spec_from_file_location('sync_posts', Path(__file__).with_name('sync-posts.py'))
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


class MigrationTest(unittest.TestCase):
    def test_budget_validation_sort_and_escape(self):
        budget = s.normalize_budget({'capacity':20, 'items':[{'label':'Study', 'hours':5}, {'label':'Project', 'hours':10}, {'label':'<img src=x>', 'hours':1}]})
        self.assertEqual([item['hours'] for item in budget['items']], [10,5,1])
        rendered = s.budget_gauge(budget)
        self.assertIn('height:50%', rendered)
        self.assertIn('height:5%', rendered)
        self.assertIn('16시간', rendered)
        self.assertIn('&lt;img src=x&gt;', rendered)
        self.assertNotIn('<img src=x>', rendered)
        for invalid in (
            {'capacity':0, 'items':[{'label':'A','hours':1}]},
            {'capacity':20, 'items':[{'label':'A','hours':21}]},
            {'capacity':20, 'items':[{'label':'A','hours':-1}]},
            {'capacity':20, 'items':[{'label':'A','hours':True}]},
            {'capacity':20, 'items':[{'label':'A','hours':1},{'label':'A','hours':2}]},
            {'capacity':20, 'items':[]},
        ):
            with self.assertRaises(ValueError):
                s.normalize_budget(invalid)

    def test_project_period_comes_from_explicit_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / 'public/post'
            source.mkdir(parents=True)
            projects = base / 'project'
            projects.mkdir()
            original = projects / 'study.md'
            original.write_text('---\n상태: 진행중\n기간: 2026-06-08 ~\nsecret: private\n---\nPrivate body')
            article = source / 'project/study.md'
            article.parent.mkdir()
            article.write_text('---\ntitle: Study\ndate: 2026-11-01\nproject_source: study\n---\nPublic intro')
            post = s.build_post(article, source)
            self.assertEqual(post['project_period'], '2026.06 ~ 진행 중')
            self.assertEqual(post['project_status'], '진행중')
            self.assertNotIn('secret', json.dumps(post))
            self.assertNotIn('Private body', json.dumps(post))
            original.write_text('---\n상태: 완료\n기간: 2026-06-08 ~ 2026-10-31\n---')
            self.assertEqual(s.build_post(article, source)['project_period'], '2026.06 ~ 2026.10')
            article.write_text(article.read_text().replace('project_source: study', 'project_source: ../private'))
            with self.assertRaises(ValueError):
                s.build_post(article, source)

    def test_monthly_plan_requires_valid_month(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)
            article = source / 'periodic/monthly/2026-11.md'
            article.parent.mkdir(parents=True)
            article.write_text('---\ntitle: November plan\ndate: 2026-11-01\nmonth: "2026-11"\n---\nNot written yet')
            post = s.build_post(article, source)
            self.assertEqual(post['kind'], 'plan')
            self.assertEqual(post['month'], '2026-11')
            self.assertTrue(post['has_plan'])
            original = article.read_text()
            article.write_text(original.replace('Not written yet', '## Plan\n<!-- placeholder -->\n- [ ] '))
            self.assertFalse(s.build_post(article, source)['has_plan'])
            article.write_text(original)
            article.write_text(article.read_text().replace('2026-11"', '2026-13"'))
            with self.assertRaises(ValueError):
                s.build_post(article, source)

    def test_project_children_are_learning_articles(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)
            child = source / 'project/pe-study/db-index.md'
            child.parent.mkdir(parents=True)
            child.write_text('---\ntitle: Index answer\ndate: 2026-11-02\nactivity_date: 2026-11-01\nkind: solution\nquestion_id: db-index\nattempt: 2\ntopics: [DB]\ntags: [Project]\n---\nAnswer')
            post = s.build_post(child, source)
            self.assertEqual(post['section'], 'notes')
            self.assertEqual(post['project'], 'project/pe-study')
            self.assertEqual(post['activity_date'], '2026-11-01')
            self.assertEqual(post['attempt'], 2)
            child.write_text(child.read_text().replace('attempt: 2', 'attempt: -1'))
            with self.assertRaises(ValueError):
                s.build_post(child, source)

    def test_aliases_canonical_feed_and_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / 'source'
            source.mkdir()
            s.SITE_ROOT = base / 'site'
            s.POSTS_OUTPUT_DIR = s.SITE_ROOT / 'post'
            s.INDEX_OUTPUT_FILE = s.SITE_ROOT / 'posts.json'
            article = source / 'periodic/weekly/review.md'
            article.parent.mkdir(parents=True)
            article.write_text('---\ntitle: Research within a weekly review\ndate: 2026-11-01\ntags: [주간회고, Research]\nweeks: [2026-W42, 2026-W43]\naliases: [review]\n---\n## Finding\nResult')
            self.assertEqual(s.sync(source), 1)
            index = json.loads(s.INDEX_OUTPUT_FILE.read_text())
            self.assertEqual(len(index), 1)
            self.assertEqual(index[0]['section'], 'weekly')
            self.assertEqual(index[0]['weeks'], ['2026-W42', '2026-W43'])
            self.assertIn('Research', index[0]['tags'])
            canonical = s.POSTS_OUTPUT_DIR / 'periodic/weekly/review/index.html'
            self.assertIn('https://euoom.github.io/post/periodic/weekly/review/', canonical.read_text())
            old = s.POSTS_OUTPUT_DIR / 'review/index.html'
            self.assertIn('location.search + location.hash', old.read_text())
            self.assertIn('noindex,follow', old.read_text())
            self.assertEqual(json.loads((s.POSTS_OUTPUT_DIR / 'review.json').read_text())['route'], 'periodic/weekly/review')
            feed = ElementTree.fromstring((s.SITE_ROOT / 'feed.xml').read_text())
            self.assertEqual(feed.findtext('channel/item/guid'), 'https://euoom.github.io/post/review/')
            self.assertEqual(feed.findtext('channel/item/link'), 'https://euoom.github.io/post/periodic/weekly/review/')
            self.assertNotIn('https://euoom.github.io/post/review/', (s.SITE_ROOT / 'sitemap.xml').read_text())
            previous = s.INDEX_OUTPUT_FILE.read_text()
            (source / 'review.md').write_text('---\ntitle: Collision\n---\nConflict')
            with self.assertRaises(SystemExit):
                s.sync(source)
            self.assertEqual(s.INDEX_OUTPUT_FILE.read_text(), previous)
            (source / 'review.md').unlink()
            content = article.read_text()
            article.write_text(content.replace('weeks: [2026-W42, 2026-W43]\n', ''))
            with self.assertRaises(SystemExit):
                s.sync(source)
            article.write_text(content.replace('aliases: [review]', 'aliases: [../private]'))
            with self.assertRaises(SystemExit):
                s.sync(source)


if __name__ == '__main__':
    unittest.main()
