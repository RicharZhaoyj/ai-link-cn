#!/usr/bin/env python3
"""
AI News Daily Updater - Enhanced Version
update: 2026-10-26
- 抓取多个 RSS 源的最新 AI 新闻
- 使用现有 article-list 样式更新到"最新洞察"区域
- 自动生成分类标签和简洁摘要
"""

import feedparser
import os
import re
import html
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from xml.sax.saxutils import escape
from urllib.parse import urlsplit

RSS_FEEDS = [
    {
        "url": "https://www.qbitai.com/feed",
        "category": "技术前沿",
        "priority": 1
    },
    {
        "url": "https://36kr.com/feed",
        "category": "商业观察",
        "priority": 2
    },
    {
        "url": "https://www.zhidx.com/feed",
        "category": "政策趋势",
        "priority": 2
    },
    {
        "url": "https://techcrunch.com/category/artificial-intelligence/feed/",
        "category": "全球动态",
        "priority": 2
    },
    {
        "url": "https://venturebeat.com/category/ai/feed/",
        "category": "企业应用",
        "priority": 3
    },
]

CATEGORY_NAMES = {
    "行业动态": "行业动态",
    "技术前沿": "技术前沿",
    "商业观察": "商业观察",
    "政策趋势": "政策趋势",
    "全球动态": "全球动态",
    "企业应用": "企业应用",
    "模型发布": "模型发布",
    "开源动态": "开源动态",
    "工具发现": "工具发现",
}

MAX_NEWS_AGE_DAYS = 7

def clean_html(raw_html):
    """移除 HTML 标签，提取纯文本"""
    clean = re.compile('<.*?>')
    text = re.sub(clean, '', raw_html)
    text = html.unescape(text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text

def parse_date(date_str):
    """保留来源发布时间；日期缺失或无效时不伪造为今天。"""
    try:
        if date_str:
            dt = parsedate_to_datetime(date_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        pass
    return None

def fetch_news(limit=8, now=None):
    """最新资讯只收录有可靠日期、过去七天内发布的新闻。"""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=MAX_NEWS_AGE_DAYS)
    news_list = []
    seen_titles = set()
    
    for feed_info in RSS_FEEDS:
        url = feed_info["url"]
        category = feed_info["category"]
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:4]:
                title = clean_html(entry.get("title", ""))
                title = title[:70] + ("..." if len(title) > 70 else "")

                pub_date = parse_date(entry.get("published", ""))
                if pub_date is None or not cutoff <= pub_date <= now:
                    continue
                
                if title.lower() in seen_titles or len(title) < 10:
                    continue
                link = entry.get("link", "")
                if not article_host(link):
                    continue
                seen_titles.add(title.lower())
                
                summary = clean_html(entry.get("summary", "") or entry.get("description", ""))
                summary = summary[:120] + ("..." if len(summary) > 120 else "")
                
                # 智能分类
                title_lower = title.lower()
                if any(k in title_lower for k in ["gpt", "claude", "gemini", "模型", "发布", "推出", "开源", "llama"]):
                    cat = "模型发布" if any(k in title_lower for k in ["发布", "推出", "gpt", "claude", "gemini", "llama"]) else "开源动态"
                elif any(k in title_lower for k in ["工具", "产品", "app", "插件"]):
                    cat = "工具发现"
                else:
                    cat = category
                
                news_list.append({
                    "title": title,
                    "link": link,
                    "date": pub_date,
                    "date_str": pub_date.strftime("%Y.%m.%d"),
                    "summary": summary,
                    "category": cat,
                    "priority": feed_info["priority"]
                })
        except Exception as e:
            print(f"抓取失败: {url} - {e}")
    
    # 按时间排序（最新优先），同优先级的在前
    news_list.sort(key=lambda x: (-x["date"].timestamp(), x["priority"]))
    
    # 去重并限制数量
    final_list = []
    seen = set()
    for item in news_list:
        key = item["title"][:20].lower()
        if key not in seen:
            seen.add(key)
            final_list.append(item)
            if len(final_list) >= limit:
                break
    
    return final_list


SOURCE_NAMES = {
    "qbitai.com": "量子位",
    "36kr.com": "36氪",
    "zhidx.com": "智东西",
    "techcrunch.com": "TechCrunch",
    "venturebeat.com": "VentureBeat",
}

SHANGHAI = timezone(timedelta(hours=8))
REFRESH_TIMESTAMP = re.compile(r'(<time class="refresh-time" datetime=")[^"]+(">)[^<]+(</time>)')


def article_host(link):
    """Only render absolute HTTP(S) article links from the RSS input."""
    if not isinstance(link, str) or any(c.isspace() or c == "\\" for c in link):
        return None
    try:
        url = urlsplit(link)
        host = url.hostname
        if url.scheme not in {"http", "https"} or not host or url.username or url.password:
            return None
        return host.removeprefix("www.")
    except ValueError:
        return None


def render_homepage(template, news_list, refreshed_at=None):
    """Render the snapshot with the feed's data, without fabricating empty state or dates."""
    start = "<!-- NEWS_PLACEHOLDER_START -->"
    end = "<!-- NEWS_PLACEHOLDER_END -->"
    if not all(template.count(marker) == 1 for marker in (start, end, "<!-- NEWS_STATUS -->", "<!-- NEWS_TOPICS -->")):
        raise ValueError("首页模板缺少唯一的资讯占位标记")
    head, remainder = template.split(start, 1)
    _, tail = remainder.split(end, 1)
    esc = html.escape
    cards = []
    topics = []
    for item in news_list:
        host = article_host(item["link"])
        if not host:
            continue
        source = SOURCE_NAMES.get(host, host)
        category = item["category"]
        if category not in topics:
            topics.append(category)
        date = item["date"].astimezone(SHANGHAI)
        summary = f'<p class="summary">{esc(item["summary"])}</p>' if item["summary"] else ""
        label = '<span class="topic-label">最新</span>' if not cards else ''
        cards.append(
            f'<a href="{esc(item["link"])}" class="article-item" data-topic="{esc(category)}">'
            f'<div class="meta">{label}<span class="topic-label">{esc(category)}</span>'
            f'<span>{esc(source)}</span><time datetime="{date.isoformat()}">{date:%m-%d %H:%M}</time></div>'
            f'<h3 class="article-title">{esc(item["title"])}</h3>{summary}</a>'
        )
    stamp = (refreshed_at or datetime.now(timezone.utc)).astimezone(SHANGHAI)
    if cards:
        status = (
            f'<p class="status">最近更新：<time class="refresh-time" datetime="{stamp.isoformat()}">'
            f'{stamp:%Y-%m-%d %H:%M}</time>（北京时间）</p>'
        )
    else:
        status = '<p class="status">当前没有可展示的资讯</p>'
    topic_buttons = []
    if len(topics) > 1:
        topic_buttons.append('<button class="topic-button" type="button" data-topic="" aria-pressed="true">全部</button>')
        for category in topics:
            topic_buttons.append(
                f'<button class="topic-button" type="button" data-topic="{esc(category)}" aria-pressed="false">{esc(category)}</button>'
            )
    if not cards:
        cards.append('<p class="empty">暂未收录符合条件的资讯，可稍后再查看。</p>')

    head = head.replace("<!-- NEWS_STATUS -->", status, 1)
    head = head.replace("<!-- NEWS_TOPICS -->", "\n                ".join(topic_buttons), 1)
    return head + start + "\n                " + "\n                ".join(cards) + "\n                " + end + tail


def update_articles_in_html(news_list, refreshed_at=None):
    """Only replace a published news snapshot after a successful, meaningful refresh."""
    if not any(article_host(item["link"]) for item in news_list):
        print("未获取到可用资讯，保留上一次成功更新")
        return False
    with open("index.html", "r", encoding="utf-8") as f:
        existing_content = f.read()
    with open("index_template.html", "r", encoding="utf-8") as f:
        template = f.read()
    new_content = render_homepage(template, news_list, refreshed_at=refreshed_at)
    without_stamp = lambda page: REFRESH_TIMESTAMP.sub(r"\1\2\3", page)
    if without_stamp(new_content) == without_stamp(existing_content):
        print("新闻内容无实质变化，保持 index.html 与 sitemap lastmod 不变")
        return False
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(new_content)
    print(f"成功更新 {len(news_list)} 条 AI 新闻")
    return True

def update_homepage_sitemap_lastmod():
    """同步首页 sitemap 的 lastmod，避免资讯已更新但搜索引擎仍看到旧日期。"""
    sitemap_path = "sitemap.xml"
    if not os.path.exists(sitemap_path):
        print("提示: 未找到 sitemap.xml，跳过首页 lastmod 同步")
        return False

    with open(sitemap_path, "r", encoding="utf-8") as f:
        content = f.read()

    today = datetime.now().strftime("%Y-%m-%d")
    pattern = r"(<loc>https://ai\.link\.cn/</loc>\s*<lastmod>)[^<]+(</lastmod>)"
    updated_content, replacements = re.subn(
        pattern,
        rf"\g<1>{today}\g<2>",
        content,
        count=1,
    )

    if replacements == 0:
        print("提示: 未找到首页 sitemap 条目，跳过 lastmod 同步")
        return False
    if updated_content == content:
        print(f"首页 sitemap lastmod 已是 {today}")
        return False

    with open(sitemap_path, "w", encoding="utf-8") as f:
        f.write(updated_content)
    print(f"已同步首页 sitemap lastmod: {today}")
    return True

def update_rss_feed(news_list):
    """用本次抓取到的新闻同步 RSS，避免 feed.xml 长期停留在旧内容。"""
    now = datetime.now().astimezone()

    def rss_date(value):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return format_datetime(value)

    items = []
    for item in news_list:
        title = escape(item["title"])
        link = escape(item["link"])
        description = escape(item["summary"] or item["title"])
        category = escape(item["category"])
        items.append(f"""        <item>
            <title>{title}</title>
            <link>{link}</link>
            <guid isPermaLink=\"true\">{link}</guid>
            <description>{description}</description>
            <category>{category}</category>
            <pubDate>{rss_date(item["date"])}</pubDate>
        </item>""")

    feed = f"""<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<rss version=\"2.0\" xmlns:atom=\"http://www.w3.org/2005/Atom\">
    <channel>
        <title>AI资讯新闻</title>
        <link>https://ai.link.cn/</link>
        <description>最新AI工具资讯、AI对比评测、AI使用指南</description>
        <language>zh-CN</language>
        <lastBuildDate>{format_datetime(now)}</lastBuildDate>
        <atom:link href=\"https://ai.link.cn/feed.xml\" rel=\"self\" type=\"application/rss+xml\" />

{chr(10).join(items)}
    </channel>
</rss>
"""

    feed_path = "feed.xml"
    existing = ""
    if os.path.exists(feed_path):
        with open(feed_path, "r", encoding="utf-8") as f:
            existing = f.read()
    if feed == existing:
        return False

    with open(feed_path, "w", encoding="utf-8") as f:
        f.write(feed)
    print(f"已同步 RSS feed.xml: {len(news_list)} 条新闻")
    return True

if __name__ == "__main__":
    print("=" * 60)
    print(f"  AI 新闻更新脚本 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)
    print()
    print("正在抓取 RSS 新闻源...")
    news = fetch_news(limit=8)
    
    if news:
        print(f"\n获取到 {len(news)} 条新闻:")
        for i, item in enumerate(news, 1):
            print(f"  {i}. [{item['date_str']}] {item['title'][:50]}...")
        
        print(f"\n正在更新 index.html...")
        content_changed = update_articles_in_html(news)
        feed_changed = update_rss_feed(news)

        if content_changed:
            update_homepage_sitemap_lastmod()

        if content_changed or feed_changed:
            print("\n✅ 更新完成！")
        else:
            print("\n✅ RSS 检查完成，无需更新")
    else:
        print("\n❌ 未获取到任何新闻")
