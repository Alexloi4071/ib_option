import logging
import requests
import aiohttp
import json
import time
from typing import Dict, Any, Optional
from config.settings import settings as SETTINGS

logger = logging.getLogger(__name__)

class AIAnalysisService:
    """
    Integration with NVIDIA API for advanced option analysis.
    Generates natural language reports in Traditional Chinese.
    """

    API_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
    MODEL = "meta/llama-3.3-70b-instruct"

    CACHE_TTL_SECONDS = 300  # Fix 3: 5分鐘 TTL，日內分析避免返回舊結果

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.model = getattr(SETTINGS, 'NVIDIA_MODEL', self.MODEL) or self.MODEL
        self._cache = {}  # Fix 3: {ticker: (result, timestamp)} 帶時間戳的緩存

    def _is_cache_valid(self, cache_key: str) -> bool:
        """Fix 3: 檢查緩存是否在 TTL 內有效"""
        if cache_key not in self._cache:
            return False
        _, ts = self._cache[cache_key]
        age = time.time() - ts
        if age > self.CACHE_TTL_SECONDS:
            logger.info(f"AI 緩存已過期 ({age:.0f}秒 > {self.CACHE_TTL_SECONDS}秒): {ticker}")
            return False
        return True

    @staticmethod
    def _cache_key(ticker: str, setup_data: Dict[str, Any]) -> str:
        context = setup_data or {}
        selected = context.get('selected_candidate') or context.get('recommended_strike') or {}
        summary = context.get('report_summary') or {}
        return json.dumps({
            'ticker': str(ticker or '').upper(),
            'expiration': context.get('expiration') or context.get('expiration_date') or selected.get('expiration'),
            'strike': selected.get('strike'),
            'strategy': context.get('strategy') or summary.get('recommended_strategy'),
            'final_status': context.get('final_status') or summary.get('trade_recommendation'),
            'execution_gate': selected.get('execution_gate'),
            'session': context.get('ibkr_session') or context.get('session_type'),
        }, sort_keys=True, default=str, ensure_ascii=True)

    def generate_analysis(self, ticker: str, setup_data: Dict[str, Any]) -> str:
        """
        Generate a qualitative analysis report for a given trade setup (Synchronous).
        Fix 3: Uses TTL-aware cache (5 minutes) to avoid stale intraday data.
        """
        cache_key = self._cache_key(ticker, setup_data)
        if self._is_cache_valid(cache_key):
            result, _ = self._cache[cache_key]
            logger.info(f"使用緩存的 AI 分析結果: {ticker} (TTL内有效)")
            return result

        logger.info(f"正在請求 AI 分析 {ticker} (Sync)...")
        prompt = self._construct_prompt(ticker, setup_data)

        try:
            result = self._call_nvidia_api(prompt)
            self._cache[cache_key] = (result, time.time())  # Fix 3: 存储结果和时间戳
            return result
        except Exception as e:
            logger.error(f"AI 分析生成失敗: {e}")
            return "無法生成 AI 分析報告 (API Error)"

    async def generate_analysis_async(self, ticker: str, setup_data: Dict[str, Any]) -> str:
        """
        Generate a qualitative analysis report for a given trade setup (Asynchronous).
        Fix 3: Uses TTL-aware cache (5 minutes) to avoid stale intraday data.
        """
        cache_key = self._cache_key(ticker, setup_data)
        if self._is_cache_valid(cache_key):
            result, _ = self._cache[cache_key]
            logger.info(f"使用緩存的 AI 分析結果: {ticker} (TTL内有效)")
            return result

        logger.info(f"正在請求 AI 分析 {ticker} (Async)...")
        prompt = self._construct_prompt(ticker, setup_data)

        try:
            result = await self._call_nvidia_api_async(prompt)
            self._cache[cache_key] = (result, time.time())  # Fix 3: 存储结果和时间戳
            return result
        except Exception as e:
            logger.error(f"AI 分析生成失敗 (Async): {e}")
            return "無法生成 AI 分析報告 (API Error)"

    def _construct_clean_prompt(self, ticker: str, data: Dict) -> str:
        """Construct a clean Traditional Chinese prompt for report analysis."""

        def as_number(value: Any) -> Optional[float]:
            try:
                if value is None or value == "":
                    return None
                return float(value)
            except (TypeError, ValueError):
                return None

        def fmt_number(value: Any, precision: int = 2, prefix: str = "", suffix: str = "") -> str:
            numeric = as_number(value)
            if numeric is None:
                return "N/A"
            return f"{prefix}{numeric:.{precision}f}{suffix}"

        def fmt_percent(value: Any) -> str:
            numeric = as_number(value)
            if numeric is None:
                return "N/A"
            if abs(numeric) <= 1:
                numeric *= 100
            return f"{numeric:.1f}%"

        scanner_context = data.get('scanner_context', data) or {}
        strategy_code = str(scanner_context.get('strategy') or '').upper()
        if "SHORT_CALL" in strategy_code:
            direction = "偏淡 / 收權利金 (Short Call)"
        elif "SHORT_PUT" in strategy_code:
            direction = "偏好累積正股 / 收權利金 (Short Put)"
        elif "PUT" in strategy_code:
            direction = "看淡 (Long Put)"
        elif "CALL" in strategy_code:
            direction = "看漲 (Long Call)"
        else:
            direction = str(scanner_context.get('strategy') or data.get('recommended_strategy') or "未指定")

        analysis = scanner_context.get('analysis', {}) or {}
        input_data = analysis.get('input', {}) or {}
        module18 = data.get('module18_historical_volatility', {}) or {}
        module16 = data.get('module16_greeks', {}) or {}
        module22 = data.get('module22_optimal_strike', {}) or {}
        module24 = data.get('module24_technical_direction', {}) or {}
        module27 = data.get('module27_multi_expiry_comparison', {}) or {}
        final_plan = data.get('final_trade_plan', {}) or data.get('report_summary', {}).get('final_trade_plan', {}) or {}

        iv = input_data.get('iv')
        if iv is None:
            iv = (data.get('module17_implied_volatility', {}) or {}).get('average_iv')

        gap = scanner_context.get('gap')
        if gap is None:
            gap = input_data.get('gap_percent')

        top_strike_notes = []
        for side in ('long_call', 'long_put', 'short_call', 'short_put'):
            side_data = module22.get(side, {}) or {}
            top = (side_data.get('top_recommendations') or [{}])[0]
            if top:
                top_strike_notes.append(
                    f"{side}: strike={top.get('strike')}, score={top.get('composite_score')}, "
                    f"delta={top.get('delta')}, reason={top.get('reason')}"
                )

        expiry_summary = ""
        for side, result in (module27.get('strategy_results') or {}).items():
            rec = (result or {}).get('recommendation') or {}
            if rec:
                expiry_summary = (
                    f"{side}: best_expiration={rec.get('best_expiration')}, "
                    f"score={rec.get('score')}, reason={rec.get('reason')}"
                )
                break

        prompt = f"""
你是資深美股與期權分析員。請根據本系統輸出的結構化數據，產生一份繁體中文交易報告摘要。

要求：
- 不要捏造缺失數據；缺失時明確寫「資料不足」。
- 區分「方向看法」與「是否值得交易」。
- 必須提到期權鏈品質、IV/HV、Theta、Delta、到期日、風險控制。
- 如果資料顯示不適合交易，要直接說等待，不要硬推交易。
- 輸出 6 段，每段 2-4 行，語氣專業、直接、可執行。

基本資料：
- Ticker: {ticker}
- 策略方向: {direction}
- 現價: {fmt_number(scanner_context.get('price'), 2, '$')}
- Gap: {fmt_percent(gap)}
- Scanner score: {fmt_number(scanner_context.get('score'), 1)}
- 候選 strike: {scanner_context.get('strike') or 'N/A'}
- 候選 expiry: {scanner_context.get('expiry') or 'N/A'}
- Break-even: {fmt_number((analysis.get('breakeven', {}) or {}).get('price'), 2, '$')}
- Effective leverage: {fmt_number((analysis.get('leverage', {}) or {}).get('effective_leverage'), 2, suffix='x')}

波動率與 Greeks：
- IV: {fmt_percent(iv)}
- IV Rank: {fmt_percent(module18.get('iv_rank'))}
- IV Percentile: {fmt_percent(module18.get('iv_percentile'))}
- IV/HV: {fmt_number(module18.get('iv_hv_ratio'), 2)}
- Delta: {module16.get('delta', 'N/A')}
- Gamma: {module16.get('gamma', 'N/A')}
- Theta: {module16.get('theta', 'N/A')}
- Vega: {module16.get('vega', 'N/A')}

技術與到期日：
- 技術方向: {module24.get('combined_direction') or module24.get('direction') or 'N/A'}
- 技術信心: {module24.get('confidence') or 'N/A'}
- Module 27 expiry summary: {expiry_summary or 'N/A'}

Module 22 strike ranking 摘要：
{chr(10).join(f'- {item}' for item in top_strike_notes) if top_strike_notes else '- N/A'}

Final trade plan / report summary：
{json.dumps(final_plan, ensure_ascii=False, default=str)[:2000] if final_plan else 'N/A'}

請按以下段落輸出：
1. 方向判斷
2. 期權定價與波動率
3. Strike / 到期日是否合理
4. 主要風險
5. 交易觸發條件與風控
6. 最終結論：Strong Bull / Bull / Neutral / Bear / Avoid
"""
        return prompt.strip()

    def _construct_prompt(self, ticker: str, data: Dict) -> str:
        """Construct the prompt for the configured NVIDIA model."""
        return self._construct_clean_prompt(ticker, data)

    @staticmethod
    def _extract_message_content(result: Dict[str, Any]) -> str:
        """Return text content from OpenAI-compatible NVIDIA responses."""
        choices = result.get("choices") or []
        if not choices:
            raise ValueError("NVIDIA response did not include choices")

        message = choices[0].get("message") or {}
        content = message.get("content")

        if isinstance(content, str) and content.strip():
            return content

        if isinstance(content, list):
            parts = []
            for part in content:
                if isinstance(part, str):
                    parts.append(part)
                elif isinstance(part, dict):
                    text = part.get("text") or part.get("content")
                    if isinstance(text, str):
                        parts.append(text)
            joined = "\n".join(p for p in parts if p.strip()).strip()
            if joined:
                return joined

        fallback = message.get("reasoning_content") or choices[0].get("text")
        if isinstance(fallback, str) and fallback.strip():
            return fallback

        raise ValueError("NVIDIA response did not include message content")

    def _call_nvidia_api(self, prompt: str) -> str:
        """Make the HTTP request to NVIDIA API (Synchronous)."""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "You are an expert US stock and options analyst. Output in clear Traditional Chinese."},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.5,
            "max_tokens": 800 # Increased for deeper analysis
        }

        # Increased timeout to 60s to prevent ReadTimeoutError
        response = requests.post(self.API_URL, headers=headers, json=payload, timeout=60)

        if response.status_code == 200:
            result = response.json()
            return self._extract_message_content(result)
        else:
            logger.error(f"NVIDIA API Error: Status {response.status_code}, Body: {response.text}")
            raise Exception(f"Status {response.status_code}: {response.text}")

    async def _call_nvidia_api_async(self, prompt: str) -> str:
        """Make the HTTP request to NVIDIA API (Asynchronous)."""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "You are an expert US stock and options analyst. Output in clear Traditional Chinese."},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.5,
            "max_tokens": 800
        }

        # Increased timeout to 60s
        timeout = aiohttp.ClientTimeout(total=60)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(self.API_URL, headers=headers, json=payload) as response:
                if response.status == 200:
                    result = await response.json()
                    return self._extract_message_content(result)
                else:
                    error_text = await response.text()
                    logger.error(f"NVIDIA API Error (Async): Status {response.status}, Body: {error_text}")
                    raise Exception(f"Status {response.status}: {error_text}")

# Helper to get instance
_instance = None
def get_ai_service(api_key: str = None) -> AIAnalysisService:
    global _instance
    if not _instance:
        # Use provided key or fetch from settings/env
        key = api_key or getattr(SETTINGS, 'NVIDIA_API_KEY', None)

        if not key:
             raise ValueError("NVIDIA_API_KEY is not configured. Set it in .env or pass api_key explicitly.")

        _instance = AIAnalysisService(key)
    return _instance
