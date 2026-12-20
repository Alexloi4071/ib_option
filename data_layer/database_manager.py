# data_layer/database_manager.py
"""
Supabase PostgreSQL Connector
"""

import os
import logging
import requests
from urllib.parse import urlsplit
from dotenv import load_dotenv
from utils.secret_sanitizer import allowlisted_fields, sanitize_text

logger = logging.getLogger(__name__)

class DatabaseManager:
    """Supabase DB Manager using PostgREST API"""

    ALLOWED_TABLES = frozenset({
        'iv_surface_history', 'module_run_log',
        'ibkr_scanner_alerts', 'trade_decisions',
    })
    TABLE_FIELDS = {
        'iv_surface_history': (
            'ticker', 'record_date', 'expiration_date', 'strike_price',
            'option_type', 'implied_volatility', 'delta',
        ),
        'module_run_log': (
            'run_id', 'ticker', 'analysis_date', 'module_name', 'score', 'signal', 'raw_data',
        ),
        'ibkr_scanner_alerts': ('ticker', 'alert_time', 'alert_type', 'message', 'data'),
        'trade_decisions': (
            'decision_id', 'ticker', 'decision_time', 'strategy_name', 'action',
            'underlying_price', 'option_details', 'ai_confidence_score',
            'ai_reasoning', 'status', 'realized_pnl',
        ),
    }
    
    def __init__(self):
        load_dotenv()
        self.supabase_url = os.environ.get("SUPABASE_URL")
        self.supabase_key = os.environ.get("SUPABASE_KEY")
        
        self.is_configured = self._valid_supabase_url(self.supabase_url) and bool(self.supabase_key)
        
        if self.is_configured:
            # Clean up URL to ensure no trailing slash
            self.supabase_url = self.supabase_url.rstrip('/')
            self.headers = {
                "apikey": self.supabase_key,
                "Authorization": f"Bearer {self.supabase_key}",
                "Content-Type": "application/json",
                "Prefer": "return=minimal"
            }
            logger.info("✓ Supabase REST API Configuration loaded")
        else:
            logger.warning("Supabase URL or credentials are missing/invalid. DatabaseManager disabled.")

    @staticmethod
    def _valid_supabase_url(value):
        if not isinstance(value, str) or not value.strip():
            return False
        try:
            parsed = urlsplit(value.strip())
            hostname = (parsed.hostname or '').lower()
            extra_hosts = {
                h.strip().lower()
                for h in os.environ.get('SUPABASE_ALLOWED_HOSTS', '').split(',')
                if h.strip()
            }
            host_allowed = (
                hostname.endswith('.supabase.co')
                or hostname.endswith('.supabase.in')
                or hostname in extra_hosts
            )
            return bool(
                parsed.scheme.lower() == 'https'
                and hostname
                and host_allowed
                and not parsed.username
                and not parsed.password
                and not parsed.query
                and not parsed.fragment
            )
        except ValueError:
            return False

    def _insert(self, table: str, data: dict) -> bool:
        """Helper to insert data into a Supabase table via REST"""
        if not self.is_configured or table not in self.ALLOWED_TABLES:
            return False

        safe_data = allowlisted_fields(data or {}, self.TABLE_FIELDS[table])
        nested_fields = {
            'module_run_log': ('status', 'score', 'confidence', 'signal', 'trend', 'source', 'provider', 'units', 'reason_codes', 'warnings'),
            'ibkr_scanner_alerts': ('status', 'score', 'confidence', 'signal', 'trend', 'source', 'provider', 'units', 'reason_codes', 'warnings'),
            'trade_decisions': ('strategy', 'expiration', 'strike', 'right', 'quantity', 'premium', 'max_loss', 'breakeven', 'currency'),
        }
        nested_key = {
            'module_run_log': 'raw_data',
            'ibkr_scanner_alerts': 'data',
            'trade_decisions': 'option_details',
        }.get(table)
        if nested_key and isinstance(safe_data.get(nested_key), dict):
            safe_data[nested_key] = allowlisted_fields(
                safe_data[nested_key], nested_fields[table]
            )
            
        endpoint = f"{self.supabase_url}/rest/v1/{table}"
        
        try:
            response = requests.post(
                endpoint, 
                headers=self.headers, 
                json=safe_data,
                timeout=5,
                allow_redirects=False,
            )
            response.raise_for_status()
            return True
        except requests.exceptions.HTTPError as e:
            # Usually implies table doesn't exist or RLS is blocking
            if e.response.status_code == 404:
                logger.error(f"Table '{table}' not found. Please run the Supabase schema setup script.")
            else:
                logger.error(
                    "Supabase HTTPError (%s) on %s: %s",
                    e.response.status_code,
                    table,
                    sanitize_text(e.response.text, extra_secrets=(self.supabase_key,)),
                )
            return False
        except Exception as e:
            logger.error(
                "Failed to insert into %s: %s",
                table,
                sanitize_text(e, extra_secrets=(self.supabase_key,)),
            )
            return False

    def insert_iv_history(self, ticker: str, record_date: str, expiration_date: str, 
                          strike_price: float, option_type: str, 
                          implied_volatility: float, delta: float = None) -> bool:
        """Insert IV surface record"""
        data = {
            "ticker": ticker,
            "record_date": record_date,
            "expiration_date": expiration_date,
            "strike_price": strike_price,
            "option_type": option_type,
            "implied_volatility": implied_volatility,
            "delta": delta
        }
        return self._insert("iv_surface_history", data)

    def insert_module_log(self, run_id: str, ticker: str, analysis_date: str, 
                          module_name: str, score: float = None, 
                          signal: str = None, raw_data: dict = None) -> bool:
        """Insert execution results from analysis modules"""
        data = {
            "run_id": run_id,
            "ticker": ticker,
            "analysis_date": analysis_date,
            "module_name": module_name,
            "score": score,
            "signal": signal,
            "raw_data": allowlisted_fields(raw_data or {}, (
                'status', 'score', 'confidence', 'signal', 'trend',
                'source', 'provider', 'units',
            ))
        }
        return self._insert("module_run_log", data)

    def insert_scanner_alert(self, ticker: str, alert_time: str, 
                             alert_type: str, message: str, data: dict = None) -> bool:
        """Insert an alert from the scanner"""
        payload = {
            "ticker": ticker,
            "alert_time": alert_time,
            "alert_type": alert_type,
            "message": sanitize_text(message),
            "data": allowlisted_fields(data or {}, (
                'status', 'score', 'confidence', 'signal', 'trend',
                'source', 'provider', 'units',
            ))
        }
        return self._insert("ibkr_scanner_alerts", payload)

    def insert_trade_decision(self, decision_id: str, ticker: str, decision_time: str,
                              action: str, strategy_name: str = None, 
                              underlying_price: float = None, option_details: dict = None,
                              ai_confidence_score: float = None, ai_reasoning: str = None,
                              status: str = 'pending', realized_pnl: float = None) -> bool:
        """Insert a trade decision and its expected EV/PNL parameters"""
        payload = {
            "decision_id": decision_id,
            "ticker": ticker,
            "decision_time": decision_time,
            "strategy_name": strategy_name,
            "action": action,
            "underlying_price": underlying_price,
            "option_details": allowlisted_fields(option_details or {}, (
                'strategy', 'expiration', 'strike', 'right', 'quantity',
                'premium', 'max_loss', 'breakeven', 'currency',
            )),
            "ai_confidence_score": ai_confidence_score,
            "ai_reasoning": sanitize_text(ai_reasoning) if ai_reasoning else None,
            "status": status,
            "realized_pnl": realized_pnl
        }
        return self._insert("trade_decisions", payload)
