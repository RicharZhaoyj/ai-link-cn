"""Offline regression checks for the latest-news publication window.
update: 2026-10-26
"""

import importlib.util
from pathlib import Path
import os
from tempfile import TemporaryDirectory
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime


with patch.dict(sys.modules, {"feedparser": SimpleNamespace(parse=None)}):
    spec = importlib.util.spec_from_file_location(
        "news_updater", Path(__file__).parents[1] / "scripts" / "update_news_v2.py"
    )
    updater = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(updater)


class NewsFreshnessTests(unittest.TestCase):
    now = datetime(2026, 10, 7, 1, 0, tzinfo=timezone.utc)

    def entry(self, title, date):
        return {"title": title, "published": date, "link": "https://example.org/news"}

    def fetch(self, entries):
        with patch.object(updater, "RSS_FEEDS", [{"url": "fixture", "category": "行业动态", "priority": 1}]), patch.object(
            updater.feedparser, "parse", return_value=SimpleNamespace(entries=entries)
        ):
            return updater.fetch_news(now=self.now)

    def test_missing_and_invalid_dates_are_unknown(self):
        for value in (None, "", "invalid date"):
            self.assertIsNone(updater.parse_date(value))

    def test_naive_source_date_is_normalized_to_utc(self):
        self.assertEqual(updater.parse_date("07 Oct 2026 01:00:00"), self.now)

    def test_fresh_story_keeps_original_publication_time(self):
        published = self.now - timedelta(hours=2)
        news = self.fetch([self.entry("A genuinely recent AI headline", format_datetime(published))])
        self.assertEqual(len(news), 1)
        self.assertEqual(news[0]["date"], published)

    def test_seven_day_cutoff_includes_boundary_not_older(self):
        boundary = self.now - timedelta(days=7)
        news = self.fetch([
            self.entry("AI story exactly on boundary", format_datetime(boundary)),
            self.entry("AI story just outside window", format_datetime(boundary - timedelta(seconds=1))),
        ])
        self.assertEqual(len(news), 1)
        self.assertEqual(news[0]["date"], boundary)

    def test_future_and_undated_stories_are_not_latest_news(self):
        news = self.fetch([
            self.entry("An undated AI headline item", ""),
            self.entry("An invalid AI headline item", "invalid"),
            self.entry("A future AI headline item", format_datetime(self.now + timedelta(seconds=1))),
        ])
        self.assertEqual(news, [])

    def test_stale_duplicate_does_not_hide_recent_story(self):
        title = "An identical AI headline item"
        news = self.fetch([
            self.entry(title, format_datetime(self.now - timedelta(days=90))),
            self.entry(title, format_datetime(self.now - timedelta(hours=1))),
        ])
        self.assertEqual(len(news), 1)
        self.assertEqual(news[0]["date"], self.now - timedelta(hours=1))


class FeedRegistryTests(unittest.TestCase):
    active_urls = [
        "https://www.qbitai.com/feed",
        "https://36kr.com/feed",
        "https://www.zhidx.com/feed",
        "https://techcrunch.com/category/artificial-intelligence/feed/",
        "https://venturebeat.com/category/ai/feed/",
    ]

    def test_registry_preserves_other_five_sources(self):
        self.assertEqual([feed["url"] for feed in updater.RSS_FEEDS], self.active_urls)

    def test_fetch_queries_active_sources_not_retired_html_page(self):
        with patch.object(updater.feedparser, "parse", return_value=SimpleNamespace(entries=[])) as parse:
            self.assertEqual(updater.fetch_news(now=NewsFreshnessTests.now), [])
        self.assertEqual([call.args[0] for call in parse.call_args_list], self.active_urls)

    def test_template_and_homepage_show_news_before_tools_without_fake_freshness(self):
        root = Path(__file__).parents[1]
        for name in ("index_template.html", "index.html"):
            with self.subTest(file=name):
                page = (root / name).read_text(encoding="utf-8")
                self.assertLess(page.index('id="news"'), page.index('id="tools"'))
                self.assertIn('href="/feed.xml"', page)
                self.assertNotIn("实时追踪", page)


class FeaturedToolsTests(unittest.TestCase):
    now = NewsFreshnessTests.now
    entry = NewsFreshnessTests.entry
    fetch = NewsFreshnessTests.fetch

    def test_template_survives_two_feed_refreshes(self):
        root = Path(__file__).parents[1]
        template = (root / "index_template.html").read_text(encoding="utf-8")
        published = (root / "index.html").read_text(encoding="utf-8")

        def check_featured_links(page):
            self.assertEqual(page.count('href="/articles/ai-tools-overview.html"'), 1)
            self.assertIn('href="https://tools.link.cn">浏览工具目录', page)
            self.assertEqual(page.count('href="https://tools.link.cn/tool/claude"'), 1)
            self.assertNotIn('tool/claude-3-5', page)
            self.assertNotIn('Claude 3.5 Sonnet', page)

        check_featured_links(published)
        with TemporaryDirectory() as directory:
            scratch = Path(directory)
            (scratch / "index_template.html").write_text(template, encoding="utf-8")
            output = scratch / "index.html"
            output.write_text(published, encoding="utf-8")
            previous_directory = Path.cwd()
            try:
                os.chdir(scratch)
                first = "First AI feed fixture"
                second = "Second AI feed fixture"
                for title in (first, second):
                    news = self.fetch([self.entry(title, format_datetime(self.now))])
                    self.assertTrue(updater.update_articles_in_html(news))
                    page = output.read_text(encoding="utf-8")
                    check_featured_links(page)
                    self.assertIn(title, page)
                    if title == second:
                        self.assertNotIn(first, page)
            finally:
                os.chdir(previous_directory)


    def test_rendered_news_has_real_labels_order_and_refresh_time(self):
        template = (Path(__file__).parents[1] / "index_template.html").read_text(encoding="utf-8")
        release = self.now - timedelta(minutes=50)
        recent = {"link": "https://www.qbitai.com/example?a=1&b=2", "category": "开源动态", "title": "AI <script> example", "summary": "Example & more", "date": release}
        older = {"link": "https://techcrunch.com/example", "category": "全球动态", "title": "Second article here", "summary": "", "date": release - timedelta(hours=1)}
        page = updater.render_homepage(template, [recent, older], refreshed_at=self.now)
        self.assertIn('datetime="2026-10-07T09:00:00+08:00"', page)
        self.assertIn('datetime="2026-10-07T08:10:00+08:00"', page)
        self.assertLess(page.index("AI &lt;script&gt; example"), page.index("Second article here"))
        for snippet in ("量子位", "TechCrunch", "Example &amp; more", 'data-topic="开源动态"', 'aria-pressed="true">全部', 'href="https://www.qbitai.com/example?a=1&amp;b=2"'):
            self.assertIn(snippet, page)

    def test_rendered_empty_page_has_no_timestamp_or_filter_buttons(self):
        template = (Path(__file__).parents[1] / "index_template.html").read_text(encoding="utf-8")
        invalid = {"link": "javascript:alert(1)", "category": "技术前沿", "title": "bad link", "date": self.now}
        page = updater.render_homepage(template, [invalid], refreshed_at=self.now)
        self.assertIn("当前没有可展示的资讯", page)
        for snippet in ('class="refresh-time"', '<button', "javascript:", "bad link"):
            self.assertNotIn(snippet, page)

    def test_empty_or_unchanged_refresh_does_not_replace_homepage(self):
        template = (Path(__file__).parents[1] / "index_template.html").read_text(encoding="utf-8")
        news = self.fetch([self.entry("Same AI feed fixture", format_datetime(self.now))])
        with TemporaryDirectory() as directory:
            scratch = Path(directory)
            (scratch / "index_template.html").write_text(template, encoding="utf-8")
            existing = updater.render_homepage(template, news, refreshed_at=self.now)
            output = scratch / "index.html"
            output.write_text(existing, encoding="utf-8")
            previous_directory = Path.cwd()
            try:
                os.chdir(scratch)
                self.assertFalse(updater.update_articles_in_html([]))
                self.assertFalse(updater.update_articles_in_html(news, refreshed_at=self.now + timedelta(hours=1)))
                self.assertEqual(output.read_text(encoding="utf-8"), existing)
            finally:
                os.chdir(previous_directory)


if __name__ == "__main__":
    unittest.main()
