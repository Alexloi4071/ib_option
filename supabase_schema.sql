-- Options Trading System Supabase schema.
-- Run in the Supabase SQL Editor as an administrator.
-- The application uses the service-role key only from a trusted local backend.
-- Do not place the service-role key in a browser, Web UI, or committed file.

CREATE TABLE IF NOT EXISTS public.iv_surface_history (
    id BIGSERIAL PRIMARY KEY,
    ticker VARCHAR(20) NOT NULL,
    record_date DATE NOT NULL,
    expiration_date DATE NOT NULL,
    strike_price NUMERIC(10, 2) NOT NULL,
    option_type VARCHAR(10) NOT NULL,
    implied_volatility NUMERIC(10, 6),
    delta NUMERIC(10, 6),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_iv_surface_ticker CHECK (btrim(ticker) <> ''),
    CONSTRAINT ck_iv_surface_strike_positive CHECK (strike_price > 0),
    CONSTRAINT ck_iv_surface_option_type CHECK (upper(option_type) IN ('C', 'P', 'CALL', 'PUT')),
    CONSTRAINT ck_iv_surface_iv_nonnegative CHECK (
        implied_volatility IS NULL OR implied_volatility >= 0
    ),
    CONSTRAINT ck_iv_surface_delta_range CHECK (
        delta IS NULL OR delta BETWEEN -1 AND 1
    )
);

CREATE TABLE IF NOT EXISTS public.module_run_log (
    id BIGSERIAL PRIMARY KEY,
    run_id VARCHAR(50) NOT NULL,
    ticker VARCHAR(20) NOT NULL,
    analysis_date DATE NOT NULL,
    module_name VARCHAR(100) NOT NULL,
    score NUMERIC(5, 2),
    signal VARCHAR(20),
    raw_data JSONB,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_module_run_identity CHECK (
        btrim(run_id) <> '' AND btrim(ticker) <> '' AND btrim(module_name) <> ''
    )
);

CREATE TABLE IF NOT EXISTS public.ibkr_scanner_alerts (
    id BIGSERIAL PRIMARY KEY,
    ticker VARCHAR(20) NOT NULL,
    alert_time TIMESTAMP WITH TIME ZONE NOT NULL,
    alert_type VARCHAR(50) NOT NULL,
    message TEXT,
    data JSONB,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_scanner_alert_identity CHECK (
        btrim(ticker) <> '' AND btrim(alert_type) <> ''
    )
);

CREATE TABLE IF NOT EXISTS public.trade_decisions (
    id BIGSERIAL PRIMARY KEY,
    decision_id VARCHAR(50) NOT NULL UNIQUE,
    ticker VARCHAR(20) NOT NULL,
    decision_time TIMESTAMP WITH TIME ZONE NOT NULL,
    strategy_name VARCHAR(100),
    action VARCHAR(20) NOT NULL,
    underlying_price NUMERIC(10, 2),
    option_details JSONB,
    ai_confidence_score NUMERIC(5, 2),
    ai_reasoning TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    realized_pnl NUMERIC(10, 2),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_trade_decision_identity CHECK (
        btrim(decision_id) <> '' AND btrim(ticker) <> '' AND btrim(action) <> ''
    ),
    CONSTRAINT ck_trade_underlying_price CHECK (
        underlying_price IS NULL OR underlying_price > 0
    ),
    CONSTRAINT ck_trade_confidence_range CHECK (
        ai_confidence_score IS NULL OR ai_confidence_score BETWEEN 0 AND 100
    )
);

-- Add equivalent checks to installations created from the earlier schema.
-- Existing invalid rows stop this migration and must be reviewed before retrying.
DO $constraints$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.iv_surface_history'::regclass
          AND conname = 'ck_iv_surface_ticker'
    ) THEN
        ALTER TABLE public.iv_surface_history
            ADD CONSTRAINT ck_iv_surface_ticker CHECK (btrim(ticker) <> '');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.iv_surface_history'::regclass
          AND conname = 'ck_iv_surface_strike_positive'
    ) THEN
        ALTER TABLE public.iv_surface_history
            ADD CONSTRAINT ck_iv_surface_strike_positive CHECK (strike_price > 0);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.iv_surface_history'::regclass
          AND conname = 'ck_iv_surface_option_type'
    ) THEN
        ALTER TABLE public.iv_surface_history
            ADD CONSTRAINT ck_iv_surface_option_type
            CHECK (upper(option_type) IN ('C', 'P', 'CALL', 'PUT'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.iv_surface_history'::regclass
          AND conname = 'ck_iv_surface_iv_nonnegative'
    ) THEN
        ALTER TABLE public.iv_surface_history
            ADD CONSTRAINT ck_iv_surface_iv_nonnegative
            CHECK (implied_volatility IS NULL OR implied_volatility >= 0);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.iv_surface_history'::regclass
          AND conname = 'ck_iv_surface_delta_range'
    ) THEN
        ALTER TABLE public.iv_surface_history
            ADD CONSTRAINT ck_iv_surface_delta_range
            CHECK (delta IS NULL OR delta BETWEEN -1 AND 1);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.module_run_log'::regclass
          AND conname = 'ck_module_run_identity'
    ) THEN
        ALTER TABLE public.module_run_log
            ADD CONSTRAINT ck_module_run_identity
            CHECK (btrim(run_id) <> '' AND btrim(ticker) <> '' AND btrim(module_name) <> '');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.ibkr_scanner_alerts'::regclass
          AND conname = 'ck_scanner_alert_identity'
    ) THEN
        ALTER TABLE public.ibkr_scanner_alerts
            ADD CONSTRAINT ck_scanner_alert_identity
            CHECK (btrim(ticker) <> '' AND btrim(alert_type) <> '');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.trade_decisions'::regclass
          AND conname = 'ck_trade_decision_identity'
    ) THEN
        ALTER TABLE public.trade_decisions
            ADD CONSTRAINT ck_trade_decision_identity
            CHECK (btrim(decision_id) <> '' AND btrim(ticker) <> '' AND btrim(action) <> '');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.trade_decisions'::regclass
          AND conname = 'ck_trade_underlying_price'
    ) THEN
        ALTER TABLE public.trade_decisions
            ADD CONSTRAINT ck_trade_underlying_price
            CHECK (underlying_price IS NULL OR underlying_price > 0);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.trade_decisions'::regclass
          AND conname = 'ck_trade_confidence_range'
    ) THEN
        ALTER TABLE public.trade_decisions
            ADD CONSTRAINT ck_trade_confidence_range
            CHECK (ai_confidence_score IS NULL OR ai_confidence_score BETWEEN 0 AND 100);
    END IF;
END;
$constraints$;

-- Preserve all history. If an installation has duplicate IV identities, stop
-- rather than deleting or silently merging observations.
LOCK TABLE public.iv_surface_history IN SHARE ROW EXCLUSIVE MODE;

DO $iv_duplicates$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM public.iv_surface_history
        GROUP BY
            ticker,
            record_date,
            expiration_date,
            strike_price,
            CASE
                WHEN upper(option_type) IN ('C', 'CALL') THEN 'C'
                ELSE 'P'
            END
        HAVING count(*) > 1
    ) THEN
        RAISE EXCEPTION
            'Duplicate IV history identities exist. Review them before adding uq_iv_surface_identity.';
    END IF;
END;
$iv_duplicates$;

-- Recreate the earlier index so C/CALL and P/PUT aliases share one identity.
DROP INDEX IF EXISTS public.uq_iv_surface_identity;
CREATE UNIQUE INDEX IF NOT EXISTS uq_iv_surface_identity
    ON public.iv_surface_history
       (
           ticker,
           record_date,
           expiration_date,
           strike_price,
           (CASE
               WHEN upper(option_type) IN ('C', 'CALL') THEN 'C'
               ELSE 'P'
           END)
       );

CREATE INDEX IF NOT EXISTS idx_iv_history_ticker_date
    ON public.iv_surface_history(ticker, record_date);
CREATE INDEX IF NOT EXISTS idx_module_log_ticker
    ON public.module_run_log(ticker, analysis_date);
CREATE INDEX IF NOT EXISTS idx_module_log_run_id
    ON public.module_run_log(run_id);
CREATE INDEX IF NOT EXISTS idx_scanner_alerts_ticker
    ON public.ibkr_scanner_alerts(ticker, alert_time);
CREATE INDEX IF NOT EXISTS idx_trade_decisions_ticker
    ON public.trade_decisions(ticker);

CREATE OR REPLACE FUNCTION public.set_trade_decision_updated_at()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog
AS $function$
BEGIN
    NEW.updated_at := pg_catalog.now();
    RETURN NEW;
END;
$function$;

REVOKE ALL ON FUNCTION public.set_trade_decision_updated_at() FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION public.set_trade_decision_updated_at() TO service_role;

DROP TRIGGER IF EXISTS trg_trade_decisions_updated_at ON public.trade_decisions;
CREATE TRIGGER trg_trade_decisions_updated_at
    BEFORE UPDATE ON public.trade_decisions
    FOR EACH ROW
    EXECUTE FUNCTION public.set_trade_decision_updated_at();

-- RLS is enabled and forced even for table owners. The application is a trusted
-- server-side service-role client, which has BYPASSRLS. anon/authenticated and
-- PUBLIC receive no direct table or sequence privileges.
ALTER TABLE public.iv_surface_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.iv_surface_history FORCE ROW LEVEL SECURITY;
ALTER TABLE public.module_run_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.module_run_log FORCE ROW LEVEL SECURITY;
ALTER TABLE public.ibkr_scanner_alerts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ibkr_scanner_alerts FORCE ROW LEVEL SECURITY;
ALTER TABLE public.trade_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.trade_decisions FORCE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE
    public.iv_surface_history,
    public.module_run_log,
    public.ibkr_scanner_alerts,
    public.trade_decisions
FROM PUBLIC, anon, authenticated;

REVOKE ALL ON TABLE
    public.iv_surface_history,
    public.module_run_log,
    public.ibkr_scanner_alerts,
    public.trade_decisions
FROM service_role;

GRANT INSERT ON TABLE
    public.iv_surface_history,
    public.module_run_log,
    public.ibkr_scanner_alerts,
    public.trade_decisions
TO service_role;

REVOKE ALL ON SEQUENCE
    public.iv_surface_history_id_seq,
    public.module_run_log_id_seq,
    public.ibkr_scanner_alerts_id_seq,
    public.trade_decisions_id_seq
FROM PUBLIC, anon, authenticated;

REVOKE ALL ON SEQUENCE
    public.iv_surface_history_id_seq,
    public.module_run_log_id_seq,
    public.ibkr_scanner_alerts_id_seq,
    public.trade_decisions_id_seq
FROM service_role;

GRANT USAGE, SELECT ON SEQUENCE
    public.iv_surface_history_id_seq,
    public.module_run_log_id_seq,
    public.ibkr_scanner_alerts_id_seq,
    public.trade_decisions_id_seq
TO service_role;
