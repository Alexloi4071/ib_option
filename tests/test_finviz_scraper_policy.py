import time
import gzip
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
import requests

from data_layer.finviz_scraper import FinvizScraper


def test_finviz_block_enters_persistent_cooldown_without_retrying(tmp_path):
    scraper = FinvizScraper(
        request_delay=0,
        random_delay_range=(0, 0),
        cache_dir=str(tmp_path),
    )
    response = SimpleNamespace(status_code=403, text="Access denied")

    assert scraper._detect_block(response) is True
    assert scraper._blocked_until > time.time()
    assert scraper._is_in_block_cooldown() is True

    restarted_scraper = FinvizScraper(
        request_delay=0,
        random_delay_range=(0, 0),
        cache_dir=str(tmp_path),
    )
    assert restarted_scraper._is_in_block_cooldown() is True


def test_finviz_fundamentals_cache_is_shared_between_scraper_instances(tmp_path, monkeypatch):
    from data_layer.finviz_scraper import DataQualityIndicator

    scraper = FinvizScraper(
        request_delay=0,
        cache_dir=str(tmp_path),
        fundamentals_cache_ttl=3600,
    )
    scraper._reserve_request_slot = lambda: True
    payload = {
        'ticker': 'GOOG',
        'pe': 24.0,
        'data_quality': DataQualityIndicator(
            quality_level='partial',
            available_fields=['pe'],
            missing_fields=['eps_ttm'],
            critical_fields_present=True,
            data_source='Finviz',
        ),
    }
    scraper._fetch_stock_fundamentals_uncached = lambda *_args: payload

    assert scraper.get_stock_fundamentals('GOOG')['pe'] == 24.0

    restarted_scraper = FinvizScraper(
        request_delay=0,
        cache_dir=str(tmp_path),
        fundamentals_cache_ttl=3600,
    )
    monkeypatch.setattr(
        restarted_scraper,
        '_fetch_stock_fundamentals_uncached',
        lambda *_args: (_ for _ in ()).throw(AssertionError('cache miss')),
    )

    cached = restarted_scraper.get_stock_fundamentals('GOOG')
    assert cached['data_quality'].quality_level == 'partial'


def test_finviz_screener_cache_prevents_repeated_profile_requests(tmp_path, monkeypatch):
    scraper = FinvizScraper(request_delay=0, cache_dir=str(tmp_path))
    scraper._reserve_request_slot = lambda: True
    scraper._fetch_screener_results_uncached = lambda *_args: [
        {'ticker': 'GOOG', 'source': 'Finviz_Screener'}
    ]

    assert scraper.get_screener_results('f=cap_mega', limit=10)[0]['ticker'] == 'GOOG'

    restarted_scraper = FinvizScraper(request_delay=0, cache_dir=str(tmp_path))
    monkeypatch.setattr(
        restarted_scraper,
        '_fetch_screener_results_uncached',
        lambda *_args: (_ for _ in ()).throw(AssertionError('cache miss')),
    )
    assert restarted_scraper.get_screener_results('f=cap_mega', limit=10)[0]['ticker'] == 'GOOG'


SPLIT_SNAPSHOT = """<!doctype html><html><head><title>AAPL - Apple Inc Stock Price and Quote</title></head>
<body><h2 class="quote-header_ticker-wrapper_company">Apple Inc</h2>
<a class="quote-header_category" href="/screener/stocks?v=111&amp;f=sec_technology">Technology</a>
<a class="quote-header_category" href="/screener/stocks?v=111&amp;f=industry_consumerelectronics">Consumer Electronics</a>
<a class="quote-header_category" href="/screener/stocks?v=111&amp;f=geo_usa">USA</a>
<table class="snapshot-table2"><tr><td>Market Cap</td><td>5212.26B</td></tr></table>
<table class="snapshot-table2"><tr><td>P/E</td><td>39.97</td></tr></table>
<table class="snapshot-table2"><tr><td>EPS (ttm)</td><td>8.97</td></tr>
<tr><td>EPS next Y</td><td>10.51</td></tr><tr><td>EPS next Y</td><td>11.40%</td></tr></table>
<table class="snapshot-table2"><tr><td>Inst Own</td><td>69.31%</td></tr></table>
<table class="snapshot-table2"><tr><td>Beta</td><td>1.09</td><td>Volume</td><td>0</td></tr></table>
<table class="snapshot-table2"><tr><td>Price</td><td>358.67</td></tr></table></body></html>"""


def _parse_html(scraper, html, monkeypatch):
    response = requests.Response()
    response.status_code = 200
    response._content = html.encode('utf-8')
    response.encoding = 'utf-8'
    monkeypatch.setattr(scraper.session, 'get', lambda *_args, **_kwargs: response)
    return scraper.get_stock_fundamentals('AAPL')


def test_split_snapshot_preserves_fields_units_and_new_category_links(tmp_path, monkeypatch):
    scraper = FinvizScraper(cache_dir=str(tmp_path))

    result = _parse_html(scraper, SPLIT_SNAPSHOT, monkeypatch)

    assert result['company_name'] == 'Apple Inc'
    assert (result['sector'], result['industry'], result['country']) == (
        'Technology', 'Consumer Electronics', 'USA')
    assert result['price'] == 358.67
    assert result['market_cap'] == 5_212_260_000_000
    assert result['pe'] == 39.97
    assert result['eps_ttm'] == 8.97
    assert result['eps_next_y'] == 10.51
    assert result['eps_next_y_growth_pct'] == 11.40
    assert result['volume'] == 0
    assert result['data_quality'].critical_fields_present is True


@pytest.mark.parametrize('eps_rows', [
    '<tr><td>EPS next Y</td><td>11.40%</td></tr>',
    '<tr><td>EPS next Y</td><td>11.40%</td></tr><tr><td>EPS next Y</td><td>-</td></tr>',
])
def test_growth_percentage_never_becomes_dollar_eps(tmp_path, monkeypatch, eps_rows):
    scraper = FinvizScraper(cache_dir=str(tmp_path))
    html = '<table class="snapshot-table2">' + eps_rows + '</table>'

    result = _parse_html(scraper, html, monkeypatch)

    assert result['eps_next_y'] is None
    assert result['eps_next_y_growth_pct'] == 11.40


def test_legacy_single_table_with_multiple_pairs_still_parses(tmp_path, monkeypatch):
    scraper = FinvizScraper(cache_dir=str(tmp_path))
    html = ('<a class="tab-link" href="https://www.apple.com">Apple Inc</a>'
            '<table class="snapshot-table2"><tr>'
            '<td>Price</td><td>125.50</td><td>EPS (ttm)</td><td>-2.50</td>'
            '<td>P/E</td><td>-</td><td>EPS next Y</td><td>3.25</td></tr></table>')

    result = _parse_html(scraper, html, monkeypatch)

    assert result['price'] == 125.50
    assert result['eps_ttm'] == -2.50
    assert result['pe'] is None
    assert result['eps_next_y'] == 3.25
    assert result['company_name'] == 'Apple Inc'


def test_requests_negotiates_supported_compression_and_decodes_real_gzip_response(tmp_path):
    observed_headers = []
    compressed = gzip.compress(SPLIT_SNAPSHOT.encode('utf-8'))

    class QuoteHandler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            observed_headers.append(self.headers.get('Accept-Encoding'))
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Encoding', 'gzip')
            self.send_header('Content-Length', str(len(compressed)))
            self.end_headers()
            self.wfile.write(compressed)

    server = ThreadingHTTPServer(('127.0.0.1', 0), QuoteHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    scraper = FinvizScraper(cache_dir=str(tmp_path))
    scraper.BASE_URL = f'http://127.0.0.1:{server.server_port}/quote.ashx'
    scraper.session.trust_env = False
    try:
        result = scraper.get_stock_fundamentals('AAPL')
        assert observed_headers == [requests.utils.default_headers()['Accept-Encoding']]
        assert result['price'] == 358.67
        assert result['eps_next_y'] == 10.51
    finally:
        scraper.session.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_old_fundamentals_cache_is_not_reused_after_schema_fix(tmp_path, monkeypatch):
    scraper = FinvizScraper(cache_dir=str(tmp_path))
    scraper._save_disk_cache('fundamentals', 'AAPL', {'eps_next_y': 11.40}, 3600)

    result = _parse_html(scraper, SPLIT_SNAPSHOT, monkeypatch)

    assert result['eps_next_y'] == 10.51
    restarted = FinvizScraper(cache_dir=str(tmp_path))
    monkeypatch.setattr(restarted.session, 'get', lambda *_a, **_kw: pytest.fail('cache miss'))
    assert restarted.get_stock_fundamentals('AAPL')['eps_next_y'] == 10.51


def test_advertising_script_comment_does_not_block_valid_quote_page(tmp_path, monkeypatch):
    scraper = FinvizScraper(cache_dir=str(tmp_path))
    html = SPLIT_SNAPSHOT.replace('</head>',
        '<script>// A blocked consent script means no ads will appear.</script></head>')

    result = _parse_html(scraper, html, monkeypatch)

    assert result['price'] == 358.67
    assert scraper._is_in_block_cooldown() is False


def test_http_200_human_challenge_still_enters_persistent_cooldown(tmp_path):
    scraper = FinvizScraper(cache_dir=str(tmp_path))
    response = SimpleNamespace(status_code=200, text='<html><body>Verify you are human</body></html>')

    assert scraper._detect_block(response) is True
    restarted = FinvizScraper(cache_dir=str(tmp_path))
    assert restarted._is_in_block_cooldown() is True


def test_news_headline_word_blocked_does_not_trip_cooldown_when_table_present(tmp_path, monkeypatch):
    scraper = FinvizScraper(cache_dir=str(tmp_path))
    html = SPLIT_SNAPSHOT.replace(
        '</body>',
        '<table class="fullview-news-outer"><tr><td>Company blocked rival agents</td></tr></table></body>',
    )

    result = _parse_html(scraper, html, monkeypatch)

    assert result['price'] == 358.67
    assert scraper._is_in_block_cooldown() is False

